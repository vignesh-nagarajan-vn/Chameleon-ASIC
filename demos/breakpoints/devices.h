// The devices on the simulated I2C buses: an LM75 temperature sensor and a
// 24C02 EEPROM. Written from the I2C specification and the two data sheets. They
// see the lines and nothing else, and pull SDA low through `pull`.
#pragma once

#include <cstdint>

struct Pull { bool scl = false, sda = false; };

// A target with a register pointer. Devices differ in what a byte means.
struct Device {
  uint8_t address;
  explicit Device(uint8_t a) : address(a) {}
  virtual ~Device() {}
  virtual void begin(bool) {}
  virtual void write(int n, uint8_t b) = 0; // n-th byte after the address
  virtual uint8_t read(int n) = 0;
  Pull pull;

  void clock(bool scl, bool sda) {
    bool pscl = scl_, psda = sda_;
    scl_ = scl; sda_ = sda;
    if (pscl && scl && psda != sda) {       // START or STOP
      pull.sda = false;
      state = sda ? IDLE : ADDRESS;
      count = shift = 0;
      return;
    }
    if (state == IDLE) return;
    if (!pscl && scl) {
      if (count < 8) shift = (shift << 1 | sda) & 0xFF;
      else nack = sda;
      count++;
    } else if (pscl && !scl) {
      fall();
    }
  }

 private:
  enum { IDLE, ADDRESS, WRITE, READ } state = IDLE;
  bool scl_ = true, sda_ = true, nack = false, fresh = false;
  int count = 0, shift = 0, n = 0;
  uint8_t out = 0;

  void fall() {
    if (count == 8) {
      if (state == ADDRESS) {
        if (shift >> 1 != address) { state = IDLE; return; }
        state = shift & 1 ? READ : WRITE;
        begin(shift & 1);
        n = 0;
        fresh = true;
        pull.sda = true;
      } else if (state == WRITE) {
        write(n++, shift);
        pull.sda = true;
      } else {
        pull.sda = false;                   // the controller's ACK
      }
    } else if (count == 9) {
      count = shift = 0;
      pull.sda = false;
      if (state == READ) {
        if (!fresh && nack) { state = IDLE; return; }
        fresh = false;
        out = read(n++);
        pull.sda = !(out >> 7 & 1);
      }
    } else if (state == READ && count) {
      pull.sda = !(out >> (7 - count) & 1);
    }
  }
};

struct Lm75 : Device {                      // four registers, 2 bytes each
  uint8_t reg[4][2] = {{21, 0}, {0, 0}, {75, 0}, {80, 0}};
  int ptr = 0;
  Lm75() : Device(0x48) {}
  void write(int n, uint8_t b) override {
    if (n == 0) ptr = b & 3;
    else if (n <= 2 && ptr) reg[ptr][n - 1] = b;
  }
  uint8_t read(int n) override { return reg[ptr][ptr == 1 ? 0 : n & 1]; }
};

struct Eeprom : Device {                    // 256 bytes, pages of 8
  uint8_t mem[256], ptr = 0;
  Eeprom() : Device(0x50) { for (auto &b : mem) b = 0xFF; }
  void write(int n, uint8_t b) override {
    if (n == 0) { ptr = b; return; }
    mem[ptr] = b;
    ptr = (ptr & 0xF8) | ((ptr + 1) & 7);
  }
  uint8_t read(int) override { return mem[ptr++]; }
};
