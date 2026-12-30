#include "dualscreen/process3ds.hpp"
#include "dualscreen/kernel3ds.hpp"
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
void require(bool v,const char* msg) {if(!v)throw std::runtime_error(msg);}
template<class F>void rejects(F f){bool rejected=false;try{f();}catch(const std::exception&){rejected=true;}require(rejected,"expected rejection");}
void put(std::vector<unsigned char>& b,size_t off,uint32_t v){for(unsigned i=0;i<4;++i)b.at(off+i)=static_cast<unsigned char>(v>>(8*i));}
void write(const std::filesystem::path& p,const std::vector<unsigned char>& b) {std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),static_cast<std::streamsize>(b.size()));}
}
int main(){
    const auto p=std::filesystem::temp_directory_path()/("dsn-process-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count())+".cxi");
    struct Cleanup {std::filesystem::path p;~Cleanup(){std::error_code e;std::filesystem::remove(p,e);}} cleanup{p};
    try {
        std::vector<unsigned char> b(0x3800);
        put(b,0x100,0x4843434e);put(b,0x104,static_cast<uint32_t>(b.size()/512));put(b,0x180,0x400);b[0x18f]=4;
        put(b,0x1a0,3);put(b,0x1a4,25); // 0x3200 ExeFS bytes
        put(b,0x210,0x100000);put(b,0x214,1);put(b,0x218,4);put(b,0x21c,0x2000);
        put(b,0x220,0x101000);put(b,0x224,1);put(b,0x228,4);
        put(b,0x230,0x102000);put(b,0x234,1);put(b,0x238,4);put(b,0x23c,8);
        put(b,0x600,0x646f632e);b[0x604]='e';put(b,0x60c,0x3000);
        put(b,0x800,0xe12fff1e);put(b,0x1800,0x12345678);put(b,0x2800,7);
        write(p,b);
        {
            auto x=dsn::load_process3ds(p);auto& m=*x.memory;
            require(x.entry==0x100000&&m.read32(x.entry)==0xe12fff1e,"text");
            require(!m.writable(x.entry,4)&&m.read32(0x101000)==0x12345678&&!m.writable(0x101000,4),"read-only segments");
            require(m.read32(0x102000)==7&&m.read32(0x102004)==0&&m.writable(0x102004,4),"data/bss");
            require(m.writable(x.stack_top-4,4)&&!m.readable(x.stack_top-0x2004,4)&&m.writable(x.tls,0x200),"stack/TLS");
            dsn::Kernel3ds k;std::array<uint32_t,16> r{};
            require(k.handle(0x28,r,m)==dsn::SvcAction::resume,"tick");
            r[0]=0;r[1]=0;require(k.handle(0xa,r,m)==dsn::SvcAction::resume,"sleep");
            r[0]=0x102000;r[1]=4;require(k.handle(0x3d,r,m)==dsn::SvcAction::resume&&k.debug_log().size()==4,"debug");
            r[0]=0x200000;r[1]=4;require(k.handle(0x3d,r,m)==dsn::SvcAction::unsupported,"bad pointer");
            require(k.handle(0x42,r,m)==dsn::SvcAction::unsupported,"unsupported svc");
            require(k.handle(3,r,m)==dsn::SvcAction::exit_process,"exit");
        }
        auto bad=b; bad[0x18f]=0;write(p,bad);rejects([&]{dsn::load_process3ds(p);});
        bad=b;bad[0x20d]=1;write(p,bad);rejects([&]{dsn::load_process3ds(p);});
        bad=b;put(bad,0x60c,4);write(p,bad);rejects([&]{dsn::load_process3ds(p);});
        bad=b;put(bad,0x230,0x100000);write(p,bad);rejects([&]{dsn::load_process3ds(p);});
        bad=b;bad.resize(0x800);write(p,bad);rejects([&]{dsn::load_process3ds(p);});
        std::cout<<"15 loader and kernel checks passed\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
