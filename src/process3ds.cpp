#include "dualscreen/process3ds.hpp"
#include <algorithm>
#include <array>
#include <fstream>
#include <stdexcept>
#include <vector>

namespace dsn {
namespace {
using Bytes=std::vector<std::uint8_t>;
constexpr std::uint64_t page=0x1000, max_code=64*1024*1024;
constexpr std::uint32_t stack_top=0x10000000, tls=0x1ff82000, ret=0x0f000000;
void check(bool ok,const char* error) { if(!ok) throw std::runtime_error(error); }
bool range(std::uint64_t off,std::uint64_t len,std::uint64_t end) { return off<=end && len<=end-off; }
std::uint32_t u32(const Bytes& b,std::size_t off) {
    check(range(off,4,b.size()),"truncated field");
    return std::uint32_t(b[off]) | std::uint32_t(b[off+1])<<8 |
           std::uint32_t(b[off+2])<<16 | std::uint32_t(b[off+3])<<24;
}
Bytes read(std::ifstream& f,std::uint64_t off,std::size_t len,std::uint64_t limit) {
    check(range(off,len,limit),"truncated container region");
    Bytes b(len); f.seekg(static_cast<std::streamoff>(off));
    check(bool(f) && (!len || bool(f.read(reinterpret_cast<char*>(b.data()),static_cast<std::streamsize>(len)))),"short read");
    return b;
}
bool sig(const Bytes& b,std::size_t off,const char* word) {
    return range(off,4,b.size()) && std::equal(word,word+4,b.begin()+off);
}
std::uint64_t align(std::uint64_t n) { return (n+page-1)&~(page-1); }
struct Seg {std::uint32_t addr,pages,bytes;};
Seg seg(const Bytes& b,std::size_t off) {return {u32(b,off),u32(b,off+4),u32(b,off+8)};}
}
Process3ds load_process3ds(const std::filesystem::path& path) {
    check(std::filesystem::is_regular_file(path),"not a regular local image");
    const auto size=std::filesystem::file_size(path);
    std::ifstream f(path,std::ios::binary);
    check(bool(f),"cannot open image");
    auto h=read(f,0,512,size);
    std::uint64_t base=0,limit=size;
    if(sig(h,0x100,"NCSD")) {
        base=std::uint64_t(u32(h,0x120))*512;
        const auto extent=std::uint64_t(u32(h,0x124))*512;
        check(base>=512 && extent>=512 && range(base,extent,size),"invalid NCSD partition");
        limit=base+extent; h=read(f,base,512,limit);
    }
    check(sig(h,0x100,"NCCH"),"not an executable NCCH");
    const auto extent=std::uint64_t(u32(h,0x104))*512;
    check(extent>=512 && range(base,extent,limit),"invalid NCCH size");
    limit=base+extent;
    check(h[0x18e]==0,"nonstandard NCCH media unit unsupported");
    check((h[0x18f]&4)!=0,"encrypted NCCH unsupported; use authorized prepared plaintext input");
    const auto ext=u32(h,0x180);
    check(ext==0x400 && range(base+512,ext,limit),"unsupported or missing extended header");
    auto ex=read(f,base+512,ext,limit);
    check(!(ex[0xd]&1),"compressed ExeFS code unsupported");
    auto text=seg(ex,0x10), ro=seg(ex,0x20), data=seg(ex,0x30);
    const auto stack_bytes=u32(ex,0x1c), bss=u32(ex,0x3c);
    check(text.bytes && text.addr>=0x1000 && !(text.addr%4) && stack_bytes && stack_bytes<=8*1024*1024 && bss<=max_code,"invalid process size");
    for(const auto& s:{text,ro,data}) {
        check(std::uint64_t(s.pages)*page<=max_code && s.bytes<=std::uint64_t(s.pages)*page,"invalid segment size");
        check(!s.pages || (s.addr>=page && s.addr%page==0),"unaligned segment");
    }
    const auto code_span=(std::uint64_t(text.pages)+ro.pages+data.pages)*page;
    check(code_span<=max_code,"code exceeds loader limit");
    const auto exefs_off=std::uint64_t(u32(h,0x1a0))*512;
    const auto exefs_len=std::uint64_t(u32(h,0x1a4))*512;
    check(exefs_off>=512+ext && exefs_len>=512 && range(base+exefs_off,exefs_len,limit),"invalid ExeFS region");
    const auto eh=read(f,base+exefs_off,512,limit);
    std::uint64_t code_off=0,code_len=0;
    for(std::size_t i=0;i<10;++i) {
        const auto pos=i*16;
        if(std::equal(eh.begin()+pos,eh.begin()+pos+8,std::array<std::uint8_t,8>{'.','c','o','d','e',0,0,0}.begin())) {
            check(!code_len,"duplicate .code");
            code_off=u32(eh,pos+8); code_len=u32(eh,pos+12);
            check(code_len>=code_span && code_len<=max_code && range(code_off,code_len,exefs_len-512),"invalid .code span");
        }
    }
    check(code_len!=0,"missing .code");
    auto code=read(f,base+exefs_off+512+code_off,static_cast<std::size_t>(code_len),limit);
    auto mem=std::make_unique<GuestMemory>();
    check(mem->page_size()==page,"loader currently requires 4 KiB host pages");
    std::uint64_t off=0;
    auto map=[&](Seg s,bool writable,std::uint64_t extra) {
        const auto padded=std::uint64_t(s.pages)*page;
        const auto mapped=std::max(padded,align(std::uint64_t(s.bytes)+extra));
        if(mapped) {
            check(s.addr>=page && s.addr%page==0 && range(s.addr,mapped,std::uint64_t{1}<<32),"invalid mapped segment");
            check(!(ret>=s.addr && ret<std::uint64_t(s.addr)+mapped),"segment overlaps return sentinel");
            Bytes initial(code.begin()+static_cast<std::size_t>(off),code.begin()+static_cast<std::size_t>(off+s.bytes));
            mem->map(s.addr,static_cast<std::size_t>(mapped),writable,initial);
        }
        off+=padded;
    };
    map(text,false,0); map(ro,false,0); map(data,true,bss);
    mem->map(stack_top-static_cast<std::uint32_t>(align(stack_bytes)),static_cast<std::size_t>(align(stack_bytes)),true);
    mem->map(tls,static_cast<std::size_t>(page),true);
    return {std::move(mem),text.addr,stack_top,tls,ret,text.bytes,ro.bytes,data.bytes,bss};
}
}
