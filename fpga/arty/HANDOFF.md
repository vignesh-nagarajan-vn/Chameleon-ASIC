# Handoff: the chip and the Ethernet part of a borrowed Arty

Written 2026-12-30, 17:00 UTC, by the cloud session that built `fpga/arty/`. For a session that runs on a computer
with a normal network. It has no memory of this work, so read this page first, then [README.md](README.md),
`CLAUDE.md`, and "Rules on borrowed boards" below. Everything is on the branch `arty`, which starts from `6491778`.

## In short

- **Goal 1, the safe one:** `programs/mdio/mdio_sta.cham`, unchanged, reads and configures the real PHY of the board.
- **Goal 2:** Linux pings the frozen chip over a real Ethernet cable.
- **Where it stands:** both work in simulation. **No board has been reached, so there is no result on hardware.**
- **Why the cloud session stopped:** the boards at `ps1` give a terminal only over ssh (port 1xx22) or a WebSocket.
  The network of that session carries neither. Nothing is known to be wrong with the boards or the build.

## First 15 minutes

The pages of the boards are `https://ps1.fpgas.online/fpgas/pi3.html` and so on, for pi2, 3, 5, 7, 9, 11, 13, 21, 23.
The ssh port is 10000 + 100 x number + 22, so 10322 for pi3. The user is `pi`, and the login banner shows the password.

```bash
ssh -t -p 10322 pi@ps1.fpgas.online plain
```

`plain` gives a shell that nobody else sees. Without it you share a terminal with everybody on that board. On the Pi:

```bash
git clone --depth 1 -b arty https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
```

```bash
cd Chameleon-ASIC/fpga/arty/pi && bash all.sh look
```

`look` changes nothing. It shows who is there, which files and programs, the USB devices, and which network ports
[adapter.py](pi/adapter.py) is willing to touch. Go on only if nobody else is there and exactly one port is "ours".
If `ours` is empty, find out why before you loosen a check: the Pi boots over its own port. Otherwise take another board.

## Then, in this order

| Step | Command in `fpga/arty/pi` | You want to see |
| --- | --- | --- |
| 1 | `bash all.sh load` | `done 1`, then `43484132 0d140005`: the chip answers over JTAG |
| 2 | `bash all.sh mdio` | `"passed": 4, "of": 4` |
| 3 | `bash all.sh ping one`, then other words | `"result": "pass"` for 170 pings and the controls. Write down how many rehearsals there were |
| 4 | Add the names of the boards to rule 1 of "What counts" in README.md, commit, push | the rules are public before the run |
| 5 | `bash all.sh count`, once on each board | 2,000 pings and the controls |
| 6 | Copy `~/arty-results` to `fpga/arty/results/<board>/`, a large capture as `.xz` | |
| 7 | `bash all.sh clean`, delete the clone and `~/arty-results` on the Pi | the adapter is back in `ip -brief link` |

Step 2 counts as a result by itself. The scripts reset the PHY at their end.

## What has never met hardware

These are the likely places for a first failure, in the order in which you would meet them.

1. **The JTAG part of [host.c](host.c)** talks to the FT2232H through usbdevfs. `artyhost-aarch64` and
   `artyhost-armhf` are static programs, built from it, and have never run on a Pi. If step 1 loads with `done 1`
   but no `43484132` comes, look here first, not at the chip.
2. **The FPGA is grade `-1L`,** and the timing report is for `-1`. nextpnr says 62.41 MHz for the first bitstream.
   If results are random, try `bash all.sh load 207`, then a build at 50 MHz (`build.sh bit SEED 50`). At a lower clock,
   every sentence about it has to say so. Below 60 MHz the model lost the first frame after the start. That was not looked into.
3. **The PHY address.** 1 follows from TI's data sheet if the board fits no resistors. `mdio.py` scans all 32.
4. **When TXD moves.** TI wants TXD still from 25 ns before TX_CLK falls until it rises. The sender waits for the fall
   and uses the input filter as a delay, set in `pinger()` of [arty.py](pi/arty.py): 8 clocks at 60 MHz, 4 below 58 MHz.
   The model shows 58 to 150 ns after the rise, and 0 to 165 is allowed. The FPGA's own pins add a delay that the model
   leaves out. If the chip counts frames out but `tcpdump` shows none, or the adapter counts CRC errors, try 4 there.
5. **Frames in, but no answers.** `counters` in the output splits it: `bad_fcs` means that RXD was read wrong,
   `dropped` means that the frame was not for the chip. The commands `watch` and `look` of `artyhost` record the wires.
6. **Tools on the Pi.** The scripts need `openFPGALoader`, `xz`, `ping`, `tcpdump`, `ethtool` and `python3`. `look` names
   what is missing. A package installed there is gone after the next restart of the Pi.

Repair the programs in `fpga/arty/firmware/` or the scripts, never the chip. After a change, run the simulation again
(needs Verilator, `pytest` and `scapy`):

```bash
fpga/arty/build.sh sim && python3 -m pytest -q fpga/arty/sim
```

## Rules on borrowed boards (the owner's)

- The boards are shared. Before **every** load, check that nobody uses the board. If somebody is there, take another one.
- Only the USB adapter that is cabled to the Arty is yours. Never touch the Pi's own port, its routes or its boot.
  The adapter goes into a network namespace, and nothing is sent into the hackerspace's network.
- Load only into the memory of the FPGA, never into a flash memory. Write only registers of the PHY that a reset restores.
- No password, key or token in a shared terminal. Install nothing permanent. Remove your files at the end.
- If a rule of the site forbids any of this, the rule of the site wins.
- If no ping has been answered two hours after the first board was reached, stop. Write down how far it came and why.

## Rules of the project (the owner's)

1. `git diff rtl-freeze-2 -- hw src` stays empty. A real hardware bug goes to the owner with a reproduction.
2. Commits are authored `Vignesh Nagarajan`, small, imperative, **without any AI trailer**, whatever a tool asks for (D-11).
3. Do not change program folders, `test/tb.v`, `test/test.py`, `test/blind_bench.py`, or `isa.py`, `asm.py`, `host.py`,
   `oracle.py` in `tools/chameleon/`. New programs stay in `fpga/arty/firmware/`, so the counts of 134 and 156 stay right.
4. Do not edit `README.md`, `docs/writeup.md`, `docs/writeup-full.md`, `docs/submission-form.md`, the website or the video.
   Propose sentences in the report, each with its source.
5. Do not add these runs to the 11,759.
6. Nothing goes out under the owner's name: no issue, mail or post.
7. Short sentences, plain words, no em dashes. What a result does not show stands next to it. Name no other entry.
8. No tag that starts with `gate-`, `harden-` or `rtl-freeze`. At most 15 commits in all; 4 are used.

**The sentence to earn:** "Linux pings the frozen chip over a real Ethernet cable." Next to it: the PHY makes the signals
on the cable, and the chip talks to the PHY. Never call it 10BASE-T from the chip's own pins.

## Who does what

- **You:** the boards, `fpga/arty/results/`, the results in README.md, and the merge of `arty` into `main`, once, when
  `test` is green. `check` then takes almost 3 hours. Before the merge, add the entry to section 16 of `docs/PLAN.md`,
  a line to `docs/ai-log.md`, and `fpga/arty` and `scripts/release.sh` to the file maps of `CLAUDE.md` and `docs/HANDOFF.md`.
- **The cloud session:** the check of `docs/running.md` in a fresh Ubuntu 26.04, and the rest of "Before Step 6" of
  `docs/TODO.md`. It reports to the owner, and pushes to `arty` only if a command of that page needs a fix. So run
  `git pull --rebase` before you push.

## Done already, besides the boards

- `scripts/release.sh TAG VERSION` makes the files for Zenodo and uploads nothing. It refuses `zenodo-v1`, which has no
  layout run. With `--test-run 51630964140` it makes the same source archive as the published one, byte for byte.
  Its download from GitHub could not be tried in the cloud session.
- `demos/ping/run.sh` ran `ping` as root, and such a `ping` accepts a wrong ICMP checksum. With a planted fault in the
  checksum the demo still passed. It has the setting of `ping_group_range` now: the fault gets 0 of 5, and the right
  program 508 of 508, as before.

## The report to the owner

Short, in this order: did Linux ping the chip, and how many of how many. What MDIO showed. The clock, the boards, and what
stands between the chip and the PHY. What failed. The proposed sentences for the write-up. What is not ready for
release day. The state of CI.
