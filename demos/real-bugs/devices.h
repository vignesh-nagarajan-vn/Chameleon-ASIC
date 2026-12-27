// The devices of demos/real-bugs, as one table. A device is 256 registers with a
// pointer that counts up. They start with the values below: reset values, and the
// identity that the driver asks for. There is nothing clever in here: what the
// driver writes, it can read back.
//
// `fixed` registers keep their value: identity and status.
// The class Registers and the wires are those of ../wrong-bytes and ../breakpoints.
#pragma once

#include <map>
#include <vector>

#include "../wrong-bytes/models.h"

struct Entry {
  int address;
  std::map<int, int> start, fixed;
  std::map<std::pair<int, int>, std::pair<int, int>> answers;   // {register, value} written: {register, value} after it
};

static const std::map<std::string, Entry> TABLE = {
  // Hot junction and cold junction at 0 degrees. Device ID 0x40, revision 1.0
  {"mcp9600", {0x60, {}, {{0x20, 0x40}, {0x21, 0x10}}}},
  // Control_3 after power-on: battery switch-over off. Seconds with the OS bit
  {"pcf8523", {0x68, {{0x02, 0xE0}, {0x03, 0x80}}, {}}},
  // Identities from the drivers' own headers, the rest is 0
  {"pcal6524", {0x22, {}, {}}},
  {"max30210", {0x40, {}, {{0xFF, 0x45}}}},
  {"adxl367", {0x1D, {}, {{0x00, 0xAD}, {0x02, 0xF7}}}},
  {"2smpb_02e", {0x70, {}, {{0xD1, 0x5C}}}},
  {"mmc56x3", {0x30, {}, {{0x39, 0x10}}}},
  // INTERNAL_STATUS: the configuration was loaded
  {"bmi270", {0x68, {}, {{0x00, 0x24}, {0x21, 0x01}}}},
  {"bma4xx", {0x18, {}, {{0x00, 0x12}}}},
  {"lsm9ds0_mfd", {0x1D, {}, {{0x0F, 0x49}}}},
  {"pac194x", {0x10, {}, {{0xFD, 0x6B}}}},
  // INT_STATUS: the reset is done. ACCEL_CONFIG0 and GYRO_CONFIG0 start with 0x06
  {"icm40627", {0x68, {{0x50, 0x06}, {0x4F, 0x06}}, {{0x2D, 0x10}, {0x75, 0x4E}}}},
  {"pcal9539", {0x74, {}, {}}},
  {"lp5562", {0x30, {}, {}}},
  {"tmag5273", {0x35, {}, {{0x0D, 0x01}, {0x0E, 0x49}, {0x0F, 0x54}}}},
  {"lsm9ds0_gyro", {0x6B, {}, {{0x0F, 0xD4}}}},
  {"tsl2540", {0x39, {}, {}}},
  // Device type 0x0421. Control() 0x13 opens the configuration, 0x42 closes it:
  // bit 4 of Flags()
  {"bq274xx", {0x55, {}, {{0x00, 0x21}, {0x01, 0x04}}, {{{0x00, 0x13}, {0x06, 0x10}}, {{0x00, 0x42}, {0x06, 0x00}}}}},
  {"rv8263", {0x51, {}, {}}},
  {"pcf8563", {0x51, {}, {}}},
  // RIOT. Chip IDs; SYS_CTRL2 starts with every clock off
  {"stmpe811", {0x41, {{0x04, 0x0F}}, {{0x00, 0x08}, {0x01, 0x11}}}},
  {"tcs37727", {0x29, {}, {{0x92, 0x49}}}},
};

struct Table : Registers {
  uint8_t reg[256] = {};
  const Entry &entry;
  explicit Table(const Entry &e) : Registers(e.address), entry(e) {
    for (auto &r : e.start) reg[r.first] = r.second;
    for (auto &r : e.fixed) reg[r.first] = r.second;
  }
  uint8_t get(int r) override { return reg[r]; }
  void set(int r, uint8_t b) override {
    if (!entry.fixed.count(r)) reg[r] = b;
    auto answer = entry.answers.find({r, b});
    if (answer != entry.answers.end()) reg[answer->second.first] = answer->second.second;
  }
};

inline Model *make_table(const std::string &name) {
  auto found = TABLE.find(name);
  return found == TABLE.end() ? nullptr : new Table(found->second);
}
#define make_device make_table
