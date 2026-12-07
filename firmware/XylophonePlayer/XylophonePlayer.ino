// Arduino Mega 2560 + PCA9685. Upload a complete trajectory before sending RUN.
// Time is measured from RUN on the board; serial timing never sets a note onset.
#include <Wire.h>
#include <stdlib.h>
#include <string.h>

const uint16_t MAX_FRAMES = 640;
const uint16_t HEARTBEAT_MS = 1500;
// Common signal-format range used by the course arm's Demo 3 teach controller.
// Each uploaded playlist still supplies its own three channel ranges in CFG.
const uint16_t SIGNAL_MIN_US = 400, SIGNAL_MAX_US = 3000;
struct Frame {
  uint16_t dt;
  uint16_t us[3];
};
Frame frames[MAX_FRAMES];
enum State { IDLE, LOADING, PLAYING };
State state = IDLE;
uint16_t expected = 0, loaded = 0, segment = 0;
uint8_t channel[3], pcaAddress = 0x40, prescale = 121;
uint16_t lower[3], upper[3], oscillatorKHz = 25000, lastUs[3] = {0,0,0};
bool configured = false;
uint32_t segmentStart = 0, lastUpdate = 0, lastHeartbeat = 0;
uint32_t runStart = 0;
bool syncLight = false;
char line[110];
uint8_t used = 0;
bool overflowed = false;

void stopMotion() {
  digitalWrite(LED_BUILTIN, LOW);
  syncLight = false;
  state = IDLE;
  expected = loaded = 0;
  // Active channels retain their most recent pulses and support the arm.
}

bool registerWrite(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(pcaAddress);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool initPca() {
  // Sleep while programming frequency, then wake with register auto-increment.
  if (!registerWrite(0x00, 0x30) || !registerWrite(0x01, 0x04) || !registerWrite(0xFE, prescale) ||
      !registerWrite(0x00, 0x20)) return false;
  delay(1);
  if (!registerWrite(0x00, 0xA0)) return false;
  memset(lastUs, 0, sizeof(lastUs));
  return true;
}

bool applyPose(const uint16_t *pulse) {
  const uint32_t divisor = 1000UL * (prescale + 1U);
  for (uint8_t i = 0; i < 3; i++) {
    if (pulse[i] == lastUs[i]) continue;
    uint16_t ticks = ((uint32_t)pulse[i] * oscillatorKHz + divisor/2) / divisor;
    Wire.beginTransmission(pcaAddress);
    Wire.write(0x06 + 4*channel[i]);
    Wire.write((uint8_t)0);
    Wire.write((uint8_t)0);
    Wire.write(ticks & 0xFF);
    Wire.write(ticks >> 8);
    if (Wire.endTransmission() != 0) return false;
    lastUs[i] = pulse[i];
  }
  return true;
}

void failBus() {
  stopMotion();
  Serial.println(F("ERR PCA9685 bus"));
}

bool number(char *&cursor, long lo, long hi, long &out) {
  char *token = strtok_r(NULL, " ", &cursor);
  if (!token) return false;
  char *end;
  out = strtol(token, &end, 10);
  return end != token && *end == 0 && out >= lo && out <= hi;
}

bool complete(char *&cursor) {
  return strtok_r(NULL, " ", &cursor) == NULL;
}

void reject() {
  stopMotion();  // Discard a partial upload; the previous playlist cannot restart.
  Serial.println(F("ERR invalid command or data"));
}

void handle(char *input) {
  char *cursor;
  char *cmd = strtok_r(input, " ", &cursor);
  if (!cmd) return;
  if (!strcmp(cmd, "HELLO") && complete(cursor)) {
    Serial.println(F("XYLO 1 640"));
    return;
  }
  if (!strcmp(cmd, "STOP") && complete(cursor)) {
    stopMotion();
    Serial.println(F("STOPPED"));
    return;
  }
  if (!strcmp(cmd, "PING") && complete(cursor)) {
    lastHeartbeat = millis();
    Serial.println(F("PONG"));
    return;
  }
  if (state == PLAYING) { reject(); return; }
  long value;
  if (!strcmp(cmd, "CFG") && state == IDLE) {
    configured = false;
    if (!number(cursor, 0x40, 0x77, value)) { reject(); return; }
    pcaAddress = value;
    if (!number(cursor, 20000, 30000, value)) { reject(); return; }
    oscillatorKHz = value;
    prescale = ((uint32_t)oscillatorKHz*1000UL + 102400UL) / 204800UL - 1;
    for (uint8_t i = 0; i < 3; i++) {
      if (!number(cursor, 0, 15, value)) { reject(); return; }
      channel[i] = value;
      if (!number(cursor, SIGNAL_MIN_US, SIGNAL_MAX_US-1, value)) { reject(); return; }
      lower[i] = value;
      if (!number(cursor, lower[i]+1, SIGNAL_MAX_US, value)) { reject(); return; }
      upper[i] = value;
    }
    if (channel[0] == channel[1] || channel[0] == channel[2] ||
        channel[1] == channel[2] || !complete(cursor)) { reject(); return; }
    configured = true;
  } else if (!strcmp(cmd, "LOAD") && configured && state == IDLE &&
             number(cursor, 2, MAX_FRAMES, value) && complete(cursor)) {
    expected = value;
    loaded = 0;
    state = LOADING;
  } else if (!strcmp(cmd, "P") && state == LOADING && loaded < expected) {
    Frame next;
    if (!number(cursor, loaded ? 1 : 0, loaded ? 65535L : 0L, value)) { reject(); return; }
    next.dt = value;
    for (uint8_t i = 0; i < 3; i++) {
      if (!number(cursor, lower[i], upper[i], value)) { reject(); return; }
      next.us[i] = value;
    }
    if (!complete(cursor)) { reject(); return; }
    frames[loaded++] = next;
  } else if (!strcmp(cmd, "RUN") && state == LOADING && loaded == expected && complete(cursor)) {
    if (!initPca() || !applyPose(frames[0].us)) { failBus(); return; }
    segment = 1;
    segmentStart = lastHeartbeat = lastUpdate = millis();
    runStart = segmentStart;
    digitalWrite(LED_BUILTIN, HIGH);
    syncLight = true;
    state = PLAYING;
    Serial.println(F("RUNNING"));
    return;
  } else { reject(); return; }
  Serial.println(F("OK"));
}

void tick() {
  if (state != PLAYING) return;
  uint32_t now = millis();
  if (syncLight && now-runStart >= 100) {
    digitalWrite(LED_BUILTIN, LOW);
    syncLight = false;
  }
  if (now - lastHeartbeat > HEARTBEAT_MS) {
    stopMotion();
    Serial.println(F("ERR heartbeat timeout"));
    return;
  }
  if (now - lastUpdate < 8) return;
  lastUpdate = now;
  uint32_t elapsed = now - segmentStart;
  if (elapsed > (uint32_t)frames[segment].dt + 150) {
    stopMotion();
    Serial.println(F("ERR missed motion deadline"));
    return;
  }
  while (elapsed >= frames[segment].dt) {
    if (!applyPose(frames[segment].us)) { failBus(); return; }
    segmentStart += frames[segment].dt;
    elapsed = now - segmentStart;
    if (++segment == loaded) {
      stopMotion();
      Serial.println(F("DONE"));
      return;
    }
  }
  uint16_t pose[3];
  for (uint8_t i = 0; i < 3; i++) {
    const int32_t from = frames[segment-1].us[i];
    const int32_t delta = (int32_t)frames[segment].us[i] - from;
    pose[i] = from + delta*(int32_t)elapsed/frames[segment].dt;
  }
  if (!applyPose(pose)) failBus();
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);
  Serial.begin(115200);
  Wire.begin();
  Wire.setClock(400000);
  #if defined(WIRE_HAS_TIMEOUT)
    Wire.setWireTimeout(10000, true);
  #endif
}

void loop() {
  tick();
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      line[used] = 0;
      if (overflowed) reject(); else handle(line);
      used = 0;
      overflowed = false;
    } else if (used < sizeof(line)-1 && !overflowed) {
      line[used++] = ch;
    } else { overflowed = true; }
  }
}
