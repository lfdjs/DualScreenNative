#include "dualscreen/inspect.hpp"
#include <algorithm>
#include <fstream>
#include <system_error>

namespace dsn {
namespace {
using Header = std::array<std::uint8_t, 512>;
std::uint32_t u32(const Header& h, std::size_t p) {
    return std::uint32_t(h.at(p)) | (std::uint32_t(h.at(p + 1)) << 8) |
           (std::uint32_t(h.at(p + 2)) << 16) | (std::uint32_t(h.at(p + 3)) << 24);
}
std::string printable(const Header& h, std::size_t p, std::size_t n) {
    std::string out;
    for (std::size_t i = p; i < p + n && h.at(i); ++i) {
        auto b = h.at(i);
        out.push_back(b >= 32 && b <= 126 ? char(b) : '?');
    }
    while (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}
bool magic(const Header& h, const char* s) {
    return std::equal(s, s + 4, h.begin() + 0x100);
}
CodeRegion code(const Header& h, std::size_t p, std::uint64_t total) {
    CodeRegion r{u32(h,p), u32(h,p+4), u32(h,p+8), u32(h,p+12)};
    if (r.size == 0 || r.file_offset < 0x200 || r.file_offset > total ||
        std::uint64_t(r.size) > total - r.file_offset) {
        throw InvalidImage("ARM code region lies outside the file or is empty");
    }
    if (std::uint64_t(r.load_address) + r.size > (std::uint64_t(1) << 32))
        throw InvalidImage("ARM load range exceeds 32-bit address space");
    return r;
}
std::string lower_ascii(std::string s) {
    for (auto& c : s) if (c >= 'A' && c <= 'Z') c = char(c - 'A' + 'a');
    return s;
}
}
ImageInfo inspect_header(const Header& h, std::uint64_t total, const std::string& extension) {
    if (total < h.size()) throw InvalidImage("file is shorter than 512 bytes");
    ImageInfo i{};
    i.file_size = total;
    if (magic(h, "NCSD")) { i.format = Format::ncsd; return i; }
    if (magic(h, "NCCH")) { i.format = Format::ncch; i.product_code = printable(h, 0x150, 16); return i; }
    if (lower_ascii(extension) != ".nds")
        throw InvalidImage("unrecognized header; supported: NDS, NCSD, NCCH");
    i.format = Format::nds;
    i.title = printable(h, 0, 12);
    i.product_code = printable(h, 12, 4);
    i.arm9 = code(h, 0x20, total);
    i.arm7 = code(h, 0x30, total);
    return i;
}
ImageInfo inspect_file(const std::filesystem::path& path) {
    std::error_code ec;
    if (!std::filesystem::is_regular_file(path, ec) || ec)
        throw InvalidImage("input must be a readable regular file");
    auto size = std::filesystem::file_size(path, ec);
    if (ec) throw InvalidImage("could not determine file size");
    std::ifstream f(path, std::ios::binary);
    Header h{};
    if (!f.read(reinterpret_cast<char*>(h.data()), static_cast<std::streamsize>(h.size())))
        throw InvalidImage("could not read complete header");
    return inspect_header(h, size, path.extension().string());
}
std::string format_name(Format f) {
    switch (f) {
        case Format::nds: return "Nintendo DS (NDS)";
        case Format::ncsd: return "Nintendo 3DS (NCSD)";
        case Format::ncch: return "Nintendo 3DS (NCCH)";
    }
    throw InvalidImage("unsupported format");
}
}
