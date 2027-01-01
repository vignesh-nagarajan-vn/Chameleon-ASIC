// The devices of this exam, as one table, in the way of ../../real-bugs/devices.h: 256
// registers with a pointer that counts up. They start with the values below: reset
// values, and the identity that the driver asks for. What the driver writes, it can
// read back. `fixed` registers keep their value: identity and status.
//
// Different from there: an answer can change several registers, because a gauge
// answers a question with two bytes.
#pragma once

#include <map>
#include <vector>

#include "../../wrong-bytes/models.h"

struct Entry {
  int address;
  std::map<int, int> start, fixed;
  // {register, value} written: {register, value} after it
  std::map<std::pair<int, int>, std::vector<std::pair<int, int>>> answers;
};

static const std::map<std::string, Entry> TABLE = {
  // Device type 0x0427 and chemistry A, 0x3230. Control() 0x13 opens the configuration,
  // 0x42 closes it: bit 4 of Flags()
  {"bq27427", {0x55, {}, {{0x00, 0x00}, {0x01, 0x00}},
               {{{0x00, 0x01}, {{0x00, 0x27}, {0x01, 0x04}}}, {{0x00, 0x08}, {{0x00, 0x30}, {0x01, 0x32}}},
                {{0x00, 0x13}, {{0x06, 0x10}}}, {{0x00, 0x42}, {{0x06, 0x00}}}}}},
  {"as6212", {0x48, {}, {}}},
  {"adxl345", {0x1D, {}, {{0x00, 0xE5}}}},
  {"pcal6534", {0x22, {}, {}}},
  {"adp5585", {0x34, {}, {{0x00, 0x20}}}},
  {"rx8130ce", {0x32, {}, {}}},
  // The clock is stopped (bit 7) and stands at 25 seconds
  {"ds1307", {0x68, {{0x00, 0xA5}}, {}}},
  {"rv3028", {0x52, {}, {}}},
  {"ads1119", {0x40, {}, {}}},
  // PMU_STATUS: both sensors are on
  {"bmi160", {0x68, {}, {{0x00, 0xD1}, {0x03, 0x14}}}},
  // Status: it was just switched on. VEmpty after a reset is 0xA561
  {"max17055", {0x36, {{0x00, 0x02}, {0x3A, 0x61}, {0x3B, 0xA5}},
                {{0x3D, 0x00}, {0x3E, 0x00}, {0xDB, 0x00}, {0xDC, 0x00}}}},
  // The driver sets bit 7 of the register in a read, as on SPI. The device does not mind
  {"bmi08x_gyro", {0x68, {}, {{0x00, 0x0F}, {0x80, 0x0F}}}},
  {"lp5012", {0x14, {}, {}}},
  {"bq274xx_energy", {0x55, {}, {{0x00, 0x21}, {0x01, 0x04}},
                      {{{0x00, 0x13}, {{0x06, 0x10}}}, {{0x00, 0x42}, {{0x06, 0x00}}}}}},
  {"lsm6dsl", {0x6A, {}, {{0x0F, 0x6A}}}},
  // NuttX. The LIS2MDL never says that it has new data
  {"nx_lis2mdl", {0x1E, {}, {{0x4F, 0x40}}}},
  // All pins are inputs, and pin 0 is high
  {"nx_mcp23x17", {0x20, {{0x00, 0xFF}, {0x01, 0xFF}, {0x12, 0x01}}, {}}},
  {"nx_tca64xx", {0x20, {{0x02, 0xFF}, {0x03, 0xFF}, {0x06, 0xFF}, {0x07, 0xFF}}, {}}},
  // The bit that starts a reset is cleared by it
  {"nx_mpu60x0", {0x68, {{0x6B, 0x40}}, {{0x75, 0x68}}, {{{0x6B, 0x80}, {{0x6B, 0x40}}}}}},
  // esp-idf-lib. The ADS1115 is idle, and its configuration is the one after a reset
  {"esp_ads111x_queue", {0x48, {{0x01, 0x85}, {0x02, 0x83}}, {}}},
  {"esp_ads111x_start", {0x48, {{0x01, 0x85}, {0x02, 0x83}}, {}}},
  {"esp_pca9557", {0x18, {{0x02, 0xF0}, {0x03, 0xFF}}, {}}},
  {"esp_pcf8563", {0x51, {}, {}}},
  {"esp_ccs811", {0x5A, {}, {}}},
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
    if (answer != entry.answers.end())
      for (auto &a : answer->second) reg[a.first] = a.second;
  }
};

inline Model *make_table(const std::string &name) {
  auto found = TABLE.find(name);
  return found == TABLE.end() ? nullptr : new Table(found->second);
}
#define make_device make_table
