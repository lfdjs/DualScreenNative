#include "dualscreen/guest_memory.hpp"
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
void require(bool ok, const char* message) { if (!ok) throw std::runtime_error(message); }
template<class F> void reject(F f) {
    bool failed = false;
    try { f(); } catch (const std::exception&) { failed = true; }
    require(failed, "operation unexpectedly succeeded");
}
}

int main() {
    try {
        dsn::GuestMemory mem;
        const auto page = mem.page_size();
        const std::uint32_t a = 0x00100000, b = 0x00200000;
        require(!mem.readable(a,1), "unmapped region readable");
        mem.map(a,page,false,{1,2,3,4});
        require(mem.read32(a) == 0x04030201, "initial little endian bytes");
        reject([&]{ mem.write32(a,0); });
        mem.map(b,page,true);
        mem.write32(b+4, 0x12345678);
        require(mem.read32(b+4)==0x12345678 && mem.read8(b+4)==0x78, "read/write mismatch");
        require(mem.read32(b)==0, "new page is not zero initialized");
        reject([&]{mem.map(a,page,true);});
        reject([&]{mem.map(a+1,page,true);});
        reject([&]{mem.map(b+static_cast<std::uint32_t>(page),page,true,std::vector<std::uint8_t>(page+1));});
        reject([&]{mem.read32(b+static_cast<std::uint32_t>(page)-2);});
        reject([&]{mem.write32(0x00300000,1);});
        const auto high=static_cast<std::uint32_t>((std::uint64_t{1}<<32)-page);
        mem.map(high,page,true);
        mem.write32(0xfffffffc,0xabcdef01);
        require(mem.read32(0xfffffffc)==0xabcdef01, "high page readback");
        require(!mem.readable(0xfffffffe,4), "wrapped end accepted");
        reject([&]{mem.map(high,page*2,true);});
        std::cout<<"13 guarded guest-memory checks passed\n";
    } catch(const std::exception& e) {
        std::cerr<<e.what()<<'\n'; return 1;
    }
}
