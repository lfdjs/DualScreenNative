#include "dualscreen/inspect.hpp"
#include <iomanip>
#include <iostream>
#include <string_view>

namespace {
void region(const char* cpu, const dsn::CodeRegion& r) {
    std::cout << cpu << ": offset=0x" << std::hex << r.file_offset
              << " entry=0x" << r.entry_address << " load=0x" << r.load_address
              << " size=" << std::dec << r.size << " bytes\n";
}
void usage() {
    std::cout << "DualScreen Native 0.3.0-dev\n"
              << "Usage: dsn inspect <local-image> | dsn backends | dsn --version\n"
              << "C++ CLI: metadata inspection only; see the separate Python 3DS adapter.\n";
}
}
int main(int argc, char** argv) {
    if (argc == 2 && std::string_view(argv[1]) == "--version") {
        std::cout << "0.3.0-dev\n"; return 0;
    }
    if (argc == 2 && std::string_view(argv[1]) == "--help") { usage(); return 0; }
    if (argc == 2 && std::string_view(argv[1]) == "backends") {
        std::cout << "DS: ndsrecomp integration planned (not connected)\n"
                  << "3DS: external adapters available (python tools/backend3ds.py --help)\n"
                  << "Graphics: delegated to external toolchain; no built-in GPU backend\n";
        return 0;
    }
    if (argc != 3 || std::string_view(argv[1]) != "inspect") {
        usage(); return 2;
    }
    try {
        auto info = dsn::inspect_file(argv[2]);
        std::cout << "Format: " << dsn::format_name(info.format)
                  << "\nSize: " << info.file_size << " bytes\n";
        if (!info.title.empty()) std::cout << "Title: " << info.title << '\n';
        if (!info.product_code.empty()) std::cout << "Product code: " << info.product_code << '\n';
        if (info.format == dsn::Format::nds) {
            region("ARM9", info.arm9); region("ARM7", info.arm7);
        }
        std::cout << "Inspection only: image integrity, encryption and playability are not verified.\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "Inspection failed: " << e.what() << '\n';
        return 1;
    }
}
