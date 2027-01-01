# The author exam: a second list of driver bugs that others made and fixed

`rewind` takes the recording of a bus and the program, runs the program again, and follows one wrong byte back to the lines of C that computed it.
This page fixes the exam for it, before it runs: which bugs, which byte is wrong and which is right, and how a result is scored.

It was written by a session that had not seen `rewind` or anything about how it works inside, and that does not run the exam.
No bug was chosen or dropped by how well such a tool could do.

## The rule

There are two groups. In both, commits are taken newest first, and no bug is taken that this project has used before.

**Group A is Zephyr**, with the rule of [the first list](../../real-bugs/list.md#the-rule), points 1 to 7, without a change.
The first list stopped at number 121 of 268. This one goes on at 122 and reads to the end.

**Group B is two more projects:** [NuttX](https://github.com/apache/nuttx), and [esp-idf-lib](https://github.com/UncleRus/esp-idf-lib), a collection of I2C drivers for the ESP32. The rule is the same, with these differences:

- The history up to [`7c0ce817`](https://github.com/apache/nuttx/commit/7c0ce817d094c5057778864a26f546ae947c19a4) and [`90374c67`](https://github.com/UncleRus/esp-idf-lib/commit/90374c67c5c6411553b35354e09ba75d917dddd3), from 2010 on. RIOT had no first year either, for the same reason: there are fewer drivers.
- The folders of NuttX are `drivers/` with `sensors`, `timers` (its clocks are there), `eeprom`, `ioexpander`, `leds`, `power` and `analog`. They are the same kinds of device as in point 2. For esp-idf-lib it is `components`.
- The search stops at five bugs in each project, so that neither fills the list.
- A change to an example program does not count as a second `.c` file.

[`candidates.py`](candidates.py) applies points 1 and 2. It finds 147 commits for Zephyr (numbers 122 to 268), 88 for NuttX and 101 for esp-idf-lib.
This rule for group B was written and committed before any change of group B was read. Group A had been read by then, and gave too few for 20.
