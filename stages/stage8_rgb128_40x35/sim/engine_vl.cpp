// Independent cycle-accurate two-state RTL regression. XSim is used as
// the four-state reference. No reconstruction algorithm in this driver.
#include "Vs8_engine.h"
#include "verilated.h"
#include <stdexcept>
#include <fstream>
#include <iostream>
#include <cstdint>
#include <vector>
#include <string>
#include <chrono>
using namespace std;
// +save-rgb writes values sampled at the synchronous host port, never the
// comparator input. The run script reserves an empty subdirectory.
static bool capture=false;
void check(bool ok,const string& reason) {
    if(!ok) throw runtime_error(reason);
}
vector<uint32_t> read_hex(const string& path, int n){
    ifstream f(path); vector<uint32_t> a(n);
    check(f.good(),"missing "+path);
    for(auto& v:a)check(bool(f>>hex>>v),"bad input "+path);
    uint32_t extra;
    check(!(f>>hex>>extra),"extra values in "+path);
    return a;
}
struct Device {
    Vs8_engine top;
    uint64_t elapsed=0;
    void tick(){
        top.clk=0;top.eval();top.clk=1;top.eval();elapsed++;
        check(!Verilated::gotFinish(),"simulation terminated");
    }
    Device() {
        top.rst_n=0;top.clear=0;top.input_write=0;top.start=0;
        top.profile=0;top.host_read_en=0;top.input_data=0;top.input_addr=0;top.host_read_addr=0;
        for(int i=0;i<8;i++)tick();
        top.rst_n=1; tick();
    }
    void reset(){
        top.input_write=top.start=top.host_read_en=0;
        top.clear=1;tick();top.clear=0;tick();
        check(top.ready&&!top.done&&!top.failed&&top.total_cycles==0&&top.finished_mask==0,"CLEAR");
    }
    void push(const vector<uint32_t>& y){
        for(unsigned i=0;i<y.size();i++){
            top.input_write=1;top.input_addr=i;top.input_data=y[i];tick();
        }
        top.input_write=0;
    }
    void go(int profile){
        top.profile=profile;top.start=1; tick(); top.start=0;
        top.profile=3-profile;
    }
    void negative(const vector<uint32_t>& y){
        reset();go(3);check(top.failed&&top.error_reason==2,"empty START");
        reset();top.input_addr=1;top.input_write=1;tick();top.input_write=0;
        push(y);go(3);check(top.failed&&top.error_reason==2,"wrong order");
        for(uint32_t m: {262145u,uint32_t(-262145)}){
            auto invalid=y;invalid[0]=m;reset();push(invalid);go(3);
            check(top.failed&&top.error_reason==1,"measurement bound");
        }
        for(int old=0;old<3;old++){
            reset();push(y);go(old);
            check(top.failed&&top.error_reason==2,"wrong profile must be rejected");
        }
        reset();push(y);go(3);tick();go(3);
        check(top.failed&&top.error_reason==2,"duplicate START");
        reset();push(y);go(3);
        for(int i=0;i<24682;i++)tick();
        check(top.running,"mid-frame reset trial");
        reset();
        cout<<"PASS vl negative startup/order/range/profile-lock/duplicate/abort"<<endl;
    }
    void execute(const string& dir,const string& profile,int code,int expected_ticks,int outer) {
        check(profile=="quality"&&code==3&&expected_ticks==4570395&&outer==40,"not a release job");
        auto t=chrono::steady_clock::now();
        auto y=read_hex(dir+"/packed_rgb128_meas_12288.mem",12288);
        
        reset();push(y);go(code);
        check(top.running,"start rejected");
        uint64_t base=elapsed;
        while(top.running&&elapsed-base<30000000)tick();
        if(expected_ticks==-1){
            check(top.failed&&!top.done&&top.error_reason==1,"expected range rejection");
            top.host_read_en=1;top.host_read_addr=0;
            for(int i=0;i<6;i++){tick();check(!top.host_read_valid,"read after failure");}
            cout<<"PASS vl "<<dir<<" "<<profile<<" -1 0 "
                <<chrono::duration<double>(chrono::steady_clock::now()-t).count()<<" s_simulator"<<endl;
            return;
        }
        auto gold=read_hex(dir+"/"+profile+".mem",49152);
        check(top.done&&!top.failed&&top.finished_mask==7&&top.channel==2&&top.iteration==outer-1,
              "state error, reason="+to_string(top.error_reason)+" iter="+to_string(top.iteration));
        check(top.total_cycles==elapsed-base&&top.total_cycles==expected_ticks,"unexpected ticks "+to_string(top.total_cycles));
        check(top.cycles_r==top.cycles_g&&top.cycles_b==top.cycles_g&&3*top.cycles_r==top.total_cycles,"channel timer sum");
        ofstream sink;
        if(capture) {
            string short_name=dir.substr(dir.find_last_of('/')+1);
            sink.open("capture/"+short_name+"_"+profile+".bin",ios::out|ios::binary|ios::trunc);
            check(sink.good(),"open capture");
        }
        unsigned addr=0,retired=0;
        for(unsigned cycle=0;cycle<60000;cycle++) {
            top.host_read_en=addr<gold.size() && cycle%47!=5;
            if(top.host_read_en) top.host_read_addr=addr++;
            tick();
            if(top.host_read_valid){
                if(capture){
                    sink.put(char(top.host_read_data&255));sink.put(char(top.host_read_data>>8));
                }
                check(retired<gold.size()&&gold[retired]==top.host_read_data,"output mismatch at "+to_string(retired));
                retired++;
            }
            if(retired==gold.size())break;
        }
        check(retired==gold.size(),"incomplete retirement");
        if(capture){sink.close();check(sink.good(),"capture failed");}
        top.host_read_en=1;top.host_read_addr=49152;
        for(int i=0;i<6;i++){tick();check(!top.host_read_valid,"illegal RAM address accepted");}
        cout<<"PASS vl "<<dir<<" "<<profile<<" "<<top.total_cycles<<" "<<retired<<" "
            <<chrono::duration<double>(chrono::steady_clock::now()-t).count()<<" s_simulator"<<endl;
    }
};
int main(int argc,char** argv){
    try {
        Verilated::commandArgs(argc,argv);
        capture=(argc==2&&string(argv[1])=="+save-rgb");
        Device dev;
        dev.negative(read_hex("packed_rgb128_meas_12288.mem",12288));
        string dir,profile;int code,ticks,outer,n=0,guards=0;
        while(cin>>dir>>profile>>code>>ticks>>outer){
            dev.execute(dir,profile,code,ticks,outer);if(ticks==-1)guards++;else n++;
        }
        dev.top.final();
        check(n>0,"empty workload");
        cout<<"PASS vl batch frames="<<n<<" components="<<n*49152<<" guards="<<guards<<" result=OK"<<endl;
        return 0;
    }catch(const exception& e){
        cerr<<"FAIL vl "<<e.what()<<endl;
        return 1;
    }
}
