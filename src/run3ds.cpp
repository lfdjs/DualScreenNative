#include "dualscreen/process3ds.hpp"
#include "dualscreen/runtime3ds.hpp"
#include <iostream>
#include <array>
#include <random>
#include <stdexcept>
#include <string>
namespace {
int play(dsn::Process3ds& p,dsn::Runtime3ds& runtime,bool scripted) {
    dsn::ExecutionConfig cfg{};
    cfg.entry=p.entry;cfg.return_address=p.return_address;cfg.tls=p.tls;
    cfg.initial_registers[13]=p.stack_top;
    // Host-driven custom fixture ABI only. All hit and score logic is in ARM.
    std::array<unsigned,4> targets{0,2,1,3};
    std::array<unsigned,4> scripted_choices{0,1,1,0};
    if(!scripted) {
        std::mt19937 rng(std::random_device{}());
        for(auto& target:targets) target=rng()%4;
        std::cout<<"Eco de Sinais -- original AOT game demo\nMemorize: ";
        for(auto t:targets) std::cout<<t<<' ';
        std::cout<<"\nPress ENTER to start, then repeat the sequence (0-3).\n";
        std::string ready;std::getline(std::cin,ready);
        std::cout<<std::string(25,'\n');
    }
    unsigned expected=0;
    std::uint64_t dispatches=0;
    for(std::size_t i=0;i<targets.size();++i) {
        unsigned choice=scripted_choices[i];
        if(!scripted) {
            std::cout<<"Direction "<<i+1<<"/"<<targets.size()<<": "<<std::flush;
            if(!(std::cin>>choice)||choice>3) throw std::runtime_error("expected a direction from 0 to 3");
        }
        cfg.initial_registers[0]=choice;cfg.initial_registers[1]=targets[i];
        auto r=runtime.run(*p.memory,cfg);
        if(r.reason!=dsn::StopReason::returned||r.fallback_requests)
            throw std::runtime_error("original game guest did not return natively");
        dispatches+=r.dispatches;
        if(scripted) {
            expected+=choice==targets[i];
            if(r.registers[0]!=expected || r.registers[2]!=(choice==targets[i]) ||
               p.memory->read32(0x101000)!=expected)
                throw std::runtime_error("guest scoring mismatch");
        } else std::cout<<(r.registers[2]?"Hit":"Miss")<<" | score="<<r.registers[0]<<"\n";
    }
    std::cout<<"game scoring "<<(scripted?"PASS":"finished")
             <<" score="<<p.memory->read32(0x101000)<<" native-dispatches="<<dispatches<<" fallback=0\n";
    return 0;
}
}
int main(int argc,char** argv) {
    try {
        if(argc<3||argc>4) throw std::runtime_error("usage: dsn_run3ds <local plaintext CXI/NCSD> <trusted native library> [--synthetic-check|--scripted-game|--play-demo]");
        const bool check=argc==4 && std::string(argv[3])=="--synthetic-check";
        const bool scripted=argc==4&&std::string(argv[3])=="--scripted-game";
        const bool interactive=argc==4&&std::string(argv[3])=="--play-demo";
        if(argc==4&&!check&&!scripted&&!interactive) throw std::runtime_error("invalid option");
        auto p=dsn::load_process3ds(argv[1]);
        dsn::Kernel3ds kernel;
        dsn::Runtime3ds runtime(argv[2]);
        if(scripted||interactive) return play(p,runtime,scripted);
        dsn::ExecutionConfig cfg{};
        cfg.entry=p.entry;cfg.return_address=p.return_address;cfg.tls=p.tls;
        cfg.initial_registers[13]=p.stack_top;cfg.kernel=&kernel;
        auto result=runtime.run(*p.memory,cfg);
        std::cout<<"stop="<<dsn::stop_name(result.reason)<<" native-dispatches="<<result.dispatches
                 <<" svc="<<result.svc_requests<<" handled="<<result.handled_svc
                 <<" fallback="<<result.fallback_requests<<" last-svc="<<result.svc_number
                 <<" pc=0x"<<std::hex<<result.registers[15]<<std::dec<<"\n";
        // Only the original CI fixture uses these fixed addresses. Never infer game compatibility.
        if(check) {
            if(result.reason!=dsn::StopReason::process_exit || result.fallback_requests ||
               result.handled_svc!=3 || result.registers[6]!=42 ||
               result.registers[13]!=p.stack_top || p.memory->read32(p.tls)!=42 ||
               p.memory->read32(0x102004)!=12 || kernel.debug_log()!="DSN native homebrew\n")
                throw std::runtime_error("synthetic process checks failed");
            std::cout<<"loaded process PASS: stack, TLS, initialized data, BSS, debug, ticks, exit\n";
        }
        return (result.reason==dsn::StopReason::process_exit || result.reason==dsn::StopReason::returned)?0:2;
    } catch(const std::exception& e) {std::cerr<<"dsn_run3ds: "<<e.what()<<'\n'; return 1;}
}
