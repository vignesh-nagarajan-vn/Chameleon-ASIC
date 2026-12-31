# How the run on `pi-sw2-p43` went

2026-12-31, by the session with the board. Times are UTC. The raw logs of the run are in [the file next to this folder](../debugger-pi-sw2-p43.tar.xz), and these are the messages of the scripts.

- **The run began at 21:49 from commit `4637eed`,** before the script waited for the recording. So [kit.log](kit.log) shows `FAIL` at 8 of 30 steps. The judge had looked before the files were there. Judged again from the same raw logs, 29 of the 30 passed.
- **The two planted steps ran again** with commit `9914705`, by the rule in [../../README.md](../../README.md#what-counts). `planted-device` had lost its `witness.json`. `planted-list` had been judged before its recording was there. The first attempts are in the file, under `spoiled`.
- **The first try to repeat `planted-device` did nothing** ([rest.log](rest.log)). `all.sh again` moves the folder of a step and its mark in `done/` to one place, and there they have the same name. So the mark stayed, and the step counted as done. I moved the mark by hand and started the step ([rest2.log](rest2.log)). The script had this fault for the scenes and for `planted-device`. It was repaired after the run.
- **`again.sh` began the live tests that are published already** in `fpga/acorn/again`, because this branch did not have those results yet. I stopped it after about a minute, through its own way out. What it had written is in [stopped-live](stopped-live) and counts for nothing. Then it ran with `LIVE=no`: the 13 recordings of [../../again](../../again/README.md).
