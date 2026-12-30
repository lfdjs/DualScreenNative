#include "dualscreen/process3ds.hpp"
#include "dualscreen/runtime3ds.hpp"
#include <iostream>
#include <stdexcept>
#include <string>
int main(int argc,char** argv) {
    try {
        if(argc<3||argc>4) throw std::runtime_error("usage: dsn_run3ds <local plaintext CXI/NCSD> <trusted native library> [--synthetic-check]");
        const bool check=argc==4 && std::string(argv[3])=="--synthetic-check";
        if(argc==4&&!check) throw std::runtime_error("invalid option");
        auto p=dsn::load_process3ds(argv[1]);
        dsn::Kernel3ds kernel;
        dsn::Runtime3ds runtime(argv[2]);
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
