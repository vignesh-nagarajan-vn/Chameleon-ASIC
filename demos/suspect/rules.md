# Rules: Nobody Knows Which Byte Is Wrong

These rules are pushed to `main` before the first scored run. The first complete run counts. A run that breaks for a cause outside of the tool, such as a full disk, may be repeated, and the page then says so.

## The Bugs

Both lists were chosen by other rules, before this tool existed: the 20 of [real-bugs](../real-bugs/list.md) and the 24 of [author](../author/exam/list.md). Nothing is left out. They have separate columns and are never added. The symptoms are in [`symptoms.toml`](symptoms.toml) and [`blind.toml`](../real-bugs/blind.toml). The tool does not read them, and nobody tells it the device, the register or the byte.

## Way 1: Against Good Runs

Tried on all 44.

**What a good run is here.** The program with the repaired driver, twice, with other readings of the sensor each time (`SEED` 1 and 2 in [`devices.h`](devices.h)). So this is the case "it worked in the last release". For a bug that was there from the start, and these 20 and 24 were, nobody had such a run. The exam shows what the comparison can do for a regression. It does not show that somebody could have found these bugs with it.

**It is also an easy case.** Good and bad program differ in the fix and in nothing else. Two releases differ in more, and each intended change on the bus would be a stop.

**The bad run:** the driver before the fix, `SEED` 4. **The score** is where the first stop is:

| Result | When |
|---|---|
| At the byte | It is the wrong byte of the list (`at`, `wrong` and, where the list has it, `nth`) |
| Earlier | A byte before it. It was useful if the call stack there, or the chain of `monitor author`, has code that the fix changed, by [`score.py`](../real-bugs/score.py). Else it was harmless, but a detour |
| Later, never | As it says |
| Missing byte named | Two bugs of the first list send nothing. Right is a message that says that this register was to be written. Anything else is "somewhere else" |

The same in GDB: `monitor suspect` has to stop at the same byte as the comparison of the recording. Where the message comes only when the program is over, `monitor suspect` has to say the same at the end.

**False stops.** The repaired driver, with `SEED` 3, 5 and 6: any message counts. And once more after a warm start, `SEED` 7: the device still has the registers that run 1 left. No good run was like that, so these are counted apart.

Most of these programs set up a device and read little. So false stops are also counted with the eight drivers of [wrong-bytes](../wrong-bytes), which poll and read values, `SEED` 3 to 10. I wrote the tool with four of them (`ina219`, `bmp180`, `th02`, `dht20`), and they have a row of their own.

## Way 2: Against the Data Sheet

**Which devices.** The first five, in the order of the list, whose data sheet I can open from here. The network lets me reach www.ti.com and no other maker. That gives three: LP5562, TMAG5273 and BQ274xx. The rule for the rest: other I2C devices of TI with a Zephyr driver in the same folders, newest fix first. That gives LP5024 and TLA2024. The sheets were written from the documents. I had read the lists before, so I knew what is wrong in the first three.

Tried on the bugs whose device has a sheet: `lp5562`, `tmag5273`, `bq274xx`, and `bq274xx_energy` of the second list. The sheets of LP5024 and TLA2024 meet no bug. The score is the one above, and the false stops are those of `SEED` 3, 5 and 6.

To see how much a sheet can notice at all, each byte that the repaired driver sends is replaced by each of its 255 other values. The number is the share that the sheet refuses.

## Way 3: Against the Rules of the Bus

**No bug of the two lists breaks a rule of the bus**, as far as their descriptions say. So on the 44 this way is a count of false alarms: recordings before and after the fix in which it names anything.

**Real bugs for it.** From Zephyr's main branch since 2022-12-31, commits that change one `.c` file of a driver and have STOP, RESTART, NACK, acknowledge, bus-free, setup time or "datasheet violation" in the message or the diff of an I2C driver. I went through those 25. Five are in [`bus.toml`](bus.toml): four drivers that talk to a device that is still busy, and one that leaves too little time between STOP and START. I left out those where the cause is outside of the driver, where the fix only ignores the missing answer, and where the fix has nothing to do with the wires. No fix for a missing STOP or for SDA at the wrong time turned up. Those four faults are planted by me, in [`planted.c`](planted.c).

**This part is no exam.** I ran the tool on these five and on my four faults while I wrote it. They show what it says, not how often it is right. The devices for them ([`busy.h`](busy.h)) come from the commit messages, not from data sheets.

## Known Before the Run

- On 2027-01-01 I recorded the repaired `pcf8563` once, to see how long a recording takes. Nothing was compared. No other program of the two lists has run with this tool.
- I have read both lists, so I know the wrong bytes. The code of way 1 has no name of a device and no value from them. The ranges of readings in `devices.h` do name the devices: they come from the names in the headers of the drivers and from what I know of the parts.
- The sleeps of these programs are 1000 times shorter. Waits that a data sheet asks for are not checked, except the one in `bus.toml`, where short sleeps have their real length.

## Prediction

| | First list | Second list |
|---|---|---|
| Good runs: at the byte | 17 or 18 of the 18 that send one | 21 to 24 |
| Missing byte named | 2 of 2 | |
| In GDB the same | all | all |
| False stops with other readings | 0 to 2 of 60 | 0 to 4 of 72 |
| False stops after a warm start | 2 to 6 of 20 | 2 to 6 of 24 |
| Data sheet | 0 of 3: the wrong values are legal | 0 of 1 |
| Recordings with a broken rule of the bus | 0 | 0 to 2 |

The four drivers with readings that I have not tried: 0 to 6 false stops of 32. The sheets refuse 10% to 50% of all other values.

```bash
python3 demos/suspect/exam.py record                    # and the same with --list ../author/exam/bugs.toml --build ...
python3 demos/suspect/exam.py live
python3 demos/suspect/exam.py score
python3 demos/suspect/exam.py record --readings && python3 demos/suspect/exam.py score --readings
python3 demos/suspect/exam.py page
```
