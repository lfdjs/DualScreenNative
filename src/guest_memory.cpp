#include "dualscreen/guest_memory.hpp"
#include <algorithm>
#include <cstring>
#include <limits>
#include <stdexcept>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#endif

namespace dsn {
namespace {
constexpr std::uint64_t kSpace = std::uint64_t{1} << 32;
}

GuestMemory::GuestMemory() {
    if (sizeof(void*) < 8 || std::numeric_limits<std::size_t>::max() < kSpace)
        throw std::runtime_error("guest memory requires a 64-bit host");
#ifdef _WIN32
    SYSTEM_INFO info{};
    GetSystemInfo(&info);
    page_size_ = info.dwPageSize;
    base_ = static_cast<std::uint8_t*>(VirtualAlloc(nullptr, static_cast<std::size_t>(kSpace), MEM_RESERVE, PAGE_NOACCESS));
#else
    auto page = sysconf(_SC_PAGESIZE);
    if (page <= 0) throw std::runtime_error("cannot determine host page size");
    page_size_ = static_cast<std::size_t>(page);
    void* p = mmap(nullptr, static_cast<std::size_t>(kSpace), PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    base_ = p == MAP_FAILED ? nullptr : static_cast<std::uint8_t*>(p);
#endif
    if (!base_ || !page_size_) throw std::runtime_error("cannot reserve 4 GiB guest address space");
}

GuestMemory::~GuestMemory() {
    if (!base_) return;
#ifdef _WIN32
    VirtualFree(base_, 0, MEM_RELEASE);
#else
    munmap(base_, static_cast<std::size_t>(kSpace));
#endif
}

void GuestMemory::map(std::uint32_t address, std::size_t size, bool can_write,
                      const std::vector<std::uint8_t>& initial) {
    if (size == 0 || address % page_size_ || size % page_size_ ||
        size > kSpace - address || initial.size() > size)
        throw std::invalid_argument("invalid or unaligned guest mapping");
    const std::uint64_t end = std::uint64_t(address) + size;
    for (const auto& r : regions_) {
        if (address < r.end && end > r.start) throw std::invalid_argument("overlapping guest mapping");
    }
    // Reserve metadata capacity first, so allocation cannot fail after mapping.
    regions_.reserve(regions_.size() + 1);
    auto* ptr = base_ + address;
#ifdef _WIN32
    if (VirtualAlloc(ptr, size, MEM_COMMIT, PAGE_READWRITE) != ptr)
        throw std::runtime_error("guest page commit failed");
#else
    if (mprotect(ptr, size, PROT_READ | PROT_WRITE) != 0)
        throw std::runtime_error("guest page commit failed");
#endif
    if (!initial.empty()) std::memcpy(ptr, initial.data(), initial.size());
    if (!can_write) {
#ifdef _WIN32
        DWORD old{};
        if (!VirtualProtect(ptr, size, PAGE_READONLY, &old)) {
            VirtualFree(ptr, size, MEM_DECOMMIT);
            throw std::runtime_error("guest page protection failed");
        }
#else
        if (mprotect(ptr, size, PROT_READ) != 0) {
            mprotect(ptr, size, PROT_NONE);
            throw std::runtime_error("guest page protection failed");
        }
#endif
    }
    regions_.push_back({address, end, can_write});
}

bool GuestMemory::contains(std::uint32_t address, std::size_t size, bool write) const noexcept {
    if (size == 0 || size > kSpace - address) return false;
    const auto end = std::uint64_t(address) + size;
    for (const auto& r : regions_) {
        if (address >= r.start && end <= r.end && (!write || r.writable)) return true;
    }
    return false;
}

bool GuestMemory::readable(std::uint32_t a, std::size_t s) const noexcept { return contains(a, s, false); }
bool GuestMemory::writable(std::uint32_t a, std::size_t s) const noexcept { return contains(a, s, true); }

std::uint8_t GuestMemory::read8(std::uint32_t address) const {
    if (!readable(address, 1)) throw std::out_of_range("unmapped guest read");
    return base_[address];
}

std::uint32_t GuestMemory::read32(std::uint32_t address) const {
    if (!readable(address, 4)) throw std::out_of_range("unmapped guest read");
    auto* b = base_ + address;
    return std::uint32_t(b[0]) | (std::uint32_t(b[1]) << 8) |
           (std::uint32_t(b[2]) << 16) | (std::uint32_t(b[3]) << 24);
}

void GuestMemory::write32(std::uint32_t address, std::uint32_t value) {
    if (!writable(address, 4)) throw std::out_of_range("unmapped or read-only guest write");
    auto* b = base_ + address;
    for (unsigned i = 0; i < 4; ++i) b[i] = static_cast<std::uint8_t>(value >> (8*i));
}
}
