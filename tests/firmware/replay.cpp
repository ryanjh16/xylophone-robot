// Compile with C++17 and this folder on the include path. No physical I/O.
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include "Wire.h"
#include "../../firmware/XylophonePlayer/XylophonePlayer.ino"

void require(bool condition, const char* why) {
  if (!condition) throw std::runtime_error(why);
}
std::string command(const std::string& cmd) {
  Serial.output.clear();
  for (char c : cmd) Serial.input.push_back(c);
  Serial.input.push_back('\n');
  loop();
  require(!Serial.output.empty(),"missing reply");
  return Serial.output.back();
}
void expect(const std::string& cmd,const std::string& result) {
  if (command(cmd)!=result) throw std::runtime_error("unexpected reply to "+cmd);
}
void advance(unsigned ms) {
  for (unsigned i=0;i<ms;i++) { clockMs++; loop(); }
}

int main(int argc,char** argv) {
  try {
    setup();
    expect("HELLO","XYLO 1 640");
    expect("CFG 64 25000 0 700 2300 1 750 2300 2 750 2250","OK");
    expect("LOAD 2","OK"); expect("P 0 1500 1500 1500","OK");
    expect("RUN","ERR invalid command or data");
    require(Wire.transactions==0,"partial score moved the arm");
    expect("LOAD 2","OK"); expect("P 0 180 1500 1500","ERR invalid command or data");
    require(Wire.transactions==0,"invalid pulse moved the arm");
    auto loadTest = []() {
      expect("LOAD 2","OK"); expect("P 0 1500 1500 1500","OK");
      expect("P 2200 1800 1600 1450","OK"); expect("RUN","RUNNING");
      require(led,"missing start sync LED");
    };
    loadTest(); advance(400);
    require(lastUs[0]>1500 && lastUs[0]<1800,"interpolation");
    expect("STOP","STOPPED");
    unsigned writes = Wire.transactions; advance(2000);
    require(state==IDLE && Wire.transactions==writes,"STOP did not hold");
    loadTest(); advance(1510);
    require(state==IDLE && Serial.output.back()=="ERR heartbeat timeout","lost heartbeat");
    loadTest(); Wire.fail=true; advance(100); Wire.fail=false;
    require(state==IDLE && Serial.output.back()=="ERR PCA9685 bus","I2C error did not stop");
    if (argc!=2) throw std::runtime_error("supply the framed trajectory text");
    std::ifstream input(argv[1]);
    require(input.good(),"trajectory unreadable");
    std::string line; unsigned points=0;
    while (std::getline(input,line)) {
      if (line.empty()) continue;
      if (line.back()=='\r') line.pop_back();
      if (line.rfind("P ",0)==0) points++;
      expect(line,line=="RUN"?"RUNNING":"OK");
    }
    require(state==PLAYING && points>20,"incomplete demonstration upload");
    uint32_t planned=0;
    for (uint16_t i=0;i<loaded;i++) planned+=frames[i].dt;
    uint32_t start=clockMs;
    for (uint32_t i=0;i<planned+30 && state==PLAYING;i++) {
      if (i%250==0) expect("PING","PONG");
      advance(1);
    }
    require(state==IDLE && Serial.output.back()=="DONE","valid trajectory did not finish");
    require(clockMs-start>=planned && clockMs-start<=planned+8,"schedule drift");
    require(!led,"sync LED remained on");
    for (int i=0;i<3;i++) require(lastUs[i]==frames[0].us[i],"did not return to park");
    std::cout<<"PASS: partial upload, pulse bounds, interpolation, STOP, heartbeat, I2C error; "
             <<points<<" frames in "<<(clockMs-start)<<" ms (planned "<<planned<<" ms).\n";
    return 0;
  } catch(const std::exception& ex) {
    std::cerr<<ex.what()<<"\n"; return 1;
  }
}
