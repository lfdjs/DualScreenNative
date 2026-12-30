#include "dualscreen/runtime3ds.hpp"
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
namespace {
constexpr std::uint32_t kCode=0x00100000, kData=0x00200000, kReturn=0x0f000000;
void require(bool ok,const char* why) { if (!ok) throw std::runtime_error(why); }
auto code_bytes(const std::string& scenario) {
    std::vector<std::uint32_t> words;
    if (scenario=="memory" || scenario=="mismatch") words={0xe3a00007,0xe2800005,0xe5810000,0xe5912000,0xe12fff1e};
    else if (scenario=="svc") words={0xe3a00009,0xef000042,0xe12fff1e};
    else words={0xe3a00007,0xe2800005,0xe12fff1e};
    if (scenario=="mismatch") words[0]=0xe3a00008;
    std::vector<std::uint8_t> bytes;
    for (auto w:words) for (unsigned i=0;i<4;++i) bytes.push_back(static_cast<std::uint8_t>(w>>(8*i)));
    return bytes;
}
}
int main(int argc,char** argv) {
    try {
        if (argc!=3) throw std::runtime_error("usage: dsn_runtime3ds_probe <trusted synthetic library> <arithmetic|memory|svc|budget|missing|mismatch>");
        const std::string scenario=argv[2];
        if (scenario!="arithmetic" && scenario!="memory" && scenario!="svc" &&
            scenario!="budget" && scenario!="missing" && scenario!="mismatch") throw std::invalid_argument("unknown scenario");
        dsn::GuestMemory mem;
        mem.map(kCode,mem.page_size(),false,code_bytes(scenario));
        mem.map(kData,mem.page_size(),true);
        dsn::Runtime3ds runtime(std::filesystem::path{argv[1]});
        dsn::ExecutionConfig cfg{};
        cfg.entry = scenario=="missing" ? 0x00300000 : kCode;
        cfg.return_address=kReturn;
        cfg.initial_registers[1]=kData;
        cfg.budget=scenario=="budget"?1:10000;
        if (scenario=="mismatch") {
            bool rejected=false;
            try { (void)runtime.run(mem,cfg); } catch(const std::runtime_error& e) {
                rejected=std::string(e.what())=="guest code fingerprint mismatch";
            }
            require(rejected,"different original guest code was not rejected");
            std::cout<<"runtime scenario=mismatch PASS fingerprint rejected\n";
            return 0;
        }
        auto result=runtime.run(mem,cfg);
        require(result.fallback_requests==0,"unexpected fallback/interpreter request");
        if(scenario=="arithmetic" || scenario=="memory") {
            require(result.reason==dsn::StopReason::returned,"guest did not return");
            require(result.registers[0]==12 && result.registers[15]==kReturn,"incorrect arithmetic return");
            require(result.dispatches>0 && result.budget_remaining<cfg.budget,"native dispatch not charged");
            if(scenario=="memory") require(mem.read32(kData)==12 && result.registers[2]==12,"guest load/store did not round trip");
        } else if(scenario=="svc") {
            require(result.reason==dsn::StopReason::svc && result.svc_number==0x42 && result.svc_requests==1,
                    "SVC not intercepted");
            require(result.registers[0]==9 && result.registers[15]==kCode+8,"SVC context mismatch");
        } else if(scenario=="budget") {
            require(result.reason==dsn::StopReason::budget,"instruction budget did not stop guest");
        } else if(scenario=="missing") {
            require(result.reason==dsn::StopReason::missing_code && result.missing_address==cfg.entry &&
                    result.dispatches==0,"missing entry did not stop cleanly");
        }
        std::cout<<"runtime scenario="<<scenario<<" PASS stop="<<dsn::stop_name(result.reason)
                 <<" r0="<<result.registers[0]<<" r2="<<result.registers[2]
                 <<" dispatches="<<result.dispatches<<" budget-used="<<(cfg.budget-result.budget_remaining)
                 <<" fallback-requests="<<result.fallback_requests<<" svc-requests="<<result.svc_requests<<'\n';
    } catch(const std::exception& e) { std::cerr<<"runtime probe: "<<e.what()<<'\n'; return 1; }
}
