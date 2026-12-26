# A Translator Between Protocols

Two devices that speak different protocols cannot talk to each other, unless something between them knows both. Here the chip is that something. It hears protocol A on one pin and says the same bits in protocol B on another. The host loads the program and starts it. After that it takes no part.

The two protocols are random again. A public number invents 1,000 [random protocols](../random-protocols/README.md), and each pair of neighbors becomes one translator. The hardware has been frozen since 2026-12-22 (tag `rtl-freeze-2`).

Sections 1 to 4 were pushed before the number existed. Section 5 on came after it.

## 1. How It Works

| Engine | Program |
|---|---|
| 1, with lane 1 | The receiver of A. It checks the frame and leaves its values in memory |
| 2 | Takes the bits out of A's values and packs them into B's |
| 0, with lane 0 | The sender of B. It makes a frame with its own framing, checksum and speed |

The receiver and the sender are those that the [compiler](../../tools/chameleon/protogen/compiler.py) already made for the 1,000 random protocols. New are their two ends and the program of engine 2, in [translate.py](../../tools/chameleon/protogen/translate.py). The engines hand frames over in the shared memory and with two event flags.

## 2. What a Translation Is

The message of a good frame is the bits of its values, in the order of the wire, the highest bit of each value first. It fills a frame of B in the same way: the fields in front of the payload, then the payload.

- **Too long for one frame of B:** it goes on in the next.
- **Ends early:** the last value is filled up with zeros, and so is a payload of fixed length. A payload has at least one unit.
- **Fields of B behind the payload** are 0.
- **A damaged frame of A** is not passed on.

So the bits come across, but not what they mean. A lamp gets the bits of a remote control's key, not a command that it knows.

## 3. The Test

Verilator runs the frozen [src/chameleon.v](../../src/chameleon.v), and the test reaches only its pins. Pair `i` is the protocols `2i - 1` and `2i` of the new number, for `i` from 1 to 500.

- **A's wire** gets three pairs of frames, each pair as close as the data sheet of A allows. The first frame of the second pair has one damaged bit. The clock of the sender is off by up to 0.5 % and every edge by up to 5 % of a chip.
- **Pauses.** The next pair comes when B has had the time to say the last one. The chip holds two frames of A. If A is faster than B for longer than that, frames are lost, and no buffer would change that.
- **B's wire** is compared with the frames that a second program in plain Python works out from the rules above. Every edge has to be in its place, no frame may be missing and none may be extra.
- **Pass, fail and refused** are counted as [before](../random-protocols/README.md#4-counting). Nothing leaves the list, and the first complete run counts.
- **Control.** For the first ten pairs of each fifty, the chip gets a program for a data sheet with one detail changed, of A or of B. The test has to notice.

**The number:** drand quicknet, round 35173492, due on 2026-12-26 at 22:24:00 UTC. The workflow [translator](../../.github/workflows/translator.yaml) logs that it does not exist yet, waits for it and runs the pairs.

**Real protocols.** Ten more translations are between [protocols that exist](../../tools/chameleon/protogen/known_pairs.py), at their real rates, such as from a NEC remote control to the DALI bus of a lamp. There sigrok, which this project did not write, reads what the chip says.

## 4. Known Before the Number

The translator was tried on the chip with about 150 pairs from other keys (`tdev`, `trial`). The first runs lost frames, because engine 2 nested one call more than the chip's stack holds. Since that was fixed, none has failed. Of 600 pairs that were only compiled, 566 fit, and the others are too fast. The ten real translations passed. So the expected result is about 470 of 500, and the open question is whether one fails.

What this does not show: both directions at once, an answer from B to A, or a meaning. The kinds of protocols are ours. And it is a simulation of the RTL, not a chip.

<!-- results: written by round.py -->

## 5. Results

**471 of 500 pairs pass. 0 fail. 29 are refused.**

Randomness of round 35173492: `ddc4965ff39424557764955ec3b3be0215761e65ffcce50c01d8eab71e364060`. Commit `1da2e5e`, [run 52015758198](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52015758198). All rows: [results.json](results.json).

- **Refused:** 28 for speed, 1 for memory.
- **Frames:** 2,423 heard, 4,472 spoken.
- **Memory:** 259 to 1020 of 1,024 words for the three programs and their tables, half of them below 581.
- **Speeds:** the slowest line that passes has 10,034 chips a second, the fastest 3,979,904. The largest step between the two sides of a pair is a factor of 294.
- **Control:** a program for a changed data sheet was noticed 95 times of 95.

## 6. After the Run

- **Order of events.** GitHub received the push of `1da2e5e` at 22:07:30 UTC on 2026-12-26. Eight seconds later two relays of the beacon answered the first job of [the run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52015758198) that they did not have round 35173492. It came at 22:24. Its signature fits the public key of the beacon, by the check in [docs/draw/verify.py](../draw/verify.py).
- **The control** ran on 100 pairs. Five had no detail that could be changed or were refused, so 95 count.
- **Ten real translations** passed in the same run, read by sigrok.
- **In a browser.** The website has the translator in JavaScript ([let two protocols talk](https://vigneshnagarajan.me/Chameleon-ASIC/#translate)). [test_translate.py](../../playground/test_translate.py) compares 300 of them with this one, word for word.
