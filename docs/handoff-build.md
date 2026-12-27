# Handoff from the Build session, last page

For the session that owns the README, the write-up and the website. It has only what is new since commit `9ab9ed1`, which you have merged. Delete it when it is used. Everything here is simulation, nothing in `hw/` or `src/` changed, and **no hardware bug was found**.

## 1. The number that D-68 waited for

> When the first chip comes back, one script of random programs checks it in under a minute. In simulation it notices 84 % of all stuck gates. The hand-written self-test notices 21 %.

- **Number:** 66,089 of 78,664 single gates stuck at 0 or 1 in the routed chip ([run 52105412809](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52105412809)). The self-test noticed 211 of 1,000 random ones ([run 52066398151](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52066398151)). The first of the 54 blocks alone notices 32 %. The script takes 52 seconds of the board's time.
- **Picture:** [board/gates/coverage.svg](../board/gates/coverage.svg). **Link:** [board/gates/](../board/gates/README.md#a-longer-first-day-test)
- **Does not show:** the count drives the chip's pins with the commands of the script, without the microcontroller. MicroPython ran all 54 blocks on a good chip, and one block on the routed gates. A stuck gate is the simplest picture of a broken chip. Slow gates, shorts and bad memory cells are not in the count.
- **To change:** the item in [HANDOFF.md](HANDOFF.md) under "Nice to have" that waits for this number.
- **Your call:** [deeptest.py](../board/examples/deeptest.py) would fit into `bringup/`, as a step after the self-test.

## 2. A link that stops a bus

> Click [board/#stopbus](https://vigneshnagarajan.me/Chameleon-ASIC/board/#stopbus), and some seconds later a live I2C bus stands still in your browser and waits for you.

- **New:** the link runs the breakpoint by itself, in 12 to 22 seconds here. The page then shows the byte 21 on the wires and the clock held low. After `go(91)` it shows how long the bus stood still. `#selftest`, `#uart`, `#thermometer` and `#strip` work the same way.
- **On the routed gates too:** the same script ran with the 34,918 gates of the submitted layout in the chip's place, and sigrok read 21 on one side and 91 on the other ([run 52105412809](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52105412809)).
- **More than one byte:** 16 of 16 random bytes arrive as they were typed, while the thermometer sends 21. The workflow `virtual board` checks this from this commit on.
- **Does not show:** the thermometer is our model and the controller is our Python. The demo with Linux stays the stronger proof.
- **An idea for you:** this is the shortest way for a visitor to try the headline. The first page links to the board, but not to this.

## 3. A control in `demos/` can fail by chance

The scene `zephyr-letgo` of `demos/wire-to-code` failed once on `main` ([run 52108682909](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52108682909), first attempt; the second passed). The control lets the byte go and expects that the program has left the call by the time it halts. On that machine the halt came so soon that the program still waited for the acknowledge bit of the same byte. The chip did nothing wrong. Letting the program run for a few milliseconds before the halt would fix it.

## Rows to paste

**Evidence page**

| Claim | Measured | Evidence | Does not check |
|---|---|---|---|
| A script of random programs notices most stuck gates of a chip | 66,089 of 78,664, against 211 of 1,000 for the self-test | [run 52105412809](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52105412809), [gates/](../board/gates/README.md) | Slow gates, shorts and bad memory cells |

**Limitations**

| Area | Limitation |
|---|---|
| First-day test | 16 % of stuck gates stay unseen. The model has no slow gates and no shorts |

## Branches

`judge-first` (`0fdefa3`), `speed-first` (`efec16a`) and `second-number` (`798deb3`) have to stay. `night-build` and `judge-full` may go.
