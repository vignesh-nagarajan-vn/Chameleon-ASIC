// What engine.hpp and bits.hpp need of the C++ library, small enough for KLEE:
// it runs a program with all the library code in it. Only the choices of a slot
// and the texts of errors use these, never the engine itself.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
namespace std {
using ::int8_t;
using ::size_t;
using ::uint16_t;
using ::uint32_t;
using ::uint64_t;
using ::uint8_t;

struct string {
  string(const char * = "") {}
};
inline string operator+(const string &a, const string &) { return a; }
inline string operator+(const char *, const string &b) { return b; }
inline string to_string(int) { return string(); }

struct runtime_error {
  runtime_error(const char *) {}
  runtime_error(const string &) {}
};

// Never filled: agree.cpp answers every choice through `coin`.
template <class T> struct vector {
  T *begin() const { return nullptr; }
  size_t size() const { return 0; }
  bool empty() const { return true; }
  void push_back(const T &) { __builtin_trap(); }
  void pop_back() { __builtin_trap(); }
  T &back() { __builtin_trap(); }
  T &operator[](size_t) { __builtin_trap(); }
};

template <class F> struct function;
template <class R, class... A> struct function<R(A...)> {
  R (*call)(A...) = nullptr;
  function &operator=(R (*f)(A...)) { call = f; return *this; }
  explicit operator bool() const { return call != nullptr; }
  R operator()(A... a) const { return call(a...); }
};
}  // namespace std
