# A second random number, judged by circuits

The [first thousand protocols](../../docs/random-protocols/README.md) were judged by the session that also wrote the compiler. The [second judge](../README.md) read the same thousand again. This page asks it about a thousand that nobody has seen: neither of the two judges, nor the compiler.

Sections 1 to 5 were pushed before the number existed. Section 6 came after it.

## 1. The Number

- **Beacon:** drand quicknet, one round every 3 seconds.
- **Round: 35182212**, due on 2026-12-27 at 05:40:00 UTC.
- Protocol `i` comes from SHA-256 of the text `randomness/i/count`, for `i` from 1 to 1,000. Pair `i` is made of the protocols `2i - 1` and `2i` of the text `randomness/pairs`.
- The [workflow](../../.github/workflows/second-number.yaml) starts with the push of these rules, on the branch `second-number`. It logs that the round does not exist yet, waits for it and does the rest.

## 2. What Is Fixed

The first job prints the SHA-256 of each of these files, and the commit.

- The chip: `src/chameleon.v`, as frozen on 2026-12-22.
- The draw and the compiler: `tools/chameleon/protogen/`, unchanged since the first thousand.
- The judge: `judge/`. Its reading of the sheets is the one it had before it met the chip.

## 3. The Test

As in the [judge's page](../README.md#6-the-bench), four rounds of each protocol and of each pair. In every round the chip sends four frames, and gets six. The circuit built for this protocol reads and sends them. Each has a clock of its own, and the edges move.

The last two frames of a round are one with an inverted chip and one behind it. They are not part of pass or fail, because I know since the first thousand that the compiled receiver does not look at the lane's flag for a wrong stuffed bit.

## 4. Counting

- **Pass:** all rounds, both directions, nothing wrong.
- **Fail:** anything else, a crash of the tools too.
- **Refused:** the compiler says that the protocol does not fit the chip. That is no pass.

The first complete run counts. No protocol runs twice, and nothing leaves the list. The number stands next to the first one and is **never added to it**. If a protocol fails, I look for the reason in the sheet, and the result stays a fail.

One change of the bench is known: its first full run failed 11 pairs of the old numbers, because the bench sent before the second circuit had seen its idle line. That is repaired in the version fixed here.

A wrong detail is planted in the circuit of every protocol in a run of its own. The judge has to notice each.

## 5. What I Expect

About 930 of 1,000 and about 470 of 500 pairs, with the rest refused as too fast. The open question is whether one fails.

It does not show more than the first number about real protocols: the space is the same. It shows that the result does not depend on the first thousand, or on the first judge.

## 6. Results

<!-- results: written by number.py -->

Not yet.

<!-- end of results -->
