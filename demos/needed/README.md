# When the Source Does Not Tell

In [the first test with blind readers](../real-bugs/blind.md), readers with only the source found every bug. So that test did not show that anybody needs the wire.
This is a harder one. In each case the mistake cannot be settled by reading, because what happens depends on things that are not in the source: what is stored in a device, and when something comes.

**These cases were made for that purpose.** So the result will not say how often such mistakes happen. It will say whether the tool settles one when there is one.

## The rules

Written and committed before the search for cases, before any case was made, and before any reader was started.

### The cases

A case is one of these five kinds:

- **shared**: a buffer that somebody else fills before it is sent
- **stale**: an old value is used after it has changed
- **overwritten**: a function writes over a structure that is not its own
- **order**: at the start, things happen in the wrong order
- **thread**: a second thread uses the same device in between

A case needs all of this:

1. A wrong byte goes over the I2C bus. A script checks it, without looking at any line of the source.
2. The same symptom fits at least three places in the source, and the source alone does not say which of them it was.
3. The program has several files and a few hundred lines. It always does the same on the simulated board.
4. The true lines are fixed in a file before the first reader starts.

**Public bugs come first.** [`search.py`](search.py) looks at Zephyr, NuttX, RIOT and esp-idf-lib, at the same states of their history as [the author exam](../author/exam/list.md#the-rule) and [`riot.md`](../real-bugs/riot.md). It takes a fix if

- it changes one `.c` file of a driver, by at most 40 lines, and that file mentions I2C;
- its message has one of these words: *stale*, *race*, *shared buffer*, *overwrite* or *overwritten*, *clobber*, *out of sync*, *init order* or *initialization order*, *reentrant*, *shadow*, *cached*.

I read the newest 15 of each project, so 60 at most, and no more. A fix for a memory-safety bug is out, and is not named.
If a public bug meets the four points above, it is a case. Where none does, I plant one in a program of my own, and the table says so.

The aim is six cases. Four are the least. A case is thrown out before the first reader starts if the wrong byte does not appear, or if the debugger itself does not start with it. It is not thrown out because the tool gives no answer.

### The readers

The readers are AI agents (Claude), and not people. Each one is fresh, gets one case, and has one try. There are two groups, with two readers each for every case:

| | TOOL | SOURCE |
|---|---|---|
| The complete source, and what the registers of the devices mean | yes | yes |
| The symptom, as a user says it | yes | yes |
| What is stored in the devices, and when things happen | only what it finds with GDB | no, and the text says so |
| `./gdb.sh`, a session with GDB on the simulated board | at most 6 | no |
| Looking at the source | without a limit | without a limit |

Both get the same question: **which line did it?** That is the line that made the wrong value, or that put it where it was sent from, in the run that the user saw. It is not the question of what else could be better in this program.
Both end with one line of the source and with how sure they are, from 0 to 100.

### The scoring

`score.py` compares the line with the true lines. There are one to four for each case, because some mistakes have two ends, such as taking a copy and writing it back. They are all in one function.

- **The number that counts:** the answers that name a true line, for each group.
- The second number: the answers in the right function.
- Next to them: how sure the readers were when they were right, and when they were wrong.

Every reader that is started is in the table. A reader that gives no answer counts as wrong. A reader is started again only if its session broke for a cause outside of the test, and the page says so.

A source reader can name a real weakness that did not act in this run. That counts as wrong here, and the page has to say that such an answer is not useless.

**The page is published also if SOURCE wins**, or if both do equally well.

### What I expect

With two readers in each group for every case: TOOL names a true line in 9 of 10, SOURCE in 3 of 10. I expect SOURCE to be less sure, and to say so.
I know the tool, and I make the cases. Nobody should take this for a neutral test. What speaks for it is that the rules, the cases and the true lines stand in the history before the first answer.
