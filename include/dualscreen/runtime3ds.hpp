#pragma once
#include "dualscreen/guest_memory.hpp"
#include "dualscreen/kernel3ds.hpp"
#include <array>
#include <cstdint>
#include <filesystem>
#include <memory>

namespace dsn {
enum class StopReason { returned, process_exit, budget, svc, missing_code, unsupported_instruction, unwind };
struct ExecutionConfig {
    std::uint32_t entry{};
    std::uint32_t return_address{};
    std::int32_t budget{10000};
    std::uint32_t tls{};
    Kernel3ds* kernel{}; // optional, defaults to fail-closed SVC interception
    std::array<std::uint32_t,16> initial_registers{};
};
struct ExecutionResult {
    StopReason reason{};
    std::array<std::uint32_t,16> registers{};
    std::uint32_t svc_number{};
    std::uint32_t missing_address{};
    std::uint32_t fallback_address{};
    std::uint32_t fallback_opcode{};
    std::uint64_t dispatches{};
    std::uint64_t lookup_requests{};
    std::uint64_t fallback_requests{};
    std::uint64_t svc_requests{};
    std::uint64_t handled_svc{};
    std::int32_t budget_remaining{};
};

// Experimental ABI-6 runtime for trusted locally compiled libraries.
// It is not an emulator, full HLE kernel, sandbox or commercial-game launcher.
class Runtime3ds {
public:
    explicit Runtime3ds(const std::filesystem::path& native_library);
    ~Runtime3ds();
    Runtime3ds(const Runtime3ds&) = delete;
    Runtime3ds& operator=(const Runtime3ds&) = delete;
    ExecutionResult run(GuestMemory& memory, const ExecutionConfig& config);
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
const char* stop_name(StopReason r) noexcept;
}
