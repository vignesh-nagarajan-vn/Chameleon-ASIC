# The Rule, Written Before the Run

**The question.** People recorded their own infrared remote controls and put the files on GitHub. Does the chip, in simulation, hear in these recordings what an independent library hears?

**The collection.** [Flipper-IRDB](https://github.com/Lucaslhm/Flipper-IRDB) at commit `677dcea60a8bcfb4071062bbb6bf518768505628` of 2026-12-08. Its LICENSE file is CC0 1.0. It is fetched when the test runs and is not copied here.

**The files.** I take every `.ir` file with at least one entry of `type: raw`, outside the folder `_Converted_`, which holds files made from other databases and not recordings. These are 761 files. They are sorted by the SHA-256 of the commit, a space and the path. The first 100 are drawn. In each of them every raw entry counts, 1,041 in all.

**What is left out, and why.**

- Entries of `type: parsed`. The Flipper stored only the numbers there, so there is no signal to play.
- This makes the test unusual: a Flipper stores a raw signal mostly when it does not know the protocol. So most of these recordings speak protocols that I have no receiver for. Sony's SIRC and Philips' RC-6 are known to it, so few or none of them will be here.
- An entry with no times or with a time of 0. It is listed as left out.
- The 38 kHz carrier. The files have only the demodulated times, and the chip gets what a receiver module would give.

**The signal.** A mark is low and a space is high, with the times of the file. A space longer than 30 ms is cut to 30 ms, and after the last mark the line is idle for 120 ms. Both readers get this line.

**The judge** is IRMP, as it is in libsigrokdecode, built unchanged by [scripts/irmp.sh](../../scripts/irmp.sh), at its own sample rate. None of it is my code, except the loop that feeds the samples and the table of names that compares its words with mine ([listen.py](listen.py)). `samsung_rx.cham` was written from IRMP's own table, so for Samsung the document and the judge are the same.

**The chip** is the Verilator model of [test/realrate](../realrate) with five programs as they are in the repository: `nec_rx`, `rc5_rx`, `ir_rc6_rx`, `ir_sirc_rx` and `samsung_rx`. All five hear every recording. Four run together and the fifth in a second pass. To save time everything runs 50 times faster than real, by the clock dividers. In the first 10 files with a right recording, the first right one is played again at its real speed.

**The verdicts.** A message is a protocol, an address and a command. Equal messages in a row are one key held down. Repeat codes, the toggle bit, and a receiver's reports of an error are no messages. Only IRMP's NEC, RC5, RC6, RC6A, SIRCS and SAMSUNG have a receiver here. NEC42, NEC16, ONKYO, SAMSG32, SAMSG48 and all others do not.

| Verdict | IRMP reads at least one message of these six, and |
|---|---|
| right | each receiver concerned reads the same messages in the same order, and no other receiver reads any |
| ghost | each receiver concerned is right, and another one reads a message as well |
| wrong | a receiver concerned reads a message that IRMP does not read |
| silent | otherwise: a message is missing or the order differs |

If IRMP reads none of these six, the verdict is *neither* when the chip reads nothing, and *the chip alone* when it reads a message. The number to quote is the right ones out of right, ghost, wrong and silent. A recording in which IRMP is mistaken still counts as IRMP says. I may explain such cases next to the table, and the count does not change.

**What I saw before.** I built this with files that were not drawn. In 500 random recordings of these, 153 counted: 141 right, 1 ghost, 11 silent. 10 of the 11 are RC5. In the ones I looked at, IRMP reads RC5 in the signal of an air conditioner, or the remote is a Marantz, whose RC5 has a pause in the middle of the frame that my receiver refuses. The chip alone read something in 15.

**My prediction.** Between 250 and 400 recordings count. Of these 85 to 97 % are right, at most 2 % are wrong and at most 3 % ghosts. Most of the silent ones are RC5. NEC is the largest group, with more than 97 % right. The chip alone reads a message in 1 to 6 % of the others, mostly RC5. There is no SIRCS. At real speed all 10 are the same.

**One run.** `python3 test/remotes/run.py` runs once, and [README.md](README.md) gets its table from it. If the tool itself breaks, I say so there, repair it and run again, and both results are kept. No program changes because of this run.
