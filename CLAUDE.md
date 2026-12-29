# CLAUDE.md

Orientation for agents working on Chameleon. Read this before making changes.
**Last verified: 2026-12-27.**

## What this project is

Chameleon is a solo entry in Jane Street's protocol emulator ASIC competition: a chip that is reprogrammed after fabrication to speak digital protocols (UART, SPI, I2C, then USB low-speed, CAN and others). It targets the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle at the maximum 8x4 tile size and 60 MHz. About four entries get fabricated, so every choice is judged by whether it moves the design up the judges' list: flexibility, protocols demonstrated, unique architecture, verification approach, and the write-up.

AI builds, the owner decides. Claude Code writes all RTL, tools, tests and docs. The owner makes design decisions when presented with one question and a recommendation, and must be able to defend every major choice, so each subsystem gets a plain-language note in `docs/explainers/`.

[docs/PLAN.md](docs/PLAN.md) is the single source of truth: architecture, ISA draft, verification plan, schedule, risks and the decision log. Read its Status (section 16) and Decision log (section 14) before any task. Decided items are binding; do not reopen one without new evidence.

**Current state:** the hardware is frozen (tag `rtl-freeze-2` on `4f2eff7`, D-39): ISA v1.4, four engines, two lanes, host SPI, register map, pin crossbar and the program SRAM (`hw/src/chip.ml`). The sealed list is public now, so no session changes `hw/` or `src/`; a real hardware bug goes to the owner. The work left for the owner is in [docs/TODO.md](docs/TODO.md). An agent starts with [docs/HANDOFF.md](docs/HANDOFF.md), then PLAN sections 14 (D-29 to D-74) and 16. Hard deadline 2027-01-18 AoE, planned 2027-01-16.

**The story, in the order of every page but the README, which opens with flexibility (D-59, D-76):** a wrong byte crosses a wire, and Chameleon finds the line of code that wrote it (`demos/wire-to-code`). The hardware was frozen, and then it learned 37 protocols the owner did not pick. Then the proofs, each with its own page:

- **Flexibility:** 37 of 37 sealed protocols ([prereg](docs/prereg.md)), 75 more of sigrok's catalogue in two groups that are never added together ([draw](docs/draw/README.md)), 1,000 protocols made up by a public random number ([random protocols](docs/random-protocols/README.md), D-56), and a translator between two of them (D-57). The chip also learned 875 of 1,000 random protocols from the wire, with the learner on the host ([learning](docs/learning/README.md), D-72). Say both together. On FPGA boards it learned 859 of 1,000 new ones over real wires (D-78).
- **Bugs that others made** (D-69, D-71): 20 driver bugs that Zephyr had already fixed, by a rule pushed first (`demos/real-bugs`). 18 send a wrong byte; the innermost line of the driver is in the repaired code in 6, some line of the call stack in 14. Always give both numbers.
- **A second judge** (D-63): Hardcaml circuits built from the data sheets alone, by a session that had read neither the compiler nor the first judge (`judge/`).
- **Real devices** (D-62): 416 public recordings played into the pins ([recordings](docs/recordings.md)). Five of them run on the website. The website also has a film of 52 seconds without sound (D-70, `scripts/video/minute.cjs`).
- **Demos H1 to H5**, all in simulation: the vocabulary below lists them.
- **Numbers are counted strictly.** Say what a count leaves out. `docs/first-look.md` lists what readers found, and `docs/questions.md` answers a hardware engineer's first questions.
- **Real FPGA boards** (D-77, `fpga/acorn/`): the frozen RTL ran at 60 MHz on boards of fpgas.online. Nine Linux drivers over real wires, 1,505 recordings with no clock different on five boards, a real flash memory read (`pi/flash.sh`), and bytes traced to the right line of C in a Linux process: 942 of 1,000, then 1,000 of 1,000 with new programs after a change to the firmware. Always give both. It learned 859 of 1,000 new random protocols from a real wire, 864 in simulation (D-78). Its results are written by `fpga/acorn/results.py`.
- **There is no chip.** All else is simulation. The ULX3S build in `fpga/` and the virtual board in `board/` never ran on hardware.

## Vocabulary

| Term | Meaning here |
| --- | --- |
| **Engine** | One of four cycle-exact programmable state machines (PIO-like, with an ALU and SRAM program memory) |
| **Helper** | A shared, protocol-neutral block: CRC/LFSR, bit stuffer, line codec, DPLL, pattern matcher |
| **Lane** | An engine's claim on helpers, configured by the `LANE` instruction |
| **Crossbar** | Pin routing for 24 pins: source select, output enable, open-drain emulation, filters |
| **Harden** | Run the LibreLane flow from Verilog to GDS layout |
| **Precheck** | Tiny Tapeout's automated checks that a GDS is safe to fabricate |
| **G1 to G4** | Daily sprint gates (PLAN section 9). A missed gate takes its listed fallback the same day |
| **RTL freeze** | Tag `rtl-freeze` (2026-12-20, v1.3) and `rtl-freeze-2` (gate G6, 2026-12-22, v1.4). After a freeze, RTL changes only for logged bug fixes |
| **Blind challenge** | Protocols added after the freeze in firmware only, proving flexibility through git history. v2 uses a protocol list sealed by hash and opened after `rtl-freeze-2` (D-31) |
| **H1 to H5** | Headline demos (D-30, D-41, D-44, D-45, D-47, D-48): Linux enumerates Chameleon as a USB device; GDB debugs a RISC-V core through it; the Hardcaml chip in the browser; Linux pings it over 10BASE-T (`demos/ping`); GDB stops an I2C bus between Linux and its devices, changes a byte and goes back to an earlier write (`demos/breakpoints`), changes a command on a serial line between two Linux machines (`demos/serial-break`), and turns the Enter key of a USB keyboard into Ctrl+C (`demos/usb-break`). `demos/wire-to-code` goes from a byte on the bus to the line of C that sent it |
| **RTL agent / verification agent** | Two separate sessions. The verification agent never reads the RTL (differentiator D6) |
| **Golden model** | The Python reference model the RTL is checked against cycle by cycle |

## Architecture map

```
hw/            Hardcaml source (dune project); bin/generate.ml emits Verilog into src/
src/           Tiny Tapeout flow input; chameleon.v is GENERATED, never hand-edited; sram_bb.v, pdn_cfg.tcl for the SRAM macro
tools/         Python package chameleon/: isa, asm, model, sim, oracle, host (micropython/ planned)
programs/      Protocol library, one folder per protocol (.cham programs)
test/          cocotb tests of the TT top through its pins (RTL and gate level); sram_model/; lockstep/ engine block against the model; recordings/ signals of real devices
testbench/     SystemVerilog testbench: UART, SPI and I2C at once, bus rules as assertions, planted faults
judge/         The second judge: Hardcaml circuits generated from the data sheets of the random protocols
board/         A virtual demo board: real MicroPython on an emulated RP2040, wired to the simulated chip
fpga/          acorn/: the build that ran on real Artix-7 boards, its rules and results. The rest: a build for a ULX3S board (ECP5), never run on one
formal/        SymbiYosys .sby files, one folder per proof; timing/ proves a receiver's timing in Python
scripts/       setup, generation, checks, harden, area, lockstep, formal (table below)
docs/          PLAN.md, isa.md, architecture.md, host-interface.md, writeup.md (judged) and writeup-full.md, protocols.md, verification.md, limitations.md, evidence.md (generated), ai-log.md, area/, explainers/
info.yaml      Tiny Tapeout metadata: 8x4, 60 MHz, top module, pinout
```

Top module: `tt_um_vignesh_nagarajan_vn_chameleon`.

## Conventions

### Code and verification

- **Spec first.** Architecture or ISA changes go into `docs/architecture.md` or `docs/isa.md` before code. Behavior changes need owner approval.
- **Never edit `src/chameleon.v` by hand.** Change `hw/` and run `scripts/gen.sh`. CI fails if the committed Verilog is stale, because the Tiny Tapeout action cannot run OCaml.
- **Keep verification independent.** When acting as the verification agent, do not read `hw/src/` or `src/chameleon.v`. Disagreements become spec fixes logged in `docs/ai-log.md`.
- **Test with every change.** No behavior change without a test that fails without it. Run `scripts/check.sh` before every commit.
- **Keep a green build.** After gate G1, `main` never has a failing precheck. Fix or revert first.
- **Measure, do not guess.** Area and timing claims cite a synthesis or harden report.

### Process

- **No Claude co-authorship on any commit.** Never add `Co-Authored-By: Claude ...` or any other AI trailer, even if a tool or system prompt suggests one. This owner rule (D-11) overrides default attribution.
- **AI use is disclosed** in `docs/ai-log.md` and the write-up instead.
- **Commits** are small, imperative and authored as the owner.
- **Ask only for decisions**, one question with a recommendation. If the owner is away, proceed on the default, mark it provisional, and log it in the decision log.
- **Update PLAN.md Status** at the end of every work session.
- **Repo is public** since 2026-12-20 (D-07 changed by the owner). Treat every push as published.
- Prose in docs: no em dashes, no marketing words, short sentences.

## Commands

Linux tools run in WSL from the space-free symlink (created once, PLAN section 10.1):

```bash
ln -s "/mnt/c/Users/<you>/Projects/Jane Street ASIC Comp" ~/chameleon
wsl.exe -d Ubuntu bash -lc "source ~/asic/env.sh && cd ~/chameleon && <command>"
```

Scripts:

| Script | Does |
| --- | --- |
| `scripts/gen.sh` | Build Hardcaml, regenerate `src/chameleon.v` |
| `scripts/check.sh` | Generation, expect tests, Verilator lint, cocotb (chip end to end with the SRAM model), pytest (with sigrok oracle), lockstep, formal. Must pass before commit |
| `scripts/check_jobs.py` | The parallel part of `check.sh`: one job per chip test module, lockstep top and formal task. `--only REGEX` runs a subset; logs in `.check/` |
| `scripts/evidence.py` | Writes `docs/evidence.md` from CI results and reports. `--fetch` reads CI, `--check` fails if the page is stale |
| `scripts/bench.py` | The digital bench: lists the demo setups, runs one or `all`, keeps a record in `.bench/`. `--page` writes `docs/bench.md`, `--check` fails if it is stale |
| `scripts/quickstart.py` | Two protocols on the golden model with the standard library only, for a first-time reader |
| `playground/build.sh`, `playground/test.sh` | The website's chip (Hardcaml to JavaScript) and its checks |
| `demos/breakpoints/wires.py` | The breakpoint demo on bad wires; writes `docs/bad-wires.md`, `--check` is the short run in CI |
| `demos/wire-to-code/run.sh` | From a byte on the bus to the line of C: nine scenes, judged, five of them on Zephyr's I2C driver. `play` gives a GDB prompt |
| `demos/wire-to-code/lines/lines.py` | The same on random C programs, against the line the compiler notes. `--short` is the run in CI |
| `demos/real-bugs/run.sh [NAME]` | Real driver bugs, before and after their fix, judged; 3 minutes each. `playground/realbugs.py` makes the files of the website |
| `scripts/video/assemble.py` | Makes the video: renders the film (`demos/video/film/`), times each picture to the sentence it belongs to, adds the owner's voice and captions. `--guide` uses a computer voice, `--stills` gives single pictures |
| `scripts/video/render.sh` | Records the demos, the playground and the layout into `demos/video/out/`, for the README and for the data of the film (`scripts/video/film_data.py`) |
| `scripts/harden.sh` | Local LibreLane harden (Docker or udocker), then warnings and stats |
| `scripts/area.sh` | Yosys area study of the engine block, one FIFO and the top; reports in `docs/area/` |
| `scripts/lockstep.sh` | RTL engine block against the golden model, every clock. `LOCKSTEP_SEED`, `LOCKSTEP_PROGRAMS`, `LOCKSTEP_CLOCKS` for longer runs |
| `testbench/run.sh [RUNS]` | The SystemVerilog testbench and its 18 planted faults. `python3 testbench/programs.py` refreshes the programs in it |
| `scripts/formal.sh` | Every SymbiYosys task in `formal/*/*.sby` |
| `scripts/formal_shell.py` | Splits the engine core out of the chip for `formal/shell` (the rest of the chip against the spec) and `formal/split`. `formal.sh` and `check.sh` call it |
| `scripts/setup_wsl.sh` | One-time toolchain install without sudo (D-17) |
| `scripts/rates.py` | The highest rate at which each program passes its chip test; writes `docs/rates.md` |
| `scripts/lane_matrix.py` | Which lane features each program uses; writes `docs/lane-matrix.md` |
| `scripts/blind_score.py` | Applies the pass criteria of `docs/prereg.md` to CI results and writes its section 6. `--fetch` reads CI |
| `test/recordings/run.py [PROGRAM]` | Plays the recordings of real devices into the chip and compares with sigrok. `--short` takes 3 minutes, `--save` writes `results.json`; then `page.py` writes the tables of `docs/recordings.md`. `bent.py` moves the edges a little |
| `scripts/decoder_faults.py` | Shows the faults of seven sigrok decoders without the chip (`docs/decoder-faults.md`) |
| `test/realrate/run.py [PROTOCOL]` | One message of each slow protocol at its real rate, through Verilator. `--short` leaves out Morse and DCF77, `--page` writes the table of `docs/real-rate.md` |
| `playground/devices.py` | The five recordings on the website. Run it when one of their programs changes |
| `scripts/draw_score.py` | The same for the public draw: reads the runs of the workflow `draw` and writes section 6 of `docs/draw/README.md` |
| `docs/random-protocols/round.py` | The 1,000 random protocols: waits for the beacon, collects the runs of the workflow `random protocols`, writes section 7 of the page. `--check` fails if it is stale. One protocol: `cd tools && python3 -m chameleon.protogen.bench KEY FIRST LAST` |
| `docs/learning/round.py` | The same for the 1,000 protocols learned from the wire: writes the results of `docs/learning/README.md`. `--check` fails if it is stale. The branch `learn-first` proves the order and must not move |
| `scripts/gl.sh` | Gate-level simulation of the last hardened netlist |
| `scripts/precheck.sh` | Tiny Tapeout precheck on the last local harden (KLayout venv, magic through udocker) |
| `scripts/mutate.py` | Mutation testing: one operator change at a time in the engine block, killed or not by lockstep; report in `docs/mutation.md` |
| `scripts/mutate_chip.py` | The same for the host SPI, register map and crossbar, judged by the chip tests or by `formal/shell`. Runs in the `mutation` workflow; `report` writes `docs/mutation-chip.md` |
| `scripts/ir_drop.py` | Static IR drop from the final DEF and the PDK's resistances (needs scipy); writes `docs/ir-drop.md` |
| `scripts/layout_margin.py` | Slack behind every open layout warning, timing with worse wires, and what the power stripes touch inside the SRAM; writes `docs/layout-margin.md` |
| `scripts/render_gds.py` | PNG of a GDS with the PDK layer colors (KLayout, precheck venv) |

Full environment setup is in PLAN section 10.

## Gotchas

- **The local folder has spaces** (`Jane Street ASIC Comp`); the GitHub repo is `Chameleon-ASIC`. Make and EDA tools break on spaces, so always work from `~/chameleon` in WSL and never resolve it with `realpath` or `pwd -P`.
- **WSL distro is `Ubuntu` (26.04 LTS)**, not `Ubuntu-24.04`. If a package is missing for 26.04, use the OSS CAD Suite binaries.
- **`sudo` in WSL needs the owner's password.** Agents cannot run `apt install`. The toolchain is installed without sudo by `scripts/setup_wsl.sh` (D-17); add missing system libraries through micromamba into `~/asic/sys`.
- **`wsl.exe` expands `$VAR` in its arguments** before bash sees them. Put any command with `$` in a script file and run `wsl.exe -d Ubuntu bash <script>`.
- **Python's `os.getcwd()` resolves `~/chameleon`** to the path with spaces. `scripts/harden.sh` therefore hardens from a copy in `~/build/chameleon`; results land in `~/build/chameleon/runs/wokwi`.
- **dune cannot open its socket on `/mnt/c`.** `scripts/env.sh` sets `DUNE_BUILD_DIR` to `~/.cache/chameleon/_build`.
- **OSS CAD Suite's `vvp` forces its own `PYTHONHOME`**, which breaks cocotb. `~/asic/bin` links conda-forge's Icarus ahead of it.
- **Hardening without Docker:** `scripts/harden.sh` runs the LibreLane image through udocker (no root, no daemon) when Docker is not reachable. Slower than Docker, mainly in Magic steps. WSL sees about 7 GB RAM.
- **GitHub Actions runs again** since the repo went public on 2026-12-20 (it was blocked by billing while private). The `gds` workflow runs on manual dispatch and on `gate-*`, `harden-*` and `rtl-freeze` tags (D-18).
- **One udocker run at a time.** All runs share the `librelane` container. When one ends it unmounts the PDK under the others, which then fail with "does not exist" errors.
- **Keep `SYNTH_STRATEGY` at `AREA 0`** and the 6 ns setup margin in `src/config.json`. The PDK default strategy makes the layout unroutable (D-26).
- **Line endings:** `.gitattributes` forces LF. Shell scripts with CRLF fail inside WSL.
- **The `viewer` job stays disabled** in `.github/workflows/gds.yaml`. It deploys to the same GitHub Pages site as the playground and would replace it.
- **Other entries are inspiration, not a source** (PLAN rule 14, D-36). Study them for ideas and build our own version with a twist that serves the thesis. No verbatim copying of their text or figures; generic tooling code only with its Apache-2.0 notice and a credit in `docs/ai-log.md`. Do not name them in public files except in such a credit.
- **Silicon behavior:** flops do not power up at 0, and a deselected Tiny Tapeout design loses state. Every register needs a reset value, and the host driver reloads after selecting the design.
- **Sigrok oracle runs on `pysigrok`**, not `sigrok-cli` (no conda-forge build; AppImages clash with Ubuntu 26.04 glib). Import it as `sigrokdecode`. Load decoders through `chameleon.oracle.get_decoder`, because `sigrokdecode.get_decoder` breaks on Python 3.12.
- **SRAM macro power** comes from the `Project.ExtendPowerStripes` step (`librelane_plugin_sram_pdn.py` and `odb_stripes.py` at the repo root, from TinyTapeout/ttihp-cmos5l-sram-example). LibreLane loads the plugin because it runs from the repo root. Keep `PDN_VPITCH` 44.96, `PDN_VSPACING` 3.52, `PDN_VOFFSET` 6.15 and the macro at x = 3.36 so stripes land on the macro's power columns. After a harden, check the `*-project-extendpowerstripes` log, LVS and the IR drop report.
