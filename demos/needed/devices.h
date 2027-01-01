// The devices of this folder. A case has several on its bus. Each is a table of 256
// registers with a pointer that counts up. `told` gives other answers to one read after
// the other that starts at this register. The last answer stays.
//
// What is in here is what the readers are not told: README.md.
#pragma once

#include <map>
#include <string>
#include <vector>

#include "../wrong-bytes/models.h"

typedef std::vector<std::vector<int>> Told;

struct Chip : Registers {
  uint8_t reg[256] = {};
  std::map<int, Told> told;
  std::map<int, size_t> asked;
  int from = -1, at = 0;
  const std::vector<int> *now = nullptr;
  Chip(int address, std::map<int, std::vector<int>> start, std::map<int, Told> told_ = {})
      : Registers(address), told(told_) {
    for (auto &row : start)
      for (size_t i = 0; i < row.second.size(); i++) reg[row.first + i] = row.second[i];
  }
  void begin(bool read) override {
    now = nullptr;
    if (!read || !told.count(ptr)) return;
    Told &t = told[ptr];
    size_t &n = asked[ptr];
    now = &t[n < t.size() ? n++ : t.size() - 1];
    at = 0;
  }
  uint8_t read(int n) override {
    if (now && at < (int)now->size()) { ptr++; return (*now)[at++]; }
    return Registers::read(n);
  }
  uint8_t get(int r) override { return reg[r]; }
  void set(int r, uint8_t b) override { reg[r] = b; }
};

// Several devices on two wires
struct Bus {
  std::vector<Chip *> chips;
  Pull pull;
  void clock(bool scl, bool sda) {
    pull.sda = false;
    for (auto c : chips) { c->clock(scl, sda); pull.sda |= c->pull.sda; }
  }
  std::string settings() { return ""; }
};

// The settings of `relays`, and their sum
static std::vector<int> summed(std::vector<int> values) {
  int sum = 0x5A;
  for (int v : values) sum += v;
  values.push_back(sum & 255);
  return values;
}

static Told one_by_one(std::vector<int> values) {
  Told out;
  for (int v : values) out.push_back({v});
  return out;
}

inline Bus *make_bus(const std::string &name) {
  if (name == "relays")
    return new Bus{{
        new Chip(0x20, {{0x03, {0xFF}}}),
        new Chip(0x48, {}, {{0x00, one_by_one({17, 18, 19, 20, 21, 21, 22, 22, 23, 23, 24, 24, 25, 25, 26, 26, 27})}}),
        new Chip(0x40, {{0x01, {31}}}, {{0x00, one_by_one({0x1E})}}),
        //                          warm cold dry hot  water      air         lamp       horn
        new Chip(0x50, {{0x10, summed({22, 18, 40, 35, 20, 6, 5, 50, 10, 29, 10, 2, 2, 22, 4, 10})}}),
    }};
  if (name == "station")
    return new Bus{{
        new Chip(0x48, {}, {{0x00, one_by_one({22, 22, 23, 23, 24, 24, 23, 24, 24, 25, 24, 24, 23, 24})}}),
        new Chip(0x51, {{0x04, {0x14, 0x07}}}),
        //                     window days alarms  hours
        new Chip(0x50, {{0x08, {11, 4, 45, 40, 6, 22}}, {0x20, {4, 0, 0, 1, 1}}}),
        new Chip(0x2A, {}, {{0x00, one_by_one({0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0})},
                            {0x01, {{'T', 0}, {'C', 0}, {'T', 0}, {'P', 0}}}}),
    }};
  if (name == "panel")
    return new Bus{{
        new Chip(0x3C, {}, {{0x7F, one_by_one({0x80, 0x00})}}),
        new Chip(0x36, {{0x06, {81}}, {0x3D, {0}}}),
        new Chip(0x29, {{0x14, {75}}}, {{0x13, one_by_one({0, 1})}}),
        new Chip(0x52, {{0x20, {0xA7, 2, 22}}}, {{0x0E, one_by_one({2, 2, 0})}}),
        new Chip(0x50, {{0x40, {208, 1, 5, 208 ^ 1 ^ 5}}}, {{0x40, {{0, 0, 0, 0}, {208, 1, 5, 208 ^ 1 ^ 5}}}}),
        new Chip(0x21, {{0x00, {0xFF}}}),
    }};
  if (name == "matrix")
    return new Bus{{
        new Chip(0x74, {}),
        new Chip(0x49, {{0x00, {23}}}),
        new Chip(0x1B, {}, {{0x05, one_by_one({50, 90, 130, 170, 210, 90, 130, 50, 170})}}),
        new Chip(0x21, {{0x00, {0xFF}}}, {{0x00, one_by_one({0xFF, 0xFD, 0xFF})}}),
        new Chip(0x29, {{0x14, {90}}}),
        //                      text    meter   keys    status   dimmer
        new Chip(0x50, {{0x30, {6, 30, 12, 29, 21, 40, 40, 110, 42, 220}}}),
    }};
  if (name == "lights")
    return new Bus{{
        new Chip(0x14, {}),
        new Chip(0x36, {{0x06, {64}}}),
        new Chip(0x21, {{0x00, {0xFF}}}),
        new Chip(0x29, {{0x14, {3}}}, {{0x14, one_by_one({60, 40, 3})}}),
        //                     porch strength fade night mood battery door night
        new Chip(0x50, {{0x60, {2, 128, 0, 2, 40, 77, 25, 79}}}),
    }};
  return nullptr;
}

#define Model Bus
#define make_device make_bus
