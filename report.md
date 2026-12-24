# Fresh Check of README.md

Followed and read on 2026-12-24 by an agent that had not seen the project before. Commit `2d6cf98` (`main` at 06:28 UTC).

## Summary

1. The quickstart and the whole first "Run It" block work as printed, on Ubuntu 24.04 and on a clean Ubuntu 26.04 root.
2. The second apt line works as one line on 24.04. All its names exist on 26.04 (simulated install).
3. `SCENE=sensor` fails on 24.04 after 8 s, before QEMU starts. This is not the known hang. A kernel module is missing.
4. The Linux demos were therefore not seen to pass. The serial demo was not tried.
5. Reading: 11 points. The first three matter most: a wrong claim about the pins, hardware that changed after the list was sealed, and a reason for the 93 exclusions that fits only 10 of them.

## Job 1: Following the Page

Machine: Ubuntu 24.04.5, 4 cores, 15 GB, no `/dev/kvm`, root, HTTPS through a proxy. `python3` is 3.13. git, make, g++, iverilog, verilator, gdb, bc, QEMU, busybox, zstd and cpio were already installed, so the apt times are not a stranger's.
Because the README asks for 26.04, I also made a clean 26.04 root (debootstrap and chroot) and ran the quickstart and the first block there. It has Python 3.14, Verilator 5.032 and GDB 17.1.

| # | Command | Result | Seconds | Notes |
|---|---|---|---|---|
| 1a | `git clone ...` | worked | 1 | |
| 1b | `python3 scripts/quickstart.py` | worked | 0.3; under 1 on 26.04 | UART and Ethernet, "All checks passed" |
| 2a | `sudo apt install git make g++ ...` | worked | 3; 38 on 26.04 (144 packages) | Run with `-y` |
| 2b | `python3 -m venv` and `activate` | worked | 3; 3 | |
| 2c | `pip install -r test/requirements.txt hypothesis` | worked | 3; 8 | Also with Python 3.14 |
| 2d | `python3 scripts/check_jobs.py --no-ocaml --only ps2` | worked | 156; 126 | 4 of 4 chip tests. Nothing is printed for the first 40 to 60 s, and the README gives no time |
| 2e | `timeout 180 bash demos/breakpoints/play.sh < /dev/null` | worked | 11, build included | Prints a recipe and reaches `(gdb)`. The empty input then ends GDB, exit code 0 |
| 2f | `play.sh -batch -x FILE` with your five commands | worked | 1; 10 with the build on 26.04 | Stops with `Value = 21`, takes 91, `stepi` goes to `0x00480001`, detaches |
| 2g | `play.sh` with the recipe that it prints (`0x500020`) | worked | 2 | `reverse-continue` finds the bad write, as printed |
| 3 | `sudo apt install bc qemu-system-x86 ...` | worked | 9 | On 26.04 only `apt-get -s`: no error, 350 packages with their dependencies |
| 4 | `python3 scripts/bench.py` | worked | 0.1 | Lists 10 setups |
| 5a | `SCENE=sensor bash demos/breakpoints/run.sh` | **failed** on 24.04 | 8 | Error below |
| 5b | `bash demos/serial-break/run.sh` | not run | | Skipped after one try of 5a, as the task says for 24.04 |

Error text of 5a, its last line:

```text
cp: cannot stat '/root/.cache/chameleon/h1/kernel/lib/modules/6.8.0-163-generic/kernel/drivers/i2c/busses/i2c-virtio.ko': No such file or directory
```

What a stranger would have needed:

- **5a:** a check at the start that says "this needs Ubuntu 26.04". `setup.sh` downloads `linux-image` and `linux-modules` (54 MB here, not 190). `i2c-virtio` is not in them on 24.04. It is in `linux-modules-extra-6.8.0-163-generic` (114 MB, looked inside), with `lm75` and `i3c`. The script ends without a `run.sh: FAIL` line. As root there is also a harmless `W: Download is performed unsandboxed` just before the error, which looks like the cause.
- **2d:** the words "about 3 minutes".
- **2e:** nothing. The recipe on the screen is enough. But it is the EEPROM story at `0x500020`, not the 21 to 91 of the README. `0x480000` works too. A newcomer sees only "device 0x48" and would find that address in `docs/writeup.md` or `demos/breakpoints/README.md`, not in the README and not on the screen.
- **Run It:** "On Ubuntu 26.04" is stricter than needed for the first block. It also works on 24.04. Only the Linux demos need 26.04.

## Job 2: Reading as a Skeptical Engineer

Most important first. Numbers that I could recompute were right: 4,009 words, 313 at most, 37 at least, 35 of 37 without a lane, 53 rulings, 63.4 MHz from the slack.

**1. Five of the 19 pins cannot be driven.** `README.md:72`, also `docs/writeup.md:124`.
- Says: "A crossbar puts any engine pin or lane line on any of the 19 protocol pins."
- Evidence: `docs/architecture.md:287`: 5 inputs, 6 outputs, 8 bidirectional. The README sentence is wrong for the 5 inputs.
- Replace: "A crossbar connects any engine pin or lane line to the 19 protocol pins: 5 inputs, 6 outputs and 8 that do both."

**2. The hardware changed after the list was sealed, and 19 of the 37 programs use the change.** `README.md:43`, `docs/writeup.md:134`, `docs/evidence.md:12`.
- Says: "I committed to the list by its hash, froze the hardware, then opened it."
- Evidence: true, but git shows the seal (`d234a18`, Dec 21 02:44:16) and then `LD` and `ST` in the RTL (`d921a96`, 02:45:04). 19 of the 37 programs use `ld` or `st` (counted in the sources). `evidence.md:12` names only `10base_t`, `capture_replay` and `ws2812` as users of v1.4. That text is in `scripts/evidence.py:271`. A judge with `git log` finds this in minutes.
- In your favor: the specification of `LD` and `ST` was committed four hours before the seal (`013606a`, Dec 20 22:26), and `docs/prereg.md` announces the hardware window. Say it first.
- Add: "Loads and stores were specified before the seal and committed to the RTL after it. 19 of the 37 programs use them. The sessions that built them did not have the list."
- I took the last sentence from `docs/prereg.md`. I cannot check it.

**3. The reason for the exclusions fits 10 of 93.** `README.md:43`.
- Says: "The rules leave out what is too fast or too wide for the chip, so this tests variety, not speed."
- Evidence: `docs/prereg/list.txt`: 7 are too fast and 3 too wide. 59 only add messages on top of another decoder, 13 are not protocols, 9 were already built, 2 are other cases. The README hides the good reason and shows the weak one.
- Replace: "Of the 93 left out, 59 only add messages on top of another protocol, 13 are not protocols, 9 were already built, and 10 are too fast or too wide for the chip. 2 are other cases."

**4. The README does not say that most of the 37 were written without the standard.** `README.md:43`.
- Says: "All 37 pass, from infrared remotes to HDMI-CEC and USB Power Delivery"
- Evidence: `docs/standards.md`: 6 of 37 were written with the document open, 6 were never compared. HDMI-CEC, the example in the sentence, is one of those 6. It was written from an encyclopedia article. The write-up says 6 of 37, the README does not.
- Replace the example with LIN or DALI, and add: "Passing means that a sigrok decoder and our tests accept the pins. Only 6 of the 37 were written with the standard open ([standards](docs/standards.md))."

**5. In the lead demo, both ends of the bus are models of this project.** `README.md:16` and `README.md:45`.
- Says: "GDB and the Linux driver are standard copies. Between them sits Chameleon"
- Evidence: `docs/bench.md`: the I2C controller and the LM75 are "ours". `docs/writeup.md:55` says so. In the README it can only be guessed from line 53. The bridges and the GDB server are also the project's own (`docs/writeup.md:196`).
- Add after "standard copies": "The sensor and the circuit that drives the bus for Linux are my simulation models. A second run has neither."

**6. "Compared with a document" was mostly a README, not a program.** `docs/writeup.md:142`.
- Says: "25 were compared with a document afterwards, 10 of them only with another document that describes the protocol, and 6 never"
- Evidence: `docs/standards.md:12`: one reader "compared the READMEs of 19 programs, not the programs". `docs/limitations.md:7` has "mostly README against document". The write-up drops it.
- Replace: "For 25 a document was opened afterwards, and for most of these only the README was compared with it. For 10 of the 25 it was not the standard or the maker's own document. 6 were never compared."

**7. The size of the USB keyboard is old.** `docs/writeup.md:155`.
- Says: 389 words.
- Evidence: the assembler gives 381 + 16 = 397. `docs/protocols.md:15` and `docs/images/programs.svg` also say 397.
- Replace: 397.

**8. The write-up claims more for the shell proof than the README does.** `docs/writeup.md:208`, and the proof in the table at line 217.
- Says: "So everything outside the engine core was compared with the specification by proof"
- Evidence: the reference reuses the chip's own SPI and crossbar modules, which have their own proofs (`formal/shell/shell_props.sv`, header). Its author had read the RTL (`docs/evidence.md`, that row). `README.md:96` has the first point, the write-up neither.
- Add: "The reference reuses the chip's SPI and crossbar blocks, each proved on its own, and its author had read the RTL."

**9. "There is no arithmetic" is too strong for the PIO.** `docs/writeup.md:110`.
- From general knowledge, not checked against the RP2040 datasheet: `JMP X--` counts down, and `MOV` can invert or reverse bits. The RP2040's DMA can also compute CRCs, so "goes back to the CPU" may get an objection too.
- Replace: "Its only arithmetic is counting down."

**10. A newcomer cannot read this box.** `README.md:24`.
- Says: "operator changes outside the engine core are caught by the chip tests"
- "Operator change" and "engine core" are explained nowhere before it, and mutation testing is named only at line 96.
- Replace: "faults planted in the RTL around the engines are caught by the chip tests"

**11. The write-up counts fewer runs than the page shows.** `docs/writeup.md:171`. Minor.
- Says: "Section 1 has three such tests. There are three more, and all six run on GitHub"
- Evidence: section 1 shows five runs: sensor, monitor, reverse, serial and USB. `demos.yaml` runs all of them and `patience`. The README counts seven demos with Linux or GDB.
- Replace: "Section 1 has five such runs. There are three more, and all of them run on GitHub"

**Links.** All 37 relative links of the README exist, anchors included, and so do the 38 of the write-up. The blog, the playground and the license badge answer 200. GitHub pages answer 403 to scripts from here. Through the GitHub API the repository is public, the four workflows are active, and run 50992173614 is a success on `rtl-freeze-2`. Not checked: the owner's profile link and the three badge images.

**What will a judge remember after five minutes?**
A stock GDB stopped a live I2C bus, changed 21 to 91, and Linux believed it.
And a sealed list of 37 protocols that all pass in firmware, on a page that says plainly that nothing is fabricated.

**What is the strongest doubt that is left?**
Everything is a simulation, and the project wrote the chip, most of the bus models and the bridges, so "Linux accepts it" says little about real wires.
Next to it: "sealed" rests on trust, because the plaintext was on the owner's machine while the last hardware feature went in.

## What I Did Not Check

- The Linux demos beyond one failed try of `SCENE=sensor`: serial, USB, ping, JTAG, monitor and reverse. I did not run them in the 26.04 root either, because the task said to skip them on 24.04.
- The `(gdb)` prompt by hand. It got an empty input and files with commands, never a person.
- A real 26.04 install or WSL. The 26.04 root ran as root on this machine's kernel, and the second apt line was only simulated there.
- `check.sh`, `setup_wsl.sh`, `harden.sh`, as told. Test counts, "about 530" and CI results, as told.
- The formal, timing, layout and gate-level numbers themselves. I compared them with the evidence page only.
- The playground beyond "the page loads and has the button Stop it yourself".
- Timings are single runs. Some light work ran beside them, but no other demo or test ran beside 5a.

FINISHED 2026-12-24 06:39 UTC
