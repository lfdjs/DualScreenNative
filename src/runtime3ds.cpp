#include "dualscreen/runtime3ds.hpp"
#include <recomp.h>
#include <algorithm>
#include <iterator>
#include <stdexcept>
#include <string>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#else
#include <dlfcn.h>
#endif

namespace dsn {
namespace {
static_assert(RECOMP_ABI == 6, "this runtime requires the pinned ABI 6");
constexpr std::uint32_t kMaxEntries = 1000000;
constexpr std::uint64_t kMaxDispatches = 100000;
constexpr std::uint32_t kMaxVerifiedBytes = 64u * 1024u * 1024u;

class Library {
public:
    explicit Library(const std::filesystem::path& p) {
        if (!std::filesystem::is_regular_file(p))
            throw std::runtime_error("native library is not a regular file");
        const auto full = std::filesystem::canonical(p);
#ifdef _WIN32
        handle_ = LoadLibraryExW(full.c_str(), nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
#else
        handle_ = dlopen(full.c_str(), RTLD_NOW | RTLD_LOCAL);
#endif
        if (!handle_) throw std::runtime_error("could not load trusted native library");
    }
    ~Library() {
#ifdef _WIN32
        FreeLibrary(handle_);
#else
        dlclose(handle_);
#endif
    }
    Library(const Library&)=delete;
    Library& operator=(const Library&)=delete;
    template<class T> const T* symbol(const char* name) const {
#ifdef _WIN32
        auto p = GetProcAddress(handle_, name);
#else
        auto p = dlsym(handle_, name);
#endif
        if (!p) throw std::runtime_error(std::string("missing ABI symbol: ") + name);
        return reinterpret_cast<const T*>(p);
    }
private:
#ifdef _WIN32
    HMODULE handle_{};
#else
    void* handle_{};
#endif
};
}

struct Runtime3ds::Impl {
    explicit Impl(const std::filesystem::path& p) : library(p) {
        const auto abi = *library.symbol<std::uint32_t>("recomp_abi");
        const auto generation = *library.symbol<std::uint32_t>("recomp_generation");
        if (abi != RECOMP_ABI || generation != 6)
            throw std::runtime_error("incompatible recompiler ABI or code generation");
        count = *library.symbol<std::uint32_t>("recomp_entry_count");
        if (!count || count > kMaxEntries)
            throw std::runtime_error("invalid recompiled entry count");
        if (*library.symbol<std::uint32_t>("recomp_module_count") != 0)
            throw std::runtime_error("CRO modules are not supported by this runtime");
        entries = library.symbol<Entry>("recomp_entries");
        origins = library.symbol<Origins>("recomp_origins");
        if (!origins->pieces || !origins->owners || !origins->stale ||
            !origins->piece_count || origins->piece_count > kMaxEntries ||
            !origins->count || origins->count > kMaxEntries)
            throw std::runtime_error("invalid executable origin metadata");
        for (std::uint32_t i=0;i<count;++i) {
            if (!entries[i].code || (i && entries[i-1].address >= entries[i].address))
                throw std::runtime_error("invalid or unsorted recompilation entry table");
        }
    }

    // Validate all recorded original code pieces before calling any generated
    // function. ABI metadata is from a trusted compiler, not an untrusted file.
    void verify_origins(GuestMemory& memory) const {
        std::uint64_t total = 0;
        std::uint32_t previous_end = 0;
        for (std::uint32_t i=0;i<origins->piece_count;++i) {
            const auto& p=origins->pieces[i];
            if (p.end <= p.start || (i && p.start < previous_end))
                throw std::runtime_error("invalid original code range");
            const auto bytes = p.end-p.start;
            total += bytes;
            if (total > kMaxVerifiedBytes || !memory.readable(p.start,bytes) || memory.writable(p.start,bytes))
                throw std::runtime_error("original code must be mapped read-only");
            // FNV-1a 64 matches the ABI's documented original-code checksum.
            std::uint64_t h=0xcbf29ce484222325ULL;
            for (auto addr=p.start;addr<p.end;++addr) {
                h ^= memory.read8(addr);
                h *= 0x100000001b3ULL;
            }
            if (h != p.hash) throw std::runtime_error("guest code fingerprint mismatch");
            previous_end=p.end;
        }
    }

    Code find(std::uint32_t a) const noexcept {
        auto* e = std::lower_bound(entries, entries+count, a,
            [](const Entry& x, std::uint32_t key){return x.address<key;});
        if (e == entries+count || e->address != a) return nullptr;
        const auto owner=origins->owners[e-entries];
        if (owner == NO_ORIGIN) return nullptr; // no handwritten overrides in this milestone
        if (owner >= origins->count || origins->stale[owner]) return nullptr;
        return e->code;
    }

    struct Invocation {
        const Impl* runtime{};
        ExecutionResult result{};
        std::array<std::uint32_t,32> vfp{};
        std::uint32_t fpscr{};
        bool missing{};
        GuestMemory* memory{};
        Kernel3ds* kernel{};
        bool process_exited{};
    };
    static Invocation& state(Context* c) noexcept { return *static_cast<Invocation*>(c->user); }
    static Code lookup(Context* c, std::uint32_t a) noexcept {
        auto& s=state(c); ++s.result.lookup_requests;
        auto code=s.runtime->find(a);
        if (!code) {
            s.missing=true;
            s.result.missing_address=a;
            c->exit=EXIT_UNWIND;
        }
        return code;
    }
    static void interpret(Context* c, std::uint32_t addr, std::uint32_t opcode) noexcept {
        auto& s=state(c);
        ++s.result.fallback_requests;
        s.result.fallback_address=addr; s.result.fallback_opcode=opcode;
        c->r[15]=addr & ~1u;
        c->exit=EXIT_UNWIND; // no interpretation/faked instruction result
    }
    static void svc(Context* c, std::uint32_t number) noexcept {
        auto& s=state(c); ++s.result.svc_requests;
        s.result.svc_number=number;
        c->svc=number;
        if (s.kernel) {
            try {
                std::array<std::uint32_t,16> regs{};
                std::copy(std::begin(c->r),std::end(c->r),regs.begin());
                auto action=s.kernel->handle(number,regs,*s.memory);
                if(action!=SvcAction::unsupported) {
                    ++s.result.handled_svc;
                    std::copy(regs.begin(),regs.end(),c->r);
                    if(action==SvcAction::resume) return;
                    s.process_exited=true;
                }
            } catch(...) { /* callbacks must never throw through generated C */ }
        }
        c->exit=EXIT_SVC;
    }

    Library library;
    const Entry* entries{};
    const Origins* origins{};
    std::uint32_t count{};
};

Runtime3ds::Runtime3ds(const std::filesystem::path& p) : impl_(std::make_unique<Impl>(p)) {}
Runtime3ds::~Runtime3ds() = default;

ExecutionResult Runtime3ds::run(GuestMemory& memory, const ExecutionConfig& config) {
    if (config.budget <= 0 || (config.return_address & 3u) || config.return_address == (config.entry & ~1u))
        throw std::invalid_argument("invalid execution configuration");
    impl_->verify_origins(memory);
    Impl::Invocation invocation{};
    invocation.runtime=impl_.get();
    invocation.memory=&memory;
    invocation.kernel=config.kernel;
    const Host host{&Impl::interpret,&Impl::lookup,&Impl::svc};
    Context ctx{};
    std::copy(config.initial_registers.begin(),config.initial_registers.end(),ctx.r);
    ctx.r[14]=config.return_address;
    ctx.r[15]=config.entry & ~1u;
    ctx.thumb=config.entry & 1u;
    ctx.budget=config.budget;
    ctx.tls=config.tls;
    ctx.fastmem=memory.base();
    ctx.vfp=invocation.vfp.data();
    ctx.fpscr=&invocation.fpscr;
    ctx.host=&host;
    ctx.user=&invocation;

    while (true) {
        auto& result=invocation.result;
        if (result.fallback_requests) { result.reason=StopReason::unsupported_instruction; break; }
        if (invocation.process_exited) { result.reason=StopReason::process_exit; break; }
        if (ctx.exit==EXIT_SVC) { result.reason=StopReason::svc; break; }
        if (ctx.exit==EXIT_BUDGET) { result.reason=StopReason::budget; break; }
        if (invocation.missing) { result.reason=StopReason::missing_code; break; }
        if (ctx.exit!=EXIT_NONE) { result.reason=StopReason::unwind; break; }
        if (ctx.r[15]==config.return_address && !ctx.thumb) { result.reason=StopReason::returned; break; }
        if (ctx.budget<=0) { result.reason=StopReason::budget; break; }
        if (result.dispatches>=kMaxDispatches) { result.reason=StopReason::unwind; break; }
        const auto address=ctx.r[15] | ctx.thumb;
        auto code=impl_->find(address);
        if (!code) { result.missing_address=address; result.reason=StopReason::missing_code; break; }
        const auto old_budget=ctx.budget;
        ++result.dispatches;
        code(&ctx);
        if (ctx.exit==EXIT_NONE && ctx.r[15]==(address & ~1u) &&
            ctx.thumb==(address & 1u) && ctx.budget==old_budget) {
            result.reason=StopReason::unwind; break;
        }
    }
    auto& result=invocation.result;
    std::copy(std::begin(ctx.r),std::end(ctx.r),result.registers.begin());
    result.budget_remaining=ctx.budget;
    return result;
}

const char* stop_name(StopReason reason) noexcept {
    switch(reason) {
        case StopReason::returned: return "returned";
        case StopReason::process_exit: return "process-exit";
        case StopReason::budget: return "budget";
        case StopReason::svc: return "svc";
        case StopReason::missing_code: return "missing-code";
        case StopReason::unsupported_instruction: return "unsupported-instruction";
        default: return "unwind";
    }
}
}
