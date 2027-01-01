# Submission Form

The questions of Jane Street's [submission form](https://docs.google.com/forms/d/e/1FAIpQLSedL7exSkltl9oOoXaoSXMcSUmv0WwTRk4mNAC9xCSn_HaEyQ/viewform) and the answers to paste. Read from the form on 2026-12-24. One entry per team, by 2027-01-18, 11:59 pm AoE. This project aims for 2027-01-16.

The gray blocks are the answers, as plain text, because the form shows no Markdown. The form counts words by spaces, so a link is one word. Each answer with a limit is at most 100 words by that count.

## Before Sending

The project is still changing, so the version is left open. `{TAG}` stands for the tag to judge and `{RUN}` for the number of its `gds` run. Both get their values at the very end:

1. **Refresh the numbers and the text.** From [evidence.md](evidence.md): 37 of 37, 927 of 1,000, 875 of 1,000, 17 of 19, 55 of 56, 92.2 million random clocks (half of the 184.3 million compared), 837, 30 and 24 formal, 527 of 527, 215 of 215, 57, 85, 508 of 508. From [fpga/acorn](../fpga/acorn/README.md): 859 of 1,000 learned, 1,505 recordings, nine drivers, and the bytes traced to a line in a Linux process. From [fpga/arty](../fpga/arty/README.md#results): 2,000 of 2,000 pings on one board. From the [real bugs](../demos/real-bugs/README.md#the-result): 6 and 14 of 18, and the same on a board in [fpga/debugger](../fpga/debugger/README.md#results). From section 8 of the [full version](writeup-full.md) of the write-up: slack, maximum clock and open warnings. Check that the answers still describe the project.
2. **Tag the final commit.** The form asks for one commit, and for the GitHub Actions run of that same version. A tag whose name starts with `harden-` starts the `gds` workflow on exactly that commit. Any such name works.
3. **Wait for the run**, about 4 hours. The jobs `gds`, `precheck` and `gl_test` must be green.
4. **Make a filled copy** and paste from it. Do not commit it: a new commit would come after the tag.

   ```bash
   sed -e 's/{TAG}/your-tag/g' -e 's/{RUN}/run-number/g' docs/submission-form.md > ../submission-filled.md
   ```

5. **Fill in what is marked "Owner".** Contact details stay out of this public page.

## Team Info

### What's your team name?

The form says that a person working alone can use their own name.

```text
Vignesh Nagarajan
```

### Who's the main contact for this entry?

```text
Vignesh Nagarajan
```

### What email address should we use to reach you?

**Owner:** type it into the form.

### Who's on your team?

**Owner:** confirm. The affiliation and the website are from the public GitHub profile, the year is from the README.

```text
Vignesh Nagarajan
Status: undergraduate, first year (Computer Science)
Affiliation: Texas A&M University
Website: https://vigneshnagarajan.me/
```

### If selected, which country will you want your demo board shipped to?

**Owner:** type it into the form.

## Tapeout Details

### What's your project called?

```text
Chameleon
```

### What's the URL of your public GitHub repo?

```text
https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
```

### Which commit SHA or release tag should we judge?

```text
{TAG}
```

The hardware is the one of tag `rtl-freeze-2` (`4f2eff7`). What came after it is firmware, tests, tools and documents.

## Your Chip

### What does your chip do, and what makes it unique? (max 100 words)

```text
I froze this chip. Then it learned 37 protocols I had not picked, each by a new program, from a hash-sealed list.

No protocol is built in. Four cycle-exact engines share one SRAM, and two lanes do CRC, stuffing, line coding and clock recovery.

Your post (https://blog.janestreet.com/protocol-emulator-asic-competition/) names hardware debugging and reverse engineering. Debugging: two programs hold an I2C bus at a wrong byte and halt the processor. Unmodified GDB, with host software, names the line behind it. No breakpoint hardware. Reverse engineering: the chip hears an invented protocol, host software works out its rules, and the chip speaks it.
```

### Which protocols have you demonstrated? (max 100 words)

The form adds: What runs on the chip vs. the host? How can we try a new protocol without changing the RTL? Point us to an example program or config that we can edit, build and load.

```text
UART, SPI, I2C (both roles), low-speed USB, CAN, 10BASE-T (Linux pings it), JTAG, SWD, PS/2, WS2812, 37 from a sealed list (LIN, DALI, USB Power Delivery) and most of sigrok's other decoders (S/PDIF, FlexRay, SD cards): https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/protocols.md

Chip: bit timing, framing, CRC, handshakes. Host: loads programs, sets registers, moves data over SPI.

New protocol: invent or write one in the browser: https://vigneshnagarajan.me/Chameleon-ASIC/invent-a-protocol.html
Step by step: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/adding-a-protocol.md

To edit one, in a path without spaces: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/programs/uart_rx/uart_rx.cham
Then this assembles it, loads it into the simulated chip and tests the pins:
python3 scripts/check_jobs.py --no-ocaml --only uart_rx

Simulated, then replayed on FPGAs.
```

### Which 2-3 capabilities are you most proud of? (max 100 words)

The form adds: For each, point us to a test or result at the submitted commit. Tell us what you tested, under what conditions and what's still untested.

```text
1. Sealed list, opened after freeze: 37 of 37: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/prereg.md Random ones: 927 of 1,000: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/random-protocols/README.md Learned by listening, on the host: 859 of 1,000 on FPGAs, 875 simulated: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/learning/README.md
2. From Byte to Code. Simulated, then with processor and device model in one FPGA: stopped all 18 wrong bytes of Zephyr bugs. Repaired code: in 14 call stacks, sending it in 6: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/demos/real-bugs/README.md 23 of 24 others traced (16 by stack), simulated: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/demos/author/README.md
3. On boards, GDB names Linux process and line for 942 of 1,000 bytes, 1,000 after firmware change: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/fpga/acorn/README.md

Rest simulated. Untested: silicon.
Gaps: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/evidence.md
```

### How did you verify your design? (max 100 words)

The form adds: Describe any unusual techniques and point us to instructions for rerunning your tests.

```text
RTL and an independent model agree for 92.2 million random clocks. 837 tests drive the pins. 30 unbounded proofs pass, one over every instruction. The routed netlist is proved equivalent and passes 215 zero-delay tests.

On five FPGA boards (12,203 runs), nine Linux drivers use the frozen RTL and 1,505 replays match simulation: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/fpga/acorn/README.md
Another answers all 2,000 Linux pings over a real cable. That board's Ethernet part makes the signals: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/fpga/arty/README.md

Unusual: a proof catches all 527 faults planted outside the engine core. Recordings of real devices broke six tested programs, now fixed.

Rerun: scripts/check.sh, setup: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/running.md
Details: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/verification.md
```

### If you used AI tools, how did you convince yourself of the design's correctness and consistency with the spec? (max 100 words)

The form adds: For example, formal verification, testbenches, hardware testing, etc.

```text
I designed Chameleon and directed its construction. AI agents wrote the RTL, tools and tests. No agent was trusted to check itself. One wrote the reference model without reading the RTL, and 57 open questions got written entries. Later sessions checked the finished firmware and found 85 faults in programs that had passed: 83 are fixed, 2 documented.

Software I did not write judges the pins: Linux, GDB, OpenOCD and sigrok. Hardware testing: on borrowed FPGA boards, Linux found one of those faults on the first day. Remaining risk: similar models can misread a sentence the same way.

Log: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/ai-log.md
```

### Where can we read about your design?

The form adds: Point us to docs on the architecture, instruction set or bitstream format, and any unusual design techniques.

```text
Start here, the write-up: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/writeup.md
Architecture: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/architecture.md
Instruction set and assembler syntax: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/isa.md
Host interface and register map: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/host-interface.md
Unusual techniques, one plain-language note each: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/{TAG}/docs/explainers
Rates, lanes, memory, power, pins, in short answers: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/questions.md
Known limits: https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/docs/limitations.md
The chip in a browser: https://vigneshnagarajan.me/Chameleon-ASIC/
```

## Tiny Tapeout

### Did the Tiny Tapeout flow and the hosted ttihp27a precheck pass on the exact GDS you're submitting?

Choices: Yes, built on GitHub Actions / Yes, built locally / No.

```text
Yes, built on GitHub Actions
```

True today for `rtl-freeze-2`: [run 51630964140](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140), with `gds`, `precheck` and `gl_test` green at the action tag `ttihp27a`. Choose it only after the run of the submitted tag is green too.

### Link to the passing GitHub Actions run for the submitted version.

The form shows this question after the first choice above. It is the run of `{TAG}`.

```text
https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/{RUN}
```

The new run should give the same layout, because `src/` is the same. Two earlier runs from different commits gave the same netlist and no difference between the two GDS files ([netlist-checks.md](netlist-checks.md)). That holds as long as the `ttihp27a` tag brings the same LibreLane version, now 3.1.0. If the numbers change, update section 7 of the [write-up](writeup.md) and section 8 of its [full version](writeup-full.md) first.

## Flow, Licenses and Shuttle

### Did you change anything in the flow that we or Tiny Tapeout should know about?

Optional. The form adds: For example, list any SRAM power fixes, custom timing constraints or pinned tool versions.

```text
The workflow uses the standard ttihp27a actions. All changes are in src/config.json, src/pdn_cfg.tcl and two Python files in the repo root, against the Verilog template:

1. SRAM macro: RM_IHPSG13_1P_1024x32_c2_bm_bist from the PDK, placed at the lower left.
2. SRAM power: a custom step, Project.ExtendPowerStripes, runs after OpenROAD.GeneratePDN and extends the Metal4 stripes over the macro (librelane_plugin_sram_pdn.py and odb_stripes.py, based on Tiny Tapeout's SRAM example and Ken Pettit's Apache-2.0 code). PDN pitch, spacing and offset match the macro's power columns.
3. Checks relaxed because of the macro: ERROR_ON_PDN_VIOLATIONS 0, ERROR_ON_ILLEGAL_OVERLAPS 0, RUN_MAGIC_DRC 0, RUN_IRDROP_REPORT 0. The first three are set the same way in Tiny Tapeout's SRAM example. LVS is clean, and the precheck's KLayout DRC passes on the final GDS. The IR drop is my own static estimate (docs/ir-drop.md).
4. Synthesis: SYNTH_STRATEGY AREA 0. The PDK default made the layout unroutable.
5. Timing repair: 6 ns setup margin before routing, wire length limit 400 um, slew margin 50 %, capacitance margin 40 %.

No custom SDC file. No pinned tool versions: LibreLane is the one the action brings, 3.1.0 in the run above.
Open warnings: 32 slew, 7 capacitance, 5 fanout, 23 Magic overlaps at the SRAM. Each one is explained, with its slack, in docs/layout-margin.md.
```

### Which open-source licenses cover your design and documentation?

The form adds: Link to the license files in your repo. To go on the shuttle, both must be compatible with Apache 2.0 under [Tiny Tapeout's terms](https://tinytapeout.com/terms/) (section 4.1).

```text
Apache License 2.0 for both the design and the documentation:
https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/{TAG}/LICENSE
```

The sigrok decoders are GPLv3. They are used only in tests, installed by `pip`, and not in the repository.

### If selected, could you help with any small, non-functional fixes needed for the March 2027 shuttle?

Choices: Yes / No / Not sure. **Owner:** confirm.

```text
Yes
```

### Any timing constraints we should know about?

Optional.

```text
One clock, 60 MHz (16.667 ns), from the standard clk pin. No custom SDC, no extra clocks.
Setup slack at 60 MHz is +0.890 ns in the slow corner, so 63.4 MHz is the maximum there. Hold slack is +0.091 ns in the fast corner. Wires are nominal, the only set the flow has; in the slow corner 60 MHz still holds with wires 5% worse, and fails at 10% (docs/layout-margin.md). These are static timing results, not silicon.
Host SPI: mode 0, SCK at most 5 MHz, high and low for at least 50 ns each. SCK is sampled by the 60 MHz clock and is not a clock in the design. Protocol inputs pass 2-flop synchronizers.
```

## Featuring Your Work

### May Jane Street feature your project and link to your public repo on our blog, even if you don't win?

Choices: Yes / No. **Owner:** confirm.

```text
Yes
```

### If yes, how should we credit you?

Optional. **Owner:** confirm.

```text
Vignesh Nagarajan, https://vigneshnagarajan.me/
```

### Would anyone on your team like to hear about opportunities at Jane Street?

Optional, one person per line: name, then email. **Owner:** decide, and type it into the form.

### Comments: anything else we need to know?

Optional.

```text
Start in a browser, with the Hardcaml chip itself: https://vigneshnagarajan.me/Chameleon-ASIC/ (find the line of C behind a byte, press "Stop it yourself" to freeze an I2C bus, or write your own program)
Or in a minute, with Python 3 and nothing else: python3 scripts/quickstart.py

The hardware was frozen on 2026-12-22 at tag rtl-freeze-2. To see that only firmware, tests, tools and documents came after it, this prints nothing: git diff rtl-freeze-2 {TAG} -- hw src

On the sealed list: loads, stores and a second CRC setting were specified four hours before the list was hashed (commit 013606a, then d234a18), and committed as hardware after it: loads and stores 48 seconds later (commit d921a96), the CRC setting 78 seconds later. 19 of the 37 programs use loads or stores. The sessions that built them were not given the list. docs/prereg.md has the rules. The second round (docs/draw/README.md), where 17 of 19 signal formats and 55 of 56 command sets pass, has no such gap: the hardware had been frozen for three days, and a public random number set the order. It is never added to the 37. In both rounds later checks found faults in programs that had passed. They are fixed and listed.

On speed: 23 of the 37 are slow protocols, and their scored tests run faster than in life. Each also ran at its real rate (docs/real-rate.md).

On the board: the program memory is SRAM, so the host must load the programs again each time the design is selected. bringup/README.md has a self-test for the demo board, and board/gates/README.md a longer one that notices 84% of stuck gates. The first also passed on five FPGA boards. The second has run only in simulation.

Thank you, Ben and Anish, for organizing this and for answering my questions by email. I learned a lot.
```

Add the link to the video when it is published, here and in the YouTube button at the top of the [write-up](writeup.md).

### Do you agree to the Tiny Tapeout terms?

The form's text: I've read and agree to the [Tiny Tapeout terms and conditions](https://tinytapeout.com/terms/). I understand that if my design is selected, I'll need to submit it to the March 2027 shuttle by Tiny Tapeout's deadline. That deadline won't be extended, and if I miss it, my design won't be manufactured.

**Owner:** read the terms and tick "I agree". Nobody else can do this.
