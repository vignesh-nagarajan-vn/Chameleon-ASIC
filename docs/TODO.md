# Final To-Do

Written 2026-12-22. Goal: submission-ready by **Dec 31**, submit by 2027-01-16 (hard deadline 2027-01-18 AoE). Details of the firmware work are in [HANDOFF.md](HANDOFF.md). If this page and [PLAN.md](PLAN.md) disagree, PLAN is right.

Fixed limits: `hw/` and `src/` stay at `rtl-freeze-2`. There is no physical hardware, so every result is simulation and is called simulation.

## 1. The One Memorable Idea: Breakpoints for Wires

**Status: works in simulation since 2026-12-22 (D-44, provisional).** [Demo](../demos/breakpoints/README.md), [program](../programs/i2c_break/README.md), [explainer](explainers/18-breakpoints-for-wires.md).

Put Chameleon in the middle of a live bus between two devices. Set a breakpoint on a bus address or value. When the traffic hits it, the chip freezes the bus, the user inspects and edits the transfer, and then lets it continue. Neither device knows. The interface is plain, unmodified GDB: device registers appear as memory, and a watchpoint means "stop when the wire touches this register".

The freeze is legal, because some buses have their own way to say "wait": I2C has clock stretching, SWD has WAIT, USB has NAK. Chameleon uses the protocol's own pause.

**Headline demo:** Linux reads a temperature sensor through the chip. GDB stops the read on the wire, changes 21 to 91, and continues. Linux reports 91. This is the `temp=21` to `temp=91` demo of `test/test_sniff_chip.py`, made much stronger.

Why this one:

- It fits the brief. The competition post says a protocol emulator is useful for hardware debugging and reverse engineering.
- It keeps the thesis (judged by software it did not write) and gives it a purpose.
- It needs firmware and host software only.

Known so far:

- [x] `i2c_target` already holds SCL low until the host acts, and `i2c_transfer` already honors a stretched clock. Together they are 113 of 1,024 words.
- [x] A text search of 270 public entry READMEs found no bus breakpoint and no GDB view of a bus. It did find breakpoints for a chip's own firmware, and byte replacement in flight. So rewriting a byte is **not** unique by itself; stopping the wire is the new part.

Still to check:

- [x] **Spike, passed on the RTL on 2026-12-22.** An I2C proxy on the RTL: upstream target, downstream controller, any address. The present target answers one fixed address and sends its ACK by itself; the proxy must hold SCL until the real device has answered. Pass: a write, a read and a repeated START go through unchanged, and one read is frozen, edited and continued.
- [ ] Search the source code of other entries, not only READMEs, before calling it unique in public. Repeat it just before submission.
- [x] The limit is written down: SMBus allows a timeout after 25 ms, and some I2C controllers do not support stretching. Not measured on real controllers.

Then build:

- [x] Breakpoints on device, register, byte and direction in firmware; continue, step one byte, edit. A value condition runs in GDB, not on the chip.
- [x] A GDB remote stub on the host side.
- [x] Chip tests with sigrok on both sides of the chip, and a control run that must fail.
- [ ] A gate-level run (`gates.yaml`).
- [ ] Tests by a second session that has not opened the program.
- [x] CI job, README, explainer, decision log entry.
- [ ] A row in `docs/evidence.md` from the CI run (`scripts/evidence.py`), and a recording for the video.
- [ ] Stretch goal: the same on SWD (WAIT) or USB (NAK).

**Fallback if the spike fails:** lead with sniff and rewrite in transit, extended to a bus with a checksum that the chip repairs on the fly.

## 2. Simulated Hardware: a Digital Bench

One script that connects the chip's RTL to parts and software we did not write. It replaces the FPGA bench as far as a simulation can.

- [ ] One command, `scripts/bench.py` (name open), with a wiring file: which part sits on which pin.
- [ ] Real software at one end. The Linux I2C drivers in QEMU work (`demos/breakpoints/vhost_i2c.py`). Not tried yet: compiled AVR firmware in simavr. Hazard3 from `demos/jtag-gdb` is already here.
- [ ] Device models at the other end from vendors or open-source projects, if their licenses allow it. Not our own models.
- [ ] Wires that behave badly: separate clocks per device, clock error, edge jitter, slow open-drain edges, glitches.
- [ ] A log per run, and a page that says what a bench in simulation does not prove.
- [x] First use: the breakpoint demo of section 1, with Linux in QEMU on a virtio I2C adapter. Its sensor and EEPROM are still our own models.

## 3. Fix the Ten Open Faults

- [ ] FV-19, FV-12, FV-13, FV-20, FV-14, then FV-15, FV-16, FV-17, FV-18 and FV-21 ([findings](firmware-verification.md)). Fix each, or document it as a limit with the reason.
- [ ] Collect the fixes in one push. Each changed program loses its pass until it is scored again.
- [ ] Rerun RTL and gate level for the changed protocols, then `scripts/blind_score.py` and `scripts/evidence.py`.
- [ ] Second tests for the nine sealed programs without one: `sda2506`, `qi`, `mdio`, `sdq`, `swim`, `pjdl`, `dali`, `usb_power_delivery`, `aud`.

## 4. Write-Up: Shorter, Stories First

Now about 6,800 words, 14 figures and 4 interactives. Target: about 4,500 words, 7 or 8 figures, 1 or 2 interactives.

- [ ] Open with the breakpoint demo, if the spike passes.
- [ ] Tell the best stories early:
  - the ARP bug that a real Linux kernel did not notice, and a second reader did (FV-05);
  - the proof that found B-03 after all tests had passed;
  - the layout that went from 13,764 overflows to routed;
  - 10BASE-T receive, which an earlier page here called impossible.
- [ ] Move detail out and link to it: the full protocol table, the mutation and coverage numbers, the verification table, most of the limits table. Each claim keeps one link to its evidence.
- [ ] Figures to keep: block diagram, breakpoint demo, sealed list, outside judges, lane, layout, one trace. Move to linked pages: program sizes, timeline, the other traces, engine pipeline.
- [ ] Interactives: keep the lane explorer, and at most one more.
- [ ] Correct:
  - "the model and the proofs" in the introduction: a session that had read the RTL wrote the proof of the chip outside the core. Same line in `README.md`.
  - "The layout is clean": name the 32 slew, 7 capacitance and 5 fanout warnings there.
  - Put the open faults next to "37 of 37", if any are left.
  - 27 against 28 programs, and neither count includes the sealed ones.
  - 165 words is not the largest program: USB Power Delivery has 307.
  - JTAG clocks: 578,368 here, 577,088 on the evidence page.
- [ ] Bring `README.md` in line with the new lead.

## 5. Website

Covers the playground, the figures page and the blog post. The visual review was not finished, so start with screenshots of all three on desktop and phone.

- [ ] One theme for all pages: an instrument for looking at wires. Waveforms are the main visual element.
- [ ] Hero: an animated bus that runs, hits a breakpoint, freezes, changes a value and continues. Use recorded chip data, not a drawing.
- [ ] Let the visitor set the breakpoint and edit the byte, on the Hardcaml chip in the browser. Runs take seconds today, so check the speed first.
- [ ] Remove the generic look: fewer cards, badges and gradients; careful type, one accent color, real data.
- [ ] Animation only where it explains something. Respect reduced-motion settings.
- [ ] Clean and precise, for hardware engineers. Do not copy Jane Street's logo or branding.
- [ ] Check phone layout, keyboard use, contrast and load time.
- [ ] Rebuild the post from the final `docs/writeup.md` (`scripts/build_blog.py` in the site repository). Update its title and date.

## 6. Video

- [x] [SCRIPT.md](../demos/video/SCRIPT.md) opens with the breakpoint demo.
- [x] A figure of the edited read on both sides of the chip (`docs/images/breakpoint.svg`).
- [ ] A live split screen for the opening, Linux next to GDB.
- [ ] Owner: record the voice, planned for Dec 23 or 24, and hand over the files. One file per section.
- [ ] Render the pictures, cut to the voice, add captions, and put the whole video together.
- [ ] Owner: watch it and approve. Then publish and link it.

## 7. Owner

- [ ] Say yes or no to the idea in section 1.
- [ ] Rule on the provisional decisions: D-27, D-37, D-38, D-40, D-41, D-42, D-43.
- [ ] Read the final write-up.
- [ ] Decide on the branch `claude/h1-usb-bridge` (recommendation: delete), and delete the merged branches listed in [HANDOFF.md](HANDOFF.md).
- [ ] Watch for the submission form, submit, and save the confirmation.

## 8. Before Submitting

- [ ] Freeze the text and refresh every count from CI.
- [ ] On the final commit: `test`, `check`, `gds` and precheck green. `gds` takes about 4 hours. Check the Tiny Tapeout action tag again.
- [ ] `git diff rtl-freeze-2 -- hw src` is empty.
- [ ] Follow every link in the README, write-up, site and video description from a clean browser.
- [ ] Work through PLAN section 17.

## Order

| Days | Work |
|---|---|
| Dec 23 | Spike of section 1. The ten faults in a parallel session. Video script |
| Dec 24 to 26 | Breakpoint demo and digital bench. Second tests. Voice recording |
| Dec 26 to 28 | Write-up and website |
| Dec 28 to 30 | Video, final checks, owner review |
| Dec 31 | Submission-ready |
