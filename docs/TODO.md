# Final To-Do

Written 2026-12-22. Goal: submission-ready by **Dec 31**, submit by 2027-01-16 (hard deadline 2027-01-18 AoE). Details of the firmware work are in [HANDOFF.md](HANDOFF.md). If this page and [PLAN.md](PLAN.md) disagree, PLAN is right.

Fixed limits: `hw/` and `src/` stay at `rtl-freeze-2`. There is no physical hardware, so every result is simulation and is called simulation.

## 1. The One Memorable Idea: Breakpoints for Wires

**Status: works in simulation since 2026-12-22 (D-44), and on a serial line and in a USB cable since 2026-12-23 (D-45 and D-47).** [I2C demo](../demos/breakpoints/README.md), [serial demo](../demos/serial-break/README.md), [USB demo](../demos/usb-break/README.md), [explainer](explainers/18-breakpoints-for-wires.md).

Put Chameleon in the middle of a live bus between two devices. Set a breakpoint on a bus address or value. When the traffic hits it, the chip freezes the bus, the user inspects and edits the transfer, and then lets it continue. Neither device knows. The interface is plain, unmodified GDB: device registers appear as memory, and a watchpoint means "stop when the wire touches this register".

The freeze is legal, because some buses have their own way to say "wait": I2C has clock stretching, SWD has WAIT, USB has NAK. Chameleon uses the protocol's own pause.

**The headline since 2026-12-25 (D-55)** is flexibility: the chip was frozen, then it learned 37 protocols and how to set a breakpoint. **The opening (D-53)** is the thermostat with the wrong limit (`demos/wire-to-code`). **The first proof after it (D-51):** Linux asks QEMU's monitor for its name, GDB changes it on the wire to `GDB was here`, and neither end of the bus is a model of ours.

**The first demo:** Linux reads a temperature sensor through the chip. GDB stops the read on the wire, changes 21 to 91, and continues. Linux reports 91. This is the `temp=21` to `temp=91` demo of `test/test_sniff_chip.py`, made much stronger.

Why this one:

- It fits the brief. The competition post says a protocol emulator is useful for hardware debugging and reverse engineering.
- It keeps the thesis (judged by software it did not write) and gives it a purpose.
- It needs firmware and host software only.

Known so far:

- [x] `i2c_target` already holds SCL low until the host acts, and `i2c_transfer` already honors a stretched clock. Together they are 113 of 1,024 words.
- [x] A text search of 270 public entry READMEs found no bus breakpoint and no GDB view of a bus. It did find breakpoints for a chip's own firmware, and byte replacement in flight. So rewriting a byte is **not** unique by itself; stopping the wire is the new part.

Still to check:

- [x] **Spike, passed on the RTL on 2026-12-22.** An I2C proxy on the RTL: upstream target, downstream controller, any address. The present target answers one fixed address and sends its ACK by itself; the proxy must hold SCL until the real device has answered. Pass: a write, a read and a repeated START go through unchanged, and one read is frozen, edited and continued.
- [x] Search the source code of other entries, not only READMEs. On 2026-12-23 a code search over 286 public entries found breakpoints on a chip's own program counter in about ten of them, and GDB over JTAG in one. None stops a bus. The search covers default branches of public repositories only. On 2026-12-24 one entry did stop an I2C sensor read from GDB, with its chip as an end of the bus.
- [x] Repeated on 2026-12-25 in the READMEs of 384 public entries. One stops its own I2C read from GDB, and several change bytes in flight. None shows the line of code behind a byte on a wire, which is why `demos/wire-to-code` exists (D-52).
- [x] The same demo on a driver we did not write (Zephyr) and on 100 random C programs: 3,358 of 3,364 bytes led to the right line (2026-12-26).
- [ ] Repeat the search just before submission.
- [x] The limit is written down: SMBus allows a timeout after 25 ms, and some I2C controllers do not support stretching. Measured on Linux's bit-banging driver, which waits one second (`SCENE=patience`). Not measured on real controllers.

Then build:

- [x] Breakpoints on device, register, byte and direction in firmware; continue, step one byte, edit. A value condition runs in GDB, not on the chip.
- [x] A GDB remote stub on the host side.
- [x] Chip tests with sigrok on both sides of the chip, and a control run that must fail.
- [x] A gate-level run: 4 of 4 tests pass on the routed netlist ([run 51270137110](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51270137110)), and 6 of 6 for the serial program ([run 51321712639](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51321712639)).
- [x] Random tests with a predictor for both programs, by the session that wrote `uart_break`. They pass on the netlist too ([run 51390096244](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51390096244)).
- [x] Tests by a second session that has not opened the program: 30 tests of the I2C and serial programs with five faults (FV-32 to FV-36), and 19 of the USB program with six (FV-37 to FV-42), all fixed (2026-12-23).
- [x] CI job, README, explainer, decision log entry.
- [x] A row in `docs/evidence.md` from the CI run.
- [x] A recording for the video (`scripts/video/split.py`).
- [x] A second bus: a serial line between two Linux machines, where GDB turns `rm -rf /data` into `ls -rl /data` ([demos/serial-break](../demos/serial-break/README.md)).
- [x] A third bus: the cable of a USB keyboard, where GDB turns Enter into Ctrl+C ([demos/usb-break](../demos/usb-break/README.md)). Its six chip tests pass on the netlist too ([run 51449450682](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51449450682)).

**Fallback if the spike fails:** lead with sniff and rewrite in transit, extended to a bus with a checksum that the chip repairs on the fly.

## 2. Simulated Hardware: a Digital Bench

One script that connects the chip's RTL to parts and software we did not write. It replaces the FPGA bench as far as a simulation can.

- [x] One command, `scripts/bench.py`, with the wiring as a table in it: which part sits on which pin, and who wrote it.
- [x] Real software at both ends: two Linux guests on the serial line. At one end of I2C, the Linux drivers (`demos/breakpoints/vhost_i2c.py`). Not tried yet: compiled AVR firmware in simavr. Hazard3 from `demos/jtag-gdb` is already here.
- [x] A device at the other end that is not our own model: the monitor of QEMU's graphics card (`SCENE=monitor`). Linux's own bit-banging driver makes the edges there.
- [x] Wires that behave badly, for the breakpoint demo: slow open-drain edges, noise and spikes ([bad wires](bad-wires.md)).
- [x] A separate clock with its own error for each UART of the serial demo (1 % fast, 1 % slow). An I2C device has no clock of its own.
- [x] A log per run (`.bench/`), and a page that says what a bench in simulation does not prove ([bench](bench.md)).
- [x] First use: the breakpoint demo of section 1, with Linux in QEMU on a virtio I2C adapter. Its sensor and EEPROM are still our own models.

## 2a. Protocols That Nobody Chose

- [x] 1,000 random protocols from a public number, compiled and run on the RTL: 927 pass, 0 fail, 73 refused as too fast ([random-protocols/README.md](random-protocols/README.md), D-56, 2026-12-26).
- [x] Ten of them on the routed netlist.
- [x] **Invent a protocol** on the website.
- [x] A translator between two protocols, on the chip and on the website: 471 of 500 random pairs, 0 fail ([translator/README.md](translator/README.md), D-57, 2026-12-26).
- [ ] Not planned: a second wire, or answers inside a frame.

## 3. Fix the Ten Open Faults

- [x] FV-12 to FV-21 ([findings](firmware-verification.md)): all ten fixed.
- [x] Collect the fixes in one push. Each changed program loses its pass until it is scored again.
- [x] Rerun RTL and gate level for the changed protocols, then `scripts/blind_score.py` and `scripts/evidence.py`: 37 of 37 (2026-12-23).
- [x] Second tests for the nine sealed programs without one (2026-12-23). They found five more faults, FV-22 to FV-26, all fixed.
- [x] A second test of the USB keyboard firmware (2026-12-23). Five faults, FV-27 to FV-31, all fixed.
- [x] Compare `cec`, `onewire_link`, `tdm_audio`, `sdcard_sd` and `dsi` with a document (2026-12-24). One fault, FV-51, fixed.
- [x] Second judges for eight sealed protocols, eleven slow ones at their real rate, new seeds and mutation testing of the firmware (2026-12-24). Three faults, FV-52 to FV-54, fixed.
- [x] The serial and USB breakpoints on bad wires, and spikes on the host's link (2026-12-24). Three faults of `usb_break` without any noise, FV-55 to FV-57, fixed.

## 4. Write-Up: Shorter, Stories First

Done in a first version on Dec 22: about 3,500 words (was 6,800), 6 figures (was 14) and 2 interactives (was 4). It opens with the breakpoint demo. The detail moved to [protocols.md](protocols.md), [verification.md](verification.md) and [limitations.md](limitations.md). The errors listed here before are corrected.

- [ ] Owner: read it, and change what does not sound like you.
- [x] When the ten faults are fixed: update sections 2 and 9 there, and the same line in `README.md` and `limitations.md`.
- [x] Shorten `README.md` the same way (1,800 to 960 words, opens with the recorded breakpoint).

## 5. Website

Covers the playground, the figures page and the blog post. The playground was rebuilt on Dec 22 and 23: it opens with a recorded breakpoint run, drawn from the chip's pins, and has one plain theme. The blog post is not touched yet.

- [ ] One theme for all pages (done for the playground and the figures page): an instrument for looking at wires. Waveforms are the main visual element.
- [x] Hero: an animated bus that runs, hits a breakpoint, freezes, changes a value and continues. Use recorded chip data, not a drawing.
- [x] Let the visitor stop the bus and edit the byte, on the Hardcaml chip in the browser (**Stop it yourself**). The page was too slow for it, so the chip now comes from a small Hardcaml backend that prints JavaScript ([playground](../playground/README.md)).
- [x] Let the visitor step the bus one byte further, as `stepi` does.
- [x] Let the visitor type a command on a serial line, stop it and change it.
- [x] Remove the generic look: fewer cards, badges and gradients; careful type, one accent color, real data.
- [x] Animation only where it explains something. Respect reduced-motion settings.
- [ ] Clean and precise, for hardware engineers. Do not copy Jane Street's logo or branding.
- [x] Check phone layout, keyboard use, contrast and load time (Dec 23: 101 KB for the first page).
- [ ] Rebuild the post from the final `docs/writeup.md` (`scripts/build_blog.py` in the site repository). Update its title and date.

## 6. Video

- [x] [SCRIPT.md](../demos/video/SCRIPT.md) opens with the thermostat (`demos/wire-to-code`) since 2026-12-25.
- [x] A figure of the edited read on both sides of the chip (`docs/images/breakpoint.svg`).
- [x] The opening: Linux next to GDB in real time (`h5.webm`), and the same read on both sides of the chip, animated (`wire.webm`).
- [x] The video has the opening of the other pages (D-53, D-55): the thermostat first, then the 37 protocols. Seven sections, 3:17 (2026-12-25).
- [x] Replace the cut of slides and terminal clips with one animated film, drawn from recorded data (2026-12-26). Eight sections, 4:30 with a stand-in voice.
- [ ] Owner: record the voice. Eight files, one per section. Then `python scripts/video/assemble.py`.
- [ ] Cut to the owner's voice, check the captions, and upload.
- [ ] Owner: watch it and approve. Then publish and link it.

## 7. Owner

- [x] Say yes or no to the idea in section 1. Yes, with D-44 on 2026-12-24.
- [x] Rule on the provisional decisions: D-27, D-37, D-38, D-40 to D-49. All accepted on 2026-12-24.
- [ ] Read the final write-up.
- [x] Delete the finished branches, `claude/h1-usb-bridge` included. Done on 2026-12-25; what is left is in [HANDOFF.md](HANDOFF.md).
- [x] Watch for the submission form. It is posted; the answers are in [submission-form.md](submission-form.md).
- [ ] Fill in the owner's fields there, submit, and save the confirmation.

## 8. Before Submitting

- [ ] Freeze the text and refresh every count from CI.
- [ ] On the final commit: `test`, `check`, `gds` and precheck green. `gds` takes about 4 hours. `gate level` runs the newer chip tests on the netlist. Check the Tiny Tapeout action tag again: it moved from LibreLane 3.1.0rc1 to 3.1.0 on Dec 22 or 23. The write-up describes a 3.1.0 layout since Dec 24 (D-49). If the tag moved again, take the numbers in section 6 from the final run.
- [ ] `git diff rtl-freeze-2 -- hw src` is empty.
- [ ] Follow every link in the README, write-up, site and video description from a clean browser. (Dec 23: all links in the repository's pages work.)
- [ ] Work through PLAN section 17.

## Order

| Days | Work |
|---|---|
| Dec 23 | Spike of section 1. The ten faults in a parallel session. Video script |
| Dec 24 to 26 | Breakpoint demo and digital bench. Second tests. Voice recording |
| Dec 26 to 28 | Write-up and website |
| Dec 28 to 30 | Video, final checks, owner review |
| Dec 31 | Submission-ready |
