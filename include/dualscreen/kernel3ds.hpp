#pragma once
#include "dualscreen/guest_memory.hpp"
#include <array>
#include <chrono>
#include <cstdint>
#include <string>

namespace dsn {
enum class SvcAction { resume, exit_process, unsupported };
class Kernel3ds {
public:
    // Single-threaded experimental HLE; does not implement IPC or scheduling.
    SvcAction handle(std::uint32_t svc,std::array<std::uint32_t,16>& r,GuestMemory& memory);
    const std::string& debug_log() const noexcept {return debug_log_;}
    std::uint64_t calls() const noexcept {return calls_;}
private:
    std::chrono::steady_clock::time_point start_=std::chrono::steady_clock::now();
    std::string debug_log_;
    std::uint64_t calls_{};
};
}
