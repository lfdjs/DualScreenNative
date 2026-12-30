#pragma once
#include "dualscreen/guest_memory.hpp"
#include <cstdint>
#include <filesystem>
#include <memory>

namespace dsn {
struct Process3ds {
    std::unique_ptr<GuestMemory> memory;
    std::uint32_t entry{}, stack_top{}, tls{}, return_address{};
    std::uint32_t text_bytes{}, rodata_bytes{}, data_bytes{}, bss_bytes{};
};
// Loads the first executable NCCH partition of an authorized local CXI/NCSD.
// Plaintext, uncompressed, fixed-address code only; not a signature verifier.
Process3ds load_process3ds(const std::filesystem::path& path);
}
