#include "dualscreen/kernel3ds.hpp"
#include <thread>
namespace dsn {
SvcAction Kernel3ds::handle(std::uint32_t svc,std::array<std::uint32_t,16>& r,GuestMemory& memory) {
    ++calls_;
    switch(svc) {
    case 0x03: // ExitProcess
        return SvcAction::exit_process;
    case 0x09: // ExitThread (only one thread exists in this runtime)
        return SvcAction::exit_process;
    case 0x0a: { // SleepThread: bounded real host delay, no scheduler yet
        const auto ns=(std::uint64_t(r[1])<<32)|r[0];
        if(ns>100000000ULL) return SvcAction::unsupported;
        std::this_thread::sleep_for(std::chrono::nanoseconds(ns));
        return SvcAction::resume;
    }
    case 0x28: { // GetSystemTick: approximate 268.12348 MHz clock
        const auto elapsed=std::chrono::steady_clock::now()-start_;
        const auto ticks=std::chrono::duration<long double>(elapsed).count()*268123480.0L;
        const auto value=static_cast<std::uint64_t>(ticks);
        r[0]=static_cast<std::uint32_t>(value);
        r[1]=static_cast<std::uint32_t>(value>>32);
        return SvcAction::resume;
    }
    case 0x3d: { // OutputDebugString: bounded local-only capture
        const auto address=r[0], size=r[1];
        if(size>4096 || debug_log_.size()+size>65536 || (size&&!memory.readable(address,size)))
            return SvcAction::unsupported;
        for(std::uint32_t i=0;i<size;++i) debug_log_.push_back(static_cast<char>(memory.read8(address+i)));
        return SvcAction::resume;
    }
    default: return SvcAction::unsupported;
    }
}
}
