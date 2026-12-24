# Typing at the GDB Prompt

Tested on 2026-12-24 at commit `0bc300f`, on `demos/breakpoints/play.sh`, with GDB 15.1 (Ubuntu 24.04) and GDB 17.1 (Ubuntu 26.04). First version, after part 1 (by hand, in a pseudo-terminal). The random sessions of part 2 are not in yet.

## Findings so far

1. **Ctrl-C is often ignored** when a watchpoint passes bytes silently: a false condition, `ignore`, or a `watch` whose value does not change. `stepi 1000000` too. Project fault, cause found.
2. **`rwatch *0x480000` is refused** with "too many hardware breakpoints". It is one of the first things a GDB user types. Message and README.
3. **`signal SIGINT` ends the session.** Every later command says "the target is running". Project fault, rare command.
4. **`record` crashes GDB** at the next step. A fault in GDB, but a user who knows reverse debugging may type it.

Details, command files and fixes follow in the final version.
