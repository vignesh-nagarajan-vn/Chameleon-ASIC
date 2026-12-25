// Values for the proofs in this folder: words of bits that are 0, 1 or unknown.
//
// The program is the same for all data as long as it only copies the data. So one
// freely chosen bit of every byte is followed with its value, and all other data
// bits become unknown as soon as they are in a register. A branch on an unknown bit
// goes both ways. Nothing is assumed about which instructions look at the data: if
// one does, both outcomes are explored.
#pragma once
#include <cstddef>
#include <cstdint>
#include <functional>
#include <vector>

struct Word {                         // v: levels, u: unknown, d: data that is not followed
  uint32_t v, u, d;
};
inline Word word(uint32_t v) { return {v, 0, 0}; }
inline Word unknown(uint32_t mask) { return {0, mask, 0}; }
inline Word tidy(Word w) { w.v &= ~w.u; w.d &= ~w.u; return w; }
inline Word operator&(Word a, Word b) {
  uint32_t zero = (~a.v & ~a.u) | (~b.v & ~b.u);
  return tidy({a.v & b.v, (a.u | b.u) & ~zero, (a.d | b.d) & ~zero});
}
inline Word operator|(Word a, Word b) {
  uint32_t one = a.v | b.v;
  return tidy({one, (a.u | b.u) & ~one, a.d | b.d});
}
inline Word operator^(Word a, Word b) { return tidy({a.v ^ b.v, a.u | b.u, a.d | b.d}); }
inline Word operator~(Word a) { return tidy({~a.v, a.u, a.d}); }
inline Word operator<<(Word a, int n) { return n > 31 ? word(0) : Word{a.v << n, a.u << n, a.d << n}; }
inline Word operator>>(Word a, int n) { return n > 31 ? word(0) : Word{a.v >> n, a.u >> n, a.d >> n}; }
inline Word low(Word a, int bits) {
  uint32_t m = bits > 31 ? ~0u : (1u << bits) - 1;
  return {a.v & m, a.u & m, a.d & m};
}
// Data that is not followed loses its value.
inline Word forget(Word a) { return {a.v & ~a.d, a.u | a.d, 0}; }
// 1, 0 or 2 for "cannot tell".
inline uint8_t is_zero(Word a) { return a.v ? 0 : a.u ? 2 : 1; }
inline uint8_t equal(Word a, Word b) { return is_zero(a ^ b); }

// The choices of one step. Every combination is tried: `next` moves on to the
// next one. `act` asks whether a party outside the chip does something now, and a
// step in which none does is passive.
struct Choices {
  std::vector<uint8_t> taken, sizes;
  size_t at = 0;
  bool passive = true;
  std::function<int(int, bool)> coin;  // for a random walk: takes one way instead of all
  int pick(int n, bool acts = false) {
    if (coin) return coin(n, acts);
    if (at == taken.size()) taken.push_back(0), sizes.push_back(uint8_t(n));
    return taken[at++];
  }
  // The same as pick, but a random walk mostly takes the first way.
  int mostly(int n) { return coin && coin(16, false) ? 0 : pick(n); }
  // One plain example instead of all: everybody acts at once and sends 0101...
  bool eager = false;
  int bit(int k) { return eager ? k & 1 : pick(2); }
  bool act() {
    if (eager) { passive = false; return true; }
    bool yes = pick(2, true);
    if (yes) passive = false;
    return yes;
  }
  bool next() {
    while (!taken.empty() && taken.back() + 1 == sizes.back()) taken.pop_back(), sizes.pop_back();
    if (taken.empty()) return false;
    taken.back()++;
    at = 0, passive = true;
    return true;
  }
};
