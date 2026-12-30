#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <stdexcept>
#include <string>

namespace dsn {

enum class Format { nds, ncsd, ncch };
struct CodeRegion {
    std::uint32_t file_offset{};
    std::uint32_t entry_address{};
    std::uint32_t load_address{};
    std::uint32_t size{};
};
struct ImageInfo {
    Format format{};
    std::uint64_t file_size{};
    std::string title;
    std::string product_code;
    CodeRegion arm9;
    CodeRegion arm7;
};
class InvalidImage : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

// Parses the first 512 bytes; no game code, firmware or keys are extracted.
ImageInfo inspect_header(const std::array<std::uint8_t, 512>& header,
                         std::uint64_t file_size, const std::string& extension);
ImageInfo inspect_file(const std::filesystem::path& path);
std::string format_name(Format format);
}
