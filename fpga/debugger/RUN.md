# Run the board kit

For the session with the board. Nothing here needs to be repaired. Last day: 2027-01-08. **A run begun before commit `9058aeb` shows a false
`FAIL` at most steps:** the judge read the recording half a second before the board had written it. The recordings themselves are whole. Then: Ctrl+C, `git pull`,
`all.sh again planted-device "the judge read it too early"`, the same for `planted-list`, then `all.sh`. It judges the other steps again and runs only what is missing.

**1. Claim one Acorn** at `welland`, as for `fpga/acorn`. See that nobody uses it. Log in to its Raspberry Pi with the command on the board's page.
That login is a `tmux` session already, so the run survives a lost connection. Start:

```bash
git clone --depth 1 -b board-debug https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && bash Chameleon-ASIC/fpga/debugger/pi/all.sh
```

About 45 minutes. That is an estimate, no board has run it. If it stops, run the second half of the line again: it goes on where it stopped. A good run prints about 12 lines:

```
check ok 5s | session ok 60s | fixed ok 40s | zephyr ok 60s | zephyr-fixed ok 40s
30 of 30 steps without a failure. Steps put aside: 0
Everything is in /home/pi/debugger-HOST.tar.xz
```

`FAIL` behind a step is a result. Do not repeat it and do not look into it. `ran` means that it is judged later.

**2. Then, on the same board,** about 35 minutes: `bash Chameleon-ASIC/fpga/debugger/pi/again.sh`

**3. Copy the files before the board resets** (it forgets everything). On your computer, in a clone at the branch `board-debug`, with the PORT of the board's page:

```bash
mkdir -p fpga/debugger/results && scp -P PORT 'pi@welland.fpgas.online:debugger-*.tar.xz' fpga/debugger/results/ && scp -r -P PORT pi@welland.fpgas.online:debug-results/again/. fpga/debugger/again/
```

Commit them as Vignesh Nagarajan without any trailer, and push. Do not run a script on them.

**4. Tell the owner:** "The board results are in". Also if it failed: then push what there is.

| What you see | What to do |
| --- | --- |
| `STOP: the design does not answer after loading` | Run the line again once. Then reset the board on its page, wait three minutes, start from 1. Then take another board |
| `STOP: cannot install ...` | The Pi has no internet or a package lock. Wait two minutes, run again, then take another board |
| `STOP: the self-test failed` | Run again once, then take another board. Copy `~/Chameleon-ASIC/fpga/debugger/build/run/log/` first |
| `the JTAG pins are in use`, or a step was put aside for it | Somebody else is on the board. Stop, and take another one |
| Nothing new for 15 minutes | Ctrl+C, wait for the prompt, run again. `all.sh clean` lets go of the wires |
