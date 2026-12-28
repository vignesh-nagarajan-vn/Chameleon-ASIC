// Records all pins of a Verilator model of the chip, for the replay on the FPGA (fpga/acorn/).
// With PIN_TRACE=file set, one entry a change goes there: for how many clocks, the inputs before the
// clock edge and the outputs that belong to them. Without it nothing happens.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

struct PinTrace {
  std::string path;
  std::vector<uint8_t> bytes;
  uint64_t now = 0;
  uint32_t length = 0, count = 0;
  PinTrace() { if (const char *p = getenv("PIN_TRACE")) path = p; }
  void put() {
    if (!length) return;
    uint64_t low = now | (uint64_t)(length & 0x7fffff) << 41;
    for (int k = 0; k < 8; k++) bytes.push_back(low >> 8 * k);
    bytes.push_back(length >> 23);
    count++;
  }
  // call it with the inputs set, the clock low and the model evaluated
  template <class Top> void sample(Top *t) {
    if (path.empty()) return;
    uint64_t v = (uint64_t)(t->rst_n & 1) << 40 | (uint64_t)t->uio_in << 32 | (uint64_t)t->ui_in << 24 |
                 (uint64_t)t->uio_oe << 16 | (uint64_t)t->uio_out << 8 | t->uo_out;
    if (length && v == now && length < 0x7fffffff) length++;
    else { put(); now = v; length = 1; }
  }
  void save() {
    if (path.empty()) return;
    put();
    length = 0;
    size_t slash = path.find_last_of('/');
    std::string name = path.substr(slash == std::string::npos ? 0 : slash + 1);
    uint16_t len = name.size();
    FILE *f = fopen(path.c_str(), "wb");
    fwrite(&len, 2, 1, f);
    fwrite(name.data(), 1, len, f);
    fwrite(&count, 4, 1, f);
    fwrite(bytes.data(), 1, bytes.size(), f);
    fclose(f);
    path.clear();
  }
  ~PinTrace() { save(); }
};
