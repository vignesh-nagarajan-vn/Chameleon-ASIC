# Run the board kit

For a session with a board. The kit [has run](README.md#results), so another run is a repetition, and its results get a row of their own.

**1. Claim one Acorn** at `welland`, as for `fpga/acorn`. See that nobody uses it. Log in to its Raspberry Pi with the command on the board's page.
That login is a `tmux` session already, so the run survives a lost connection. Start:

```bash
git clone --depth 1 https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && bash Chameleon-ASIC/fpga/debugger/pi/all.sh
```

About eight minutes. If it stops, run the second half of the line again: it goes on where it stopped. A good run
prints rows like `check ok 8s | session ok 8s | fixed ok 12s |` and ends with `30 of 30 steps without a failure. Steps put aside: 0`.

`FAIL` behind a step is a result. Do not repeat it and do not look into it. `ran` means that it is judged later.

**2. The repaired programs** have their result, so `again.sh` runs nothing from a fresh clone ([how to run it anyway](again/README.md#how-to-run-it)).

**3. Copy the files before the board resets** (it forgets everything). On your computer, in a clone, with the PORT of the board's page:

```bash
mkdir -p fpga/debugger/results && scp -P PORT 'pi@welland.fpgas.online:debugger-*.tar.xz' fpga/debugger/results/
```

Commit them, also if the run failed. `python3 fpga/debugger/results.py page` then writes the tables.

| What you see | What to do |
| --- | --- |
| `STOP: the design does not answer after loading` | Run the line again once. Then reset the board on its page, wait three minutes, start from 1. Then take another board |
| `STOP: cannot install ...` | The Pi has no internet, a package lock, or only 1 GB of memory (`pi-sw2-p44`). Wait two minutes, run again, then take another board |
| `STOP: the self-test failed` | Run again once, then take another board. Copy `~/Chameleon-ASIC/fpga/debugger/build/run/log/` first |
| `the JTAG pins are in use`, or a step was put aside for it | Somebody else is on the board. Stop, and take another one |
| Nothing new for 15 minutes | Ctrl+C, wait for the prompt, run again. `all.sh clean` lets go of the wires |
