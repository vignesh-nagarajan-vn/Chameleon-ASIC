# Handoff: What Is New in Real Driver Bugs

For the session that owns the write-up and the website. The first handoff is already in the pages (D-69). This is the rest, from the end of the run on 2026-12-27.

- **New page: [blind readers](../demos/real-bugs/blind.md).** AI agents looked for the first nine bugs of the list from the symptom, with the tool. A control read only the source code. **The control named the right line in 9 of 9.** So the test does not show that the wire helps. Please do not quote the readers' score without the control.
- **What may be quoted:** one reader of `bma4xx` had a guess, changed one variable in memory with GDB, and saw the right byte on the bus. Nothing was compiled. The tool can test a guess and not only find a line.
- **Numbers of the main page:** unchanged, 20, 18, 6 and 14.

A row for the AI log:

```text
| 2026-12-27 | Claude subagents, blind readers (D-69) | Looked for nine of the real bugs from the symptom, with GDB on the simulated chip ([blind.md](../demos/real-bugs/blind.md)). One more read only the source | The control without the tool did as well, and the page says so. In five sessions GDB waited for a stop that never came, and `run.py --gdb` has a time limit that keeps the output now |
```

A sentence for the limitations, in the row on real driver bugs:

```text
For the nine bugs that were tried, an AI found the line by reading the source as well as with the tool ([blind readers](../demos/real-bugs/blind.md)).
```
