# Four Strangers Write a Program

Can somebody who has never seen this project teach the chip a protocol, with [the guide](../../docs/adding-a-protocol.md) alone? [One did](../../docs/first-look.md#a-stranger-with-the-guide), with a protocol that I had picked. Here a public random number picks, out of [a pool of twelve](pool.md).

The strangers are AI agents (Claude), and not people. These programs are not in the library and in no count of protocols.

## Rules

Pushed before the random number existed.

- **Number:** round **35335412** of drand quicknet, due at 13:20:00 UTC on 2027-01-01. The names of the pool are sorted by the SHA-256 of the randomness, as its 64 hex digits, with the name right behind it. The first four are taken. [`draw.py`](draw.py) does it on GitHub's servers.
- **The strangers.** Each gets a fresh clone of this repository, the text of the pool about its protocol, and the order to follow the guide. They start at the same time, know nothing of each other, and have one try of at most 60 minutes. They may read the whole repository, but not change `hw`, `src`, `tools` or other programs.
- **What they hand in:** a program, a test at the chip's pins with a partner that they write themselves, a planted fault that the test notices, and the edges of the pins in a file.
- **The judge** is one more agent. It gets the texts of the pool and the files with the edges, and it does not see the programs or the tests. It writes a reader for each protocol and says what was sent, and if all times are as described.
- **Counted as done:** the stranger's own test passes when I run it again, and the judge reads the same values as the test and finds no broken time.
- Each stranger that is started is in the table, with its time and its questions.

**Prediction.** Four of four programs pass their own test. The judge agrees with three of the four at the first try.

## Result

Not run yet.
