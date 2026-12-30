#include "dualscreen/inspect.hpp"
#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using Header = std::array<std::uint8_t, 512>;
void require(bool ok, const char* why) { if (!ok) throw std::runtime_error(why); }
void put(Header& h, std::size_t off, std::uint32_t value) {
    for (int j=0;j<4;++j) h.at(off+j) = std::uint8_t(value >> (j*8));
}
void label(Header& h, std::size_t off, const std::string& s) {
    std::copy(s.begin(), s.end(), h.begin()+off);
}
void reject(const Header& h, std::uint64_t size, const char* ext) {
    bool rejected=false;
    try { (void)dsn::inspect_header(h,size,ext); } catch(const dsn::InvalidImage&) { rejected=true; }
    require(rejected, "invalid image accepted");
}
}
int main() {
    try {
        Header ds{};
        label(ds,0,"TEST HOME"); label(ds,12,"TEST");
        put(ds,0x20,0x200); put(ds,0x24,0x02000000); put(ds,0x28,0x02000000); put(ds,0x2c,0x100);
        put(ds,0x30,0x300); put(ds,0x34,0x03800000); put(ds,0x38,0x03800000); put(ds,0x3c,0x100);
        auto i=dsn::inspect_header(ds,0x400,".NDS");
        require(i.format==dsn::Format::nds && i.title=="TEST HOME" && i.arm7.file_offset==0x300,"NDS fields incorrect");
        reject(ds,0x399,".nds");
        reject(ds,0x100,".nds");
        reject(ds,0x400,".bin");
        auto malformed=ds; put(malformed,0x30,0xffffffff); reject(malformed,0x400,".nds");
        malformed=ds; put(malformed,0x28,0xffffff90); reject(malformed,0x400,".nds");
        malformed=ds; put(malformed,0x2c,0); reject(malformed,0x400,".nds");
        Header ctr{}; label(ctr,0x100,"NCSD");
        require(dsn::inspect_header(ctr,512,".3ds").format==dsn::Format::ncsd,"NCSD magic incorrect");
        label(ctr,0x100,"NCCH"); label(ctr,0x150,"TEST-CXI");
        auto c=dsn::inspect_header(ctr,512,".cxi");
        require(c.format==dsn::Format::ncch && c.product_code=="TEST-CXI","NCCH fields incorrect");
        std::cout<<"9 synthetic cases passed\n"; return 0;
    } catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
