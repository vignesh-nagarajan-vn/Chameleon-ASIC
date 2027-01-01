// The devices of demos/suspect: those of ../real-bugs and ../wrong-bytes, unchanged, and
// around them what makes two good runs different from each other. build.sh puts copies of
// the two files into build/, where "int count = -1" and the number of polls follow SEED.
//
//   SEED=n     n = 0: as in the other demos. Else: other readings, other numbers of polls
//   KEEP=r:v,r:v,...   the device kept its power: register r starts with v (in hex)
//
// And four devices that do not acknowledge while they are busy, for the bugs of bus.toml.
#pragma once

#include <cstdlib>
#include <sstream>

static uint32_t seeded(uint32_t a, uint32_t b = 0) {      // any number, the same for the same SEED
  static const char *text = getenv("SEED");
  static const uint32_t seed = text ? atoi(text) : 0;
  uint32_t x = seed * 2654435761u ^ a * 40503u ^ b * 2246822519u;
  for (int i = 0; i < 3; i++) x = (x ^ x >> 15) * 2246822519u;
  return seed ? x ^ x >> 13 : 0;
}
static int polls() { static int n; return getenv("SEED") ? int(seeded(1, n++) % 2) : 1; }     // more, and bmp180 gives up
static int first(int from) { return from + int(seeded(2) % 8); }

#include "models.h"
#include "table.h"
#undef make_device
#undef make_table
namespace second {      // the list of ../author/exam
#include "table2.h"
}
#undef make_device

// Registers that a driver reads and does not choose: results, pins, clocks, factory values.
// Taken from the names in the headers of the drivers, before any of them ran here.
static const std::map<std::string, std::vector<std::pair<int, int>>> READINGS = {
  {"mcp9600", {{0x00, 0x03}}}, {"pcf8523", {{0x04, 0x09}}}, {"pcal6524", {{0x00, 0x02}}},
  {"max30210", {{0x09, 0x0A}}}, {"adxl367", {{0x08, 0x0A}, {0x0E, 0x15}}}, {"2smpb_02e", {{0xA0, 0xB8}, {0xF7, 0xFC}}},
  {"mmc56x3", {{0x00, 0x09}}}, {"bmi270", {{0x04, 0x17}}}, {"bma4xx", {{0x0A, 0x17}}},
  {"lsm9ds0_mfd", {{0x05, 0x0D}, {0x28, 0x2D}}}, {"pac194x", {{0x02, 0x1B}}}, {"icm40627", {{0x1D, 0x2A}}},
  {"pcal9539", {{0x00, 0x01}}}, {"tmag5273", {{0x10, 0x17}, {0x19, 0x1B}}}, {"lsm9ds0_gyro", {{0x26, 0x26}, {0x28, 0x2D}}},
  {"tsl2540", {{0x94, 0x97}}}, {"rv8263", {{0x04, 0x0A}}}, {"pcf8563", {{0x02, 0x08}}},
  {"bq274xx", {{0x02, 0x05}, {0x08, 0x15}, {0x1C, 0x21}, {0x40, 0x42}}},      // the first bytes of the block: learned values
  {"tcs37727", {{0x94, 0x9D}}},
  // The second list
  {"bq27427", {{0x02, 0x05}, {0x08, 0x15}, {0x1C, 0x21}, {0x40, 0x42}}}, {"bq274xx_energy", {{0x02, 0x05}, {0x08, 0x15}, {0x1C, 0x21}, {0x40, 0x42}}},
  {"as6212", {{0x00, 0x00}}}, {"adxl345", {{0x32, 0x37}}}, {"pcal6534", {{0x00, 0x04}}}, {"adp5585", {{0x15, 0x16}}},
  {"rx8130ce", {{0x10, 0x16}}}, {"ds1307", {{0x01, 0x06}}}, {"rv3028", {{0x00, 0x06}, {0x1B, 0x1F}}}, {"ads1119", {{0x10, 0x11}}},
  {"bmi160", {{0x04, 0x17}, {0x20, 0x21}}}, {"max17055", {{0x08, 0x0C}, {0x12, 0x17}}}, {"bmi08x_gyro", {{0x02, 0x07}, {0x82, 0x87}}},
  {"lsm6dsl", {{0x20, 0x2D}}}, {"nx_lis2mdl", {{0x68, 0x6F}}}, {"nx_mcp23x17", {{0x13, 0x13}}}, {"nx_tca64xx", {{0x01, 0x01}}},
  {"nx_mpu60x0", {{0x3B, 0x48}}}, {"esp_ads111x_queue", {{0x00, 0x00}}}, {"esp_ads111x_start", {{0x00, 0x00}}}, {"esp_pca9557", {{0x00, 0x00}}},
  {"esp_pcf8563", {{0x02, 0x08}}}, {"esp_ccs811", {{0x02, 0x03}}},
};

template <class Table, class Entry> struct Now : Table {
  using Table::reg;
  bool written[256] = {}, reading[256] = {};
  uint32_t nth = 0;
  Now(const std::string &name, const Entry &e) : Table(e) {
    auto found = READINGS.find(name);
    if (found != READINGS.end())
      for (auto &span : found->second)
        for (int r = span.first; r <= span.second; r++) reading[r] = true;
    std::istringstream keep(getenv("KEEP") ? getenv("KEEP") : "");
    for (std::string pair; std::getline(keep, pair, ',');) {
      int r = std::stoi(pair, nullptr, 16);
      if (!e.fixed.count(r)) reg[r] = std::stoi(pair.substr(pair.find(':') + 1), nullptr, 16), written[r] = true;
    }
  }
  uint8_t get(int r) override {
    uint8_t v = Table::get(r);
    return reading[r] && !written[r] ? v ^ seeded(r, nth++) : v;
  }
  void set(int r, uint8_t b) override { written[r] = true; Table::set(r, b); }
};

// A device that is busy for some time answers to another address, so nobody acknowledges.
// Times are those of the data sheet, and sleeps of a millisecond and more are 1000 times
// shorter in this demo, so these times are too.
struct Busy : Registers {
  uint64_t now = 0, until = 0;
  const uint8_t own;
  uint8_t reg[256] = {};
  explicit Busy(uint8_t a) : Registers(a), own(a) {}
  void busy(int clocks) { until = now + clocks; }
  void tick() { now++; address = now < until ? 0xFF : own; }
  uint8_t get(int r) override { return reg[r]; }
  void set(int r, uint8_t b) override { reg[r] = b; }
};

inline Model *make_busy(const std::string &name);
#include "busy.h"

inline Model *make_any(const std::string &name) {
  auto found = TABLE.find(name);
  if (found != TABLE.end()) return new Now<Table, Entry>(name, found->second);
  auto other = second::TABLE.find(name);
  if (other != second::TABLE.end()) return new Now<second::Table, second::Entry>(name, other->second);
  Model *model = make_busy(name);
  return model ? model : make_device(name);
}
