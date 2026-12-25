// One bit of a register, a memory word or a line, for the proofs in this folder.
//
// A bit is 0, 1, ANY (could be either), or a tag: "bit k of the byte that the
// controller is sending", of the byte that the device is sending, or of a byte
// that the host put in its place. A tag can also know its level. Level and tag
// are kept apart on purpose: the lines need levels, and the theorem is about
// where a bit comes from, so one run stands for every value of the data.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

typedef uint8_t Bit;
enum : Bit { ZERO = 0, ONE = 1, ANY = 2 };
enum Source { CONTROLLER = 0, DEVICE = 1, HOST = 2 };

// 1 vv ss kkk: level (0 unknown, 1 low, 2 high), source, index. 128 to 255.
inline Bit tag(int source, int k, int level = -1) {
  return Bit(0x80 | (level + 1) << 5 | source << 3 | k);
}
inline bool is_tag(Bit b) { return b & 0x80; }
inline int level_of(Bit b) { return is_tag(b) ? ((b >> 5) & 3) - 1 : b == ANY ? -1 : b; }
inline Bit without_level(Bit b) { return is_tag(b) ? Bit(b & 0x9F) : b; }
inline bool same_tag(Bit b, int source, int k) {
  return is_tag(b) && without_level(b) == tag(source, k);
}
inline int source_of(Bit b) { return (b >> 3) & 3; }

// The choices of one step. Every combination is tried: `next` moves on to the
// next one. A `wait` choice of 0 means that this party does nothing yet.
struct Choices {
  std::vector<uint8_t> taken, sizes;
  size_t at = 0;
  bool passive = true;                // nobody outside the chip acted
  int pick(int n) {
    if (at == taken.size()) taken.push_back(0), sizes.push_back(uint8_t(n));
    return taken[at++];
  }
  bool act() {
    bool yes = pick(2);
    if (yes) passive = false;
    return yes;
  }
  bool next() {
    while (!taken.empty() && taken.back() + 1 == sizes.back()) taken.pop_back(), sizes.pop_back();
    if (taken.empty()) return false;
    taken.back()++;
    return true;
  }
  void restart() { at = 0, passive = true; }
};
