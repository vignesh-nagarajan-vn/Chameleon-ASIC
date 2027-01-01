# From an Invented Protocol to the Line of C

A protocol that nobody had before today. The chip listens to it and learns it, and then the same wire leads to the line of C that worked out a value. No data sheet is used for that.

1. A random number invents a protocol, as in [the random protocols](../../../docs/random-protocols/README.md).
2. A random C program sends its values with it, by moving one pin of a RISC-V microcontroller.
3. The chip records the edges, and the [learner](../../../docs/learning/README.md), which is software on the host, works out how the bits are written.
4. `rewind` runs the C program a second time and follows each value back to the line that made it. The compiler's own notes say which line is right.

**All of this is a simulation.** The [rules](rules.md) were pushed before each run.

## Results

<!-- results: page.py -->
| Run | Protocols | Values with the right line | "I do not know" | Another line, or none | A changed bit noticed | Protocols left out |
|---|---|---|---|---|---|---|
| First | 10 | **167 of 351** (48%) | 170 | 14 | 9 of 10 | 288: 272 its payload is not made of bytes, 14 too fast for a pin that is moved by hand, 1 learned with another width of the payload, 1 not learned |
| Second | 10 | **342 of 399** (86%) | 0 | 57 | 10 of 10 | 249: 236 its payload is not made of bytes, 10 too fast for a pin that is moved by hand, 3 not learned |

Each protocol:

| Run | Number | Line code | Chips each second | Compiled | Right | "I do not know" | Why not |
|---|---|---|---|---|---|---|---|
| First | 50 | pulse | 46,367 | `-Os` | 42 of 42 | 0 |  |
| First | 73 | nrz | 15,245 | `-Og` | 0 of 31 | 31 | message 1 of the second run is another one than in the recording |
| First | 105 | nrz | 32,144 | `-Og` | 35 of 37 | 0 |  |
| First | 109 | nrzi | 61,443 | `-Og` | 0 of 36 | 36 | no instruction of the second run has this value |
| First | 112 | pulse | 146,530 | `-O0` | 30 of 38 | 0 |  |
| First | 145 | biphase | 15,938 | `-Og` | 0 of 31 | 31 | message 1 of the second run is another one than in the recording |
| First | 160 | nrz | 11,758 | `-O0` | 0 of 34 | 34 | message 1 of the second run is another one than in the recording |
| First | 262 | biphase | 47,636 | `-Os` | 37 of 41 | 0 |  |
| First | 268 | pulse | 10,011 | `-O0` | 0 of 38 | 38 | message 2 of the second run is another one than in the recording |
| First | 296 | machine | 157,656 | `-O0` | 23 of 23 | 0 |  |
| Second | 28 | pulse | 213,264 | `-O0` | 0 of 52 | 0 |  |
| Second | 81 | pulse | 120,546 | `-Og` | 47 of 48 | 0 |  |
| Second | 84 | pulse | 50,807 | `-O0` | 51 of 52 | 0 |  |
| Second | 114 | biphase | 12,727 | `-Os` | 23 of 23 | 0 |  |
| Second | 127 | machine | 22,260 | `-O2` | 22 of 22 | 0 |  |
| Second | 172 | manchester | 11,990 | `-O0` | 36 of 36 | 0 |  |
| Second | 210 | machine | 10,024 | `-Os` | 38 of 38 | 0 |  |
| Second | 227 | biphase | 41,583 | `-O2` | 45 of 48 | 0 |  |
| Second | 231 | miller | 44,570 | `-O2` | 32 of 32 | 0 |  |
| Second | 257 | pulse | 96,317 | `-Og` | 48 of 48 | 0 |  |
<!-- end of results -->

- **Both runs missed my prediction.** I had expected 97% or more in the first, and 94% or more in the second.
- **The first run was bad mostly because of my bench**, which ran messages together that were slower than it had expected ([what was wrong](rules.md#a-second-run)). It stays here.
- **In the second run one protocol lost everything:** number 28, with 0 of 52. Each time the tool named a table that describes the protocol, and not the line of the program. It did not say that it was unsure. I have not repaired it, or found out why.
- **One more protocol ran and is not in the table.** Four run side by side, so number 259 was finished too, after the ten that count. It had 0 of 23: in the second run of the program its third message was another one than in the recording, and the tool said so and named no line. With it the second run would be 342 of 422.
- **Most protocols are left out**, nearly all because their values are not bytes, which my C programs send. So this says nothing about those.
- **The pin is moved by the program itself.** Protocols that are too fast for that are left out too.

```bash
bash demos/author/build.sh
python3 demos/author/invented/exam.py --key "down to the line again" --save found.json
```
