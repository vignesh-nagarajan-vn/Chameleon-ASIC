# Handoff

For an agent session that starts with no memory of this project. Written 2026-12-22 by the coordinator session, updated 2027-01-01. Read this page, then `CLAUDE.md`, then [PLAN.md](PLAN.md) sections 14 and 16. If this page and PLAN disagree, PLAN is right.

## Where It Stands

**The sealed list is built and scored: 37 of 37 pass** at RTL and gate level ([prereg.md](prereg.md) section 6). None failed, none is unfinished. The parallel workers have stopped.

**The public draw is built and scored too** (D-54, [draw/README.md](draw/README.md)): 17 of 19 new signal formats, one of them finished five days after the others, and 55 of 56 command sets. `scripts/draw_score.py` writes its table from CI runs of the workflow `draw`, and nobody types a result. A change to a drawn program, its test or `test/draw_bench.py` makes the protocol unfinished until the workflow has run again for it (`docs/draw/request.txt`). Never add the two groups, or the 37, into one number.

**The demos to lead with** came after this page was first written: breakpoints on live wires, in [demos/breakpoints](../demos/breakpoints/README.md), [demos/serial-break](../demos/serial-break/README.md) and [demos/usb-break](../demos/usb-break/README.md) (D-44 to D-48), and since 2026-12-25 [demos/wire-to-code](../demos/wire-to-code/README.md), from a byte on the bus to the line of C that wrote it (D-52). [demos/real-bugs](../demos/real-bugs/README.md) does it with bugs that others made and repaired (D-69). Give its strict score, 6 of 18, wherever you give the 14 of 18, and never say that it finds bugs. The README, the write-up and the form open with the 37 protocols and come to the demo second (D-76, D-79). The website and the video open with the demo (D-59). [TODO.md](TODO.md) has the open work around them.

- **Real FPGA boards since 2026-12-28** (D-77, [fpga/acorn](../fpga/acorn/README.md)). `fpga/acorn/results.py` writes the tables from what the boards said. Never call the devices there real: the chip plays them. The one exception is the flash memory of the cards, which `pi/flash.sh` reads with a second build. The learning exam also ran there, over real wires (D-78, `pi/learn.py`): 859 of 1,000, once. The host command `q` reads fast and gives a wrong word about once in a million on some boards, so read twice where one wrong word matters. Never write to it. No work on boards after 2027-01-08. The boards were given back on 2026-12-29. Check that a board is free before every run.
- **A real Ethernet part since 2026-12-30** (D-82, [fpga/arty](../fpga/arty/README.md)). Linux pings the chip over a real cable, 2,000 of 2,000, on one board. The PHY makes the signals on the cable, so never call it 10BASE-T from the chip's own pins, and never add its runs to the 12,203. `scripts/release.sh TAG VERSION` makes the files for Zenodo.
- **The debugger with JTAG ran on a board on 2026-12-31** (D-92 to D-95, [fpga/debugger](../fpga/debugger/README.md)): the thermostat and the 20 bugs of others, 30 of 30 steps, as the simulation predicts. Always say that the chip, the processor and the devices were in the same FPGA and that the devices are models. Never add it to the 12,203. `fpga/debugger/results.py page` writes its tables from the raw logs, and `check` fails if they are stale. A change to the 44 packed programs or to a judge of the demos needs the workflow `fpga debugger`.
- **Who can make it late, since 2027-01-01** (D-96, [formal/ontime](../formal/ontime/README.md)). A change to a program makes its certificate stale: the workflow `on time` then fails. Run `library.py`, `checker.py`, `predict.py`, `link.py` and `page.py` there, in this order, and measure again. If the program has another number of words or its test has another setting, run `capture.py run MODULE` and `capture.py settings MODULE` first: the settings of each program are recorded from its chip test. Lines are named in `verdicts/` and `late_host.py`, so look there too. Always say 160 of 161, that it is a check on the host, and that the chip cannot refuse a program. The predictions of 2027-01-01 are in the commit `a901b27`, which proves the order.
- **Who computed this byte, since 2027-01-01** (D-98, [demos/author](../demos/author/README.md)). `rewind` runs the program again on the host, with the recorded wire as its input, and goes back from a byte to the line that made it. Never add its exams up, and give the 24 bugs as 23 of 24 in the chain, next to 16 on the call stack. The four misses of [demos/real-bugs](../demos/real-bugs/README.md) were known before, so they are never a result. The workflow `author` compares new answers with the saved ones. `playground/who.py` makes the files of the website's page from them.
- **Three demos change a live bus, since 2027-01-01:** [live-repair](../demos/live-repair/README.md) changes a wrong byte as it passes, [live-swap](../demos/live-swap/README.md) gives the engine a new program in the middle of a talk, and [live-standin](../demos/live-standin/README.md) answers for a device that dies. Each has its rules, and a `page.py` that writes its tables. They need QEMU 9 or newer, so Linux runs on GitHub's `ubuntu-26.04` only. `programs/` did not change for any of them.
- **When an I2C block moves the bytes, since 2027-01-01** (D-106, [demos/i2c-block](../demos/i2c-block/README.md)). `kernel.py` finds the thread of Zephyr that waits for the transfer. Say 719 of 731, 11 without an answer and one wrong line, and that it knows Zephyr only, tried with 4.5.1. Without a waiting thread, as with callbacks, there is no answer.
- **Which byte is wrong, since 2027-01-01** (D-107, [demos/suspect](../demos/suspect/README.md)). Always give the false stops next to the hits, and that the good run was the repaired driver. It is no proof that Chameleon finds bugs by itself.
- **Is the tool needed, since 2027-01-01** (D-108, [demos/needed](../demos/needed/README.md)). 10 of 10 against 7 of 10, and never the first without the second. The readers are AI agents. A new reader must not have seen this repository, because the answers are in it.
- **Four strangers** (D-105, [experiments/strangers](../experiments/strangers/README.md)): their programs stay out of `programs/` and of every count. `score.py` writes the table.
- **An invented protocol to the line of C** (D-109, [demos/author/invented](../demos/author/invented/README.md)): always give both runs, 167 of 351 and 342 of 399.
- **A kit for the Pi's own I2C controller** is in [fpga/acorn/controller](../fpga/acorn/controller/RUN.md). It ran on a board on 2027-01-02: 1,000 of 1,000 lines right ([results](../fpga/acorn/controller/RESULTS.md)). No board work after 2027-01-08.
- **The website is a documentation site since 2026-12-31** (D-89, [playground/README.md](../playground/README.md)). 28 pages, 16 of them built from Markdown files of this repository. Edit the Markdown, never a copy. A new page goes into `GROUPS` in `playground/frame.py`. The debugger is called From Byte to Code (D-90), and [real-hardware.md](real-hardware.md) is the page about boards.
- **Six programs changed on 2026-12-30** (D-84, [slow-wires.md](slow-wires.md)). Their scores, attacks and proofs ran again after it. Two of them have met Linux on a board since ([results](../fpga/acorn/again/RESULTS.md)), and the 13 recordings of all six ran on a board again without a difference ([results](../fpga/debugger/again/README.md)). The older results of the boards are those of the programs before, and [fpga/acorn](../fpga/acorn/README.md#programs-that-changed-after-these-runs) lists which of them used a changed program.
- **Hardware: finished and frozen.** Tag `rtl-freeze-2` on `4f2eff7`. `git diff rtl-freeze-2 -- hw src` must stay empty. Layout, timing, precheck, gate level, equivalence and IR drop are done ([evidence.md](evidence.md)).
- **Firmware, model, proofs, demos, write-up, README, playground: done**, apart from what is listed below.
- **Deadline.** Submission-ready by Dec 31. The form is posted, and its answers are in [submission-form.md](submission-form.md). Submit by 2027-01-16. The hard deadline is 2027-01-18 AoE.

## Rules That Are Easy to Break

1. **No session changes `hw/` or `src/` now.** The list is public, so every new session can have seen it. A real hardware bug is logged as B-xx in [ai-log.md](ai-log.md) and goes to the owner.
2. **Commits** are authored as `Vignesh Nagarajan <nrvignesh08@gmail.com>` with no AI trailer (D-11), even if a tool asks for one. A fresh cloud container has another default identity, so pass `git -c user.name=... -c user.email=...` every time.
3. **Nobody types a sealed-list result.** `scripts/blind_score.py` writes prereg.md section 6 from CI runs on `main`. A change to a program, its first test, `test/test.py`, `test/tb.v`, `test/blind_bench.py` or four files in `tools/chameleon/` voids the saved result until both workflows have run again.
4. **Nothing leaves the list.** "Failed" needs a reason: a chip limit, or a decoder bug shown against the standard. Lack of time is "unfinished".
5. **`docs/evidence.md` and the tables** in `lane-matrix.md`, `rates.md` and prereg.md section 6 are written by scripts. Do not edit them by hand.
6. **Prose:** short sentences, no em dashes, no marketing words, every number with a source.
7. Do not name other competition entries in public files (rule 14 in PLAN section 13).

## Work Left, in Order

### 1. After a change to a sealed-list program: score it again

Nothing is open here: all 37 pass with every fix in (up to FV-90 in [firmware-verification.md](firmware-verification.md)). If [prereg.md](prereg.md) section 6 shows a protocol as unfinished, these are the steps.

**A change to a program folder or to its test voids that protocol's pass**, a README change included. So collect the fixes in one push, then run both levels again and score:

```bash
gh api -X POST repos/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/blind.yaml/dispatches -f ref=main -f 'inputs[modules]=test_tdm_audio_chip,test_t55xx_chip,test_wiegand_chip,test_dmx512_chip,test_tlc5620_chip,test_lin_chip,test_modbus_chip,test_em4305_chip'
```

```bash
python3 scripts/blind_score.py --fetch
```

To test before the push to `main`, push to another branch, start both workflows there, and add `--branch NAME`. The saved result stays valid after that branch is gone.

The RTL level needs nothing: `test.yaml` runs on every push to `main`. The example names the eight modules of this change; list every one you changed. A gate-level job takes 5 to 20 minutes. Before the push, run `python3 scripts/blind_score.py` and `python3 scripts/evidence.py`: they mark the changed protocols unfinished until the new runs are in. Without that the `check` workflow is red, because the pages are stale. Run `scripts/check.sh` before the push.

### 2. More second tests

All 37 sealed programs have a second test. So have the three breakpoint programs. `programs/usb_ls` and `demos/usb/firmware` are tested with lines that change up to 205 ns apart, as `usb_break` is (FV-41, FV-43 to FV-45). The brief is [cross-test-brief.md](prereg/cross-test-brief.md). The session that tests a program must not have opened its `.cham` file or its first test. Use more than one `BLIND_SEED`.

One sealed program was never compared with a document: `caliper`. No maker's document is known ([standards.md](standards.md)).

### 3. After program changes

The breakpoint demo with the USB keyboard (`demos/usb-break`) can fail on a busy machine, because the simulation falls behind Linux. Run it alone.

- Update the counts in `README.md`, `docs/writeup.md` and `docs/writeup-full.md` (summary, section on the sealed list, protocol table, section on limits), `CLAUDE.md` and `AGENTS.md` (the two mirror each other), `demos/video/SCRIPT.md` (marked **(n)**) and PLAN section 16.
- A changed program of the sealed list: `PYTHONPATH=tools python3 playground/record.py ID`. The website replays that recording and is not built with an old one.
- A changed receiver: `python3 test/recordings/run.py PROGRAM` plays the recordings of real devices again ([recordings.md](recordings.md)). If a count changed for a good reason, `--save` and then `python3 test/recordings/page.py`. Five programs also have a recording on the website: `PYTHONPATH=tools python3 playground/devices.py`.
- `python3 scripts/evidence.py --fetch`, then `--check`.
- `python3 scripts/figures/history.py` for the timeline and the picture of the sealed list. Run it after `blind_score.py`.
- The write-up that is judged is `docs/writeup.md`, at the submitted commit. `docs/writeup-full.md` is the longer version behind it (D-75): a number that changes in one has to change in the other. The post on the owner's site is only a copy. Rebuild it after a change. It is made from `docs/writeup.md` by `scripts/build_blog.py` in the owner's site repository, which has its own rules.

### 4. The owner's part

- Read the write-up.
- Record the voice for the video, `1.wav` to `8.wav` ([SCRIPT.md](../demos/video/SCRIPT.md)). The pictures follow the voice, so any pace works. The numbers to check are marked **(n)**.
- Submit through the form, from [submission-form.md](submission-form.md).

### 5. Before submitting

Work through PLAN section 17. On the final commit: `test`, `check` and the `gds` workflow green, and the precheck passed. The `gds` workflow runs on manual dispatch and takes about 4 hours: 2 for the layout, then the gate-level tests of the frozen commit one after another. GitHub stops a job after 6 hours, so that list in `test/Makefile` stays as it is. Newer chip tests run on the netlist in the `gate level` workflow, which has one job per test. Check the Tiny Tapeout action tag again, because the shuttle can move it.

### 6. Nice to have

- FV-03 and FV-11 in [firmware-verification.md](firmware-verification.md) are known limits, not work items.

## Branches

| Branch | State |
|---|---|
| `main` | Everything |
| `proof-engine`, `judge-first`, `speed-first`, `second-number` | Keep them, and push nothing to them. Their dates show what was written before the results were seen |
| `fresh-check`, `fresh-demos`, `gdb-user` | Reports of 2026-12-24 by sessions that saw the project for the first time. Their findings were worked into the pages and the GDB server then, and `tools/fuzz_gdb.py` is on `main` in a newer form. Nothing left to merge |
| `live-die-data`, `slow-wires-data` | Raw data. `scripts/livedie/make.sh` and `test/slow/page.py --fetch` read them, so keep them. The results are on `main` |
| `live-die-shots`, `fetched-scores` | Pictures of a website test, and scores that are the same on `main`. Nothing to merge |

The finished branches were deleted on 2026-12-25. The commits of `claude/h1-usb-bridge` are still in [pull request 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/pull/1).

## Practical Notes

- A full `scripts/check.sh` took over 23 minutes on 4 cores before the 28 cross-test modules were added. Expect longer now. Run one at a time on a machine. `scripts/check_jobs.py --only REGEX` runs a part.
- The `test` workflow uses four runners at once. `blind.yaml` uses one per protocol. About 20 jobs run at the same time.
- In a cloud container, `gh` works only as `gh api` (REST).
- Session history and who did what: [ai-log.md](ai-log.md).
