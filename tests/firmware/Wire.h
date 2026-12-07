// Host-only Arduino/Wire stand-ins for exercising the original sketch state machine.
#pragma once
#include <cstdint>
#include <deque>
#include <string>
#include <vector>
#define F(s) s
#define LED_BUILTIN 13
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#ifdef _MSC_VER
#define strtok_r strtok_s
#endif

inline uint32_t clockMs = 0;
inline bool led = false;
inline uint32_t millis() { return clockMs; }
inline void delay(unsigned long n) { clockMs += (uint32_t)n; }
inline void pinMode(int, int) {}
inline void digitalWrite(int, int value) { led = value != 0; }

struct FakeSerial {
  std::deque<char> input;
  std::vector<std::string> output;
  void begin(long) {}
  int available() { return (int)input.size(); }
  char read() { char c = input.front(); input.pop_front(); return c; }
  void println(const char* s) { output.emplace_back(s); }
} inline Serial;

struct FakeWire {
  bool fail = false;
  std::vector<unsigned> packet;
  unsigned transactions = 0;
  void begin() {}
  void setClock(long) {}
  void beginTransmission(unsigned) { packet.clear(); }
  void write(unsigned v) { packet.push_back(v); }
  unsigned endTransmission() { transactions++; return fail ? 2 : 0; }
} inline Wire;
