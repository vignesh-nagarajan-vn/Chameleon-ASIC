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

<!-- results: score.py -->
| Protocol | Minutes | Words | Own test, run again | Planted fault noticed | The judge reads the same values | Rules that the judge found broken | Done |
|---|---|---|---|---|---|---|---|
| [pcd8544](results/pcd8544) | 33 | 12 | 4 of 4 | Yes | Yes (12 values) | None | **Yes** |
| [ev1527](results/ev1527) | 44 | 46 | 3 of 3 | Yes | Yes (9 values) | None | **Yes** |
| [sent](results/sent) | 50 | 45 | 3 of 3 | Yes | Yes (5 values) | None | **Yes** |
| [biss_c](results/biss_c) | 34 | 20 | 4 of 4 | Yes | Yes (5 values) | None | **Yes** |
<!-- end of results -->

- **The judge agreed with all four,** and I had predicted three. It did not know the values, and its decoders were written from the pool's text alone.
- **The time counts from the start to the report.** The first own test passed after 2, 5, 9 and 33 minutes. Most of the rest was the last step of the guide, which took more than 20 minutes because the computer was busy with other work.
- **What they handed in** is in [results](results), as it was. I only repaired the links in their pages.
- **They guessed the same kinds of things:** how a wait gives up, when an input is sampled, and what to do with a frame that lasts 50 ms. [The guide](../../docs/adding-a-protocol.md) says them now. No stranger has tried it since.
- **A mistake of mine:** I gave them clones without the history, and the guide says that two checks fail then. They did, in all four clones, and each stranger had to find out why.

## What This Does Not Show

- **The strangers know these protocols,** from their training, and so does the judge. Nobody here tests a protocol that is in no book.
- **The texts of the pool are mine,** written from memory. So this shows that the chip does what the text says, and not that a real display or sensor works with it.
- **Each of them got this project's `CLAUDE.md` in its context by itself,** and could read all other programs. The one for `pcd8544` read [`st7735`](../../programs/st7735/README.md), a bus of the same kind.
- **Not fully apart:** at the end, the stranger of `pcd8544` started a check of this repository in the clones of the other three, to see if it failed there too. Its own program was done then, and it did not open theirs.
- It is a simulation, and two of the four are receivers, whose sender is a model that the stranger wrote.
