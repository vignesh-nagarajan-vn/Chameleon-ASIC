#!/usr/bin/env bash
# Builds the IRMP library that sigrok's decoder ir_irmp calls: scripts/irmp.sh prints the path of libirmp.so.
# Its source is a part of libsigrokdecode (irmp/, by Frank Meyer, GPL version 2 or later). It is fetched at a fixed
# commit into a folder that git ignores, and it is not changed. It asks for two headers, glib.h and Python.h, only
# to lock the library against a second thread. The two small ones here do nothing, because nothing here has threads.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
commit=71f451443029322d57376214c330b518efd84f88
sum=$(cat "$0" | sha256sum | cut -c1-12)
dir=$root/test/irmp/build/$sum lib=$root/test/irmp/build/$sum/libirmp.so
if [[ ! -s $lib ]]; then
  mkdir -p "$root/test/irmp/build"
  tmp=$(mktemp -d "$root/test/irmp/build/tmp.XXXXXX")
  trap 'rm -rf -- "$tmp"' EXIT
  git -C "$tmp" init -q source
  git -C "$tmp/source" fetch -q --depth 1 https://github.com/sigrokproject/libsigrokdecode "$commit"
  git -C "$tmp/source" checkout -q FETCH_HEAD -- irmp COPYING
  mkdir "$tmp/headers"
  cat > "$tmp/headers/glib.h" <<'H'
#include <stdlib.h>
typedef int GMutex;
#define g_mutex_init(m) ((void)(m))
#define g_mutex_lock(m) ((void)(m))
#define g_mutex_unlock(m) ((void)(m))
#define g_mutex_trylock(m) ((void)(m), 1)
#define g_malloc malloc
#define g_malloc0(n) calloc(1, n)
#define g_free free
H
  cat > "$tmp/headers/Python.h" <<'H'
typedef int PyGILState_STATE;
#define PyGILState_Ensure() 0
#define PyGILState_Release(s) ((void)(s))
#define Py_BEGIN_ALLOW_THREADS
#define Py_END_ALLOW_THREADS
H
  "${CC:-cc}" -shared -fPIC -O2 -w -Wl,-soname,libirmp.so -I"$tmp/headers" -o "$tmp/libirmp.so" "$tmp/source/irmp/irmp-main-sharedlib.c" >&2
  mkdir -p "$dir"
  mv "$tmp/libirmp.so" "$lib"
fi
echo "$lib"
