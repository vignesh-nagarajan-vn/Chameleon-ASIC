// The states that a search has seen, as 128-bit fingerprints. Two states with the same
// one would count as one. With 10^8 states the chance of that is below 10^-22.
#pragma once
#include <cstdint>
#include <cstring>
#include <utility>
#include <vector>

struct Print { uint64_t a, b; };
inline bool operator==(Print x, Print y) { return x.a == y.a && x.b == y.b; }

template <class State> Print print_of(const State &s) {
  static_assert(sizeof(State) % 4 == 0, "whole words");
  uint32_t w[sizeof(State) / 4];
  memcpy(w, &s, sizeof s);
  uint64_t a = 0x9E3779B97F4A7C15, b = 0xC2B2AE3D27D4EB4F;
  for (uint32_t x : w) {
    unsigned __int128 p = (unsigned __int128)(a ^ x) * 0xD6E8FEB86659FD93ull;
    a = uint64_t(p) ^ uint64_t(p >> 64);
    unsigned __int128 q = (unsigned __int128)(b + x + 0x632BE59BD9B4E019ull) * 0xA0761D6478BD642Full;
    b = uint64_t(q) ^ uint64_t(q >> 64) ^ (b << 7);
  }
  return {a, b | 1};                  // never the empty entry
}

struct Seen {                         // fingerprint -> number of the state
  std::vector<Print> keys;
  std::vector<uint32_t> value;
  size_t mask, used = 0;
  explicit Seen(size_t n) : keys(n, Print{0, 0}), value(n), mask(n - 1) {}
  void grow() {
    Seen big(keys.size() * 2);
    for (size_t i = 0; i < keys.size(); i++) if (keys[i].b) big.add(keys[i], value[i]);
    *this = std::move(big);
  }
  // The number of the state, new or old.
  uint32_t add(Print p, uint32_t number) {
    if (used * 10 > keys.size() * 7) grow();
    size_t i = p.a & mask;
    while (keys[i].b) {
      if (keys[i] == p) return value[i];
      i = (i + 1) & mask;
    }
    keys[i] = p, value[i] = number, used++;
    return number;
  }
};
