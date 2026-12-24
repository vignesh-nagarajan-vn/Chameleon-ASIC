# Typing at the GDB Prompt

Tested on 2026-12-24 at commit `0bc300f`, on `demos/breakpoints/play.sh`, with GDB 15.1 (Ubuntu 24.04) and GDB 17.1 (Ubuntu 26.04). By hand in a pseudo-terminal, then with random sessions (`tools/fuzz_gdb.py`).

## Summary

- **The data is right.** In 436 random sessions (44,000 commands, 29,000 bytes) no byte was wrong on the wires, no edit was lost, and the history always agreed with a separate decoder of the wires. No Python traceback, no hang without Ctrl-C.
- **Ctrl-C is the weak spot.** Pressed twice quickly, it ends the session. With a condition on a watchpoint, as the README suggests, the first press is usually ignored. The two add up: a user whose press is ignored presses again.
- **`continue` from the past can run past the live byte** and let go of bytes that the user was holding.
- **Two natural commands fail in a confusing way:** `rwatch *0x480000` and `record`.
- With a trial fix for findings 2 and 3 (12 lines in, 6 out, not committed), the same 120 random sessions ran without a fault. Finding 1 has a one-line fix.

In the command files, `^C` is the key, which needs a real terminal. `play.sh -batch -x FILE` cannot press it. `fuzz_gdb.py --play FILE` can: `continue &^C 0.5` presses it after 0.5 s, and `&^C^C` presses it twice.

## Findings, most serious first

### 1. Ctrl-C twice in a row loses the session

    continue &^C^C 0.5

- **Expected:** the bus stops. A second Ctrl-C at the prompt only prints "Quit".
- **Happened:** "Disconnected from target." From then on every command says "The program is not being run", and nothing says how to come back.
- **How often:** 20 ms apart: 8 of 10 (GDB 15.1), 10 of 10 (GDB 17.1). In a separate test 100 ms apart: 0 of 8 and 1 of 8. 200 ms or more: 0 of 32. So a held key or a nervous double press does it, a calm second press does not. It also hit 6 of 12 random sessions with `--twice`.
- **Kind:** project fault, by a setting. `play.py:78` gives GDB `set confirm off`. The stub waits up to 0.3 s for the next byte before it answers a Ctrl-C (`PATIENCE`). A second one in that time makes GDB ask "The target is not responding to interrupt requests. Stop debugging it? (y or n)". With `confirm off` GDB answers yes by itself.
- **Fix:** remove `set confirm off` for a person at the prompt. I tried it with `-ex 'set confirm on'`: the question appears, `n` goes on, and the bus stops as it should. Then `delete` without a number and `quit` ask too. `-batch` turns questions off by itself, so scripts do not change.
- **Also:** print the way back in the help text: `target remote :PORT`. It works after every kind of disconnect that I tried.

### 2. The first Ctrl-C is often ignored when a watchpoint passes bytes silently

    rwatch *(unsigned char *) 0x480000
    condition 1 *(unsigned char *) 0x480000 > 30
    continue &^C 0.5

- **Expected:** one Ctrl-C stops the bus. The README suggests this very condition ("GDB conditions work too").
- **Happened:** nothing visible. GDB prints nothing and the bus runs on.
- **How often:** the first press was lost in 8 of 10 runs (GDB 15.1) and 7 of 10 (GDB 17.1). With `ignore 1 100000`: 6 and 5 of 10. During `stepi 1000000`: 6 and 5 of 10. With three such conditions some sessions did not stop within 5 to 8 presses. Without a silent stop: 0 of 40.
- **Kind:** project fault, two causes in `gdbstub.py`.
  - `interrupt()` (line 179) answers with the watchpoint stop, not with `T02`, if the byte is a watched one. GDB finds the condition false and goes on. The Ctrl-C is used up.
  - A Ctrl-C that crosses a stop reply on the way arrives while `running` is false, and is dropped. GDB's manual says: "Interrupts received while the program is stopped are queued and the program will be interrupted when it is resumed next time."
- **Fix (tried):** always answer an interrupt with `T02`. If the byte is watched, leave it not `shown`, so the watchpoint is named when GDB goes on. Remember a Ctrl-C that comes while stopped, answer `T02` to the next `c` or `s`, and forget it when GDB detaches. Lost presses after that: 0 of 30 (GDB 15.1). `test_ctrl_c_waits_for_the_next_byte[True]` expects the old answer and must change.

### 3. `continue` from the past can run past the live byte

    rwatch *(unsigned char *) 0x480000
    continue
    reverse-stepi
    ignore 1 1
    continue &^C 1

- **Expected:** forward "up to the byte on the live bus" (README), with "No more reverse-execution history". The live byte stays held and can still be edited.
- **Happened:** no such message. The held byte is let go and the bus runs on, here to the next temperature, 6 bytes later. If no later byte matches, it runs until Ctrl-C.
- **How often:** 5 of 5 on both GDB versions. Also 5 of 5 on both with a false condition instead of `ignore`, and with a `watch` whose value on the live byte is not new. The random sessions found it 3 times without help.
- **Kind:** project fault. At the live byte `forward()` answers with the watchpoint instead of `replaylog:end` (`gdbstub.py:290`). If GDB then passes over that watchpoint, it resumes the real bus.
- **Fix (tried):** always answer `replaylog:end` there, and leave a watched live byte not `shown`. The next `continue` then names the watchpoint. The user sees one more stop. 15 of 15 runs were right after that. Two tests in `test_reverse.py` expect the old answer: `test_the_live_bus_stops_on_a_byte_while_gdb_is_in_the_past` and `test_awatch_names_the_write_that_made_the_change`.

### 4. `rwatch *0x480000` is refused, and the reason given is wrong

    rwatch *0x480000
    continue

- **Expected:** a stop at the next temperature. This is the short form that GDB users type.
- **Happened:** "Could not insert hardware watchpoint 1 [...] You may have requested too many hardware breakpoints/watchpoints", with only one set. 5 of 5 on both versions. `print *0x480000` fails as well: "Cannot access memory at address 0x480002".
- **Kind:** a limit that the README does not state. Without a type GDB means an `int`, and each of its four bytes needs a slot. A `short` works and stops on both bytes.
- **Fix:** one line in the README and in the help text: "Always write `(char *)`. Without it GDB watches four bytes, and three fit." The stub cannot print a message at that point, because GDB takes console text only while the bus runs.

### 5. `record` crashes GDB

    record
    stepi

- **Expected:** an error, or no effect. With a normal program, `record` is how going back starts, so some users will type it.
- **Happened:** "internal-error: thread_architecture: Assertion `inf != NULL' failed", and GDB is gone. 5 of 5 on both versions. The crash comes before GDB sends the step to the stub.
- **Kind:** fault in GDB. The README does not say that `record` is not needed.
- **Fix:** say so in the README and in the help text: "The bus is recorded from the start. Do not type `record`."

### 6. `signal SIGINT` leaves a session that cannot be used

- **Happened:** "Can't send signals to this remote system", and then every command, also `detach` and `kill`, says "Cannot execute this command while the target is running". Ctrl-C does not help. 5 of 5 on both versions. Few people will type it.
- **Kind:** the stub does not know the packet `C02`, and GDB handles that badly.
- **Fix:** treat `C..` and `S..` as `c` and `s`.

### 7. Small things

- `break *0x480000`, `tbreak` and `until` fail with "Cannot access memory" or "too many hardware breakpoints". The README does not say that only watchpoints work. One line would do.
- After connecting, or after a Ctrl-C between two bytes, GDB shows `0x00000000`. If a byte arrives after that, `$pc` can stay 0 while `monitor here` names the byte. Nothing is missed.
- `monitor history` shows 33 bytes, not 32, if one of them is on the live bus.
- `set var $pc = ...` changes nothing and says nothing.
- A number that does not fit is cut by GDB without a word (300 arrives as 44).

## What works well

- The whole recipe that play.sh prints. A wrong value was found, traced back to its write and changed.
- Edits: reads and writes, twice, the same value, back to the original, and again after a trip to the past. An address that is not the one at the stop is refused, and so is a wide write. The device on the other side got the edited value, once.
- The past: to the very first byte and back, new watchpoints while there, detach and kill while there. Going back never moved the live bus. Stops are the same in both directions.
- Three watchpoints, two on one address, overlapping ones, `delete` at a stop, devices that do not exist, `commands`, `display`, `disable`, `tui`, `save breakpoints`.
- Leaving: `detach`, `kill`, `quit`, Ctrl-D and a GDB killed with `kill -9` all let the bus run on. A second GDB is turned away and does not disturb the first.
- `monitor` with a wrong word prints its three commands. The line "This is the past: it can be read, not changed" comes at the right moment.

## The script

`tools/fuzz_gdb.py` uses the standard library only. Four faults that I planted in a copy (a wrong edit, an edit at any address, a skipped byte, a short history) were all found in 12 sessions each, about 20 seconds. It finds findings 2 and 3 by itself, and finding 1 with `--twice`. A Ctrl-C lands at a random moment, so a seed does not repeat exactly.

Mistakes in my script that I corrected on the way: edits made later were counted for an earlier `print`, and a write that is taken back is rightly done again by `continue`.

## Not tested

The Linux demos with these commands, `serial-break` and `usb-break`, the limit of 65,536 bytes, a gap in the trace, `watch` and `rwatch` on one address (the README warns about it), other GDB versions, GDB on another machine. The full test suite was not run with the trial fixes, only the four breakpoint test files.

FINISHED 08:45 UTC
