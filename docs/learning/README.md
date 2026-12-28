# Learning a Protocol From the Wire

A public random number will invent 1,000 protocols. The chip hears each one on the wire, without its data sheet. Then it has to send new messages that the inventor's receiver accepts, and refuse damaged ones.

One protocol from start to end, in a simulation of the chip, in about a minute (needs Verilator):

```bash
cd tools && python3 -m chameleon.learn dev 3
```

Sections 1 to 5 were pushed before the number existed.

## 1. Who Does What

| Part | Does | Knows |
|---|---|---|
| Inventor | Sends frames, and later judges what comes back | The data sheet, drawn by [draw.py](../../tools/chameleon/protogen/draw.py) from the number |
| Chip | Writes down the time of every edge ([record.cham](../../tools/chameleon/learn/record.cham), a program of 8 instructions), later runs the learned programs | Nothing |
| Learner | Reads those times over SPI and writes a data sheet ([learner.py](../../tools/chameleon/learn/learner.py)). It is software on the host | The family of protocols, not the protocol |
| Compiler | Turns a data sheet into a sender and a receiver for the chip. It is the one of the [random protocols](../random-protocols/README.md), not changed for this | The learned data sheet |

The chip is the Verilog that has been frozen since 2026-12-22 (tag `rtl-freeze-2`), in Verilator. All of this is simulation.

**What the learner gets.** The time stamps of one recording, as the host read them over the SPI pins of the chip, and nothing else: not the data sheet, not the random number or the index, not the values in the frames, not the name of the line code. The recording holds 24 frames of ordinary traffic with payloads of different lengths, in pairs as close together as the data sheet allows. After each pair the line rests for 7.5 ms, so that the host can empty the memory. The sender's clock is off by up to 0.5 %, and every edge moves by up to 5 % of a chip. The chip keeps about 900 edges between two rests. When a pair of frames has more, the learner hears fewer than 24.

**What the learner knows.** The kinds of parts that the inventor uses: the line codes, stuffing, start and stop bits, fields, checks and whitening of [the random protocols](../random-protocols/README.md#1-what-a-protocol-is), with their ranges. It also knows that traffic holds payloads of only zeros or only ones now and then. A quarter of the frames do, as in the tests of the random protocols, and the learner uses them to see whitening.

## 2. The Exam

| Step | Passed if |
|---|---|
| Heard | The learner writes a data sheet, and it reads every recorded frame |
| Speaks | The chip runs the program made from the learned sheet and sends 4 new messages. The inventor's receiver, [wire.receive()](../../tools/chameleon/protogen/wire.py) with the inventor's sheet, accepts each one and reads a payload that was in none of the recorded frames |
| Listens | At the same time the chip hears 8 fresh frames of the inventor, 4 of them with one damaged payload bit. It accepts exactly those that the inventor's receiver accepts. Equal messages get equal values, different ones different values |

Every protocol ends in one of four ways:

- **Learned:** all three steps.
- **Gave up:** the learner says that it does not know, and why. That is not a pass.
- **Wrong:** the learner wrote a sheet, and a later step failed. A crash of the tools counts here too.
- **Refused:** the compiler refuses the learned sheet, and it refuses the inventor's own sheet as well. Most of these lines are too fast for the chip. That is not a pass.

**The two sheets are never compared.** Several data sheets describe the same wire: the names of two symbols can be swapped, a field can be read from the other end, a CRC can have another start value and another final XOR. So nobody can say from the wire which one the inventor wrote, and only the wire is judged.

**What the host says.** It picks random values for the fields of the learned sheet, keeps to payload lengths that it has heard, and takes messages whose last bits are new.

## 3. The Controls

A check counts only if it can fail. Three things have to go wrong, for the first 10 protocols of every 50, if they were learned:

- One detail of the learned sheet is changed. The exam has to notice.
- The learned sheet of another protocol takes the exam. The exam has to notice.
- One payload bit is inverted in each frame that the chip sent. The inventor's receiver has to refuse it, if the protocol has a check that covers the bit. This one runs for every learned protocol.

## 4. The Number and the Counting

- **Beacon:** drand quicknet, as in the [public draw](../draw/README.md). One round every 3 seconds.
- **Round: @ROUND@**, due on @WHEN@ UTC.
- Protocol `i` comes from SHA-256 of the text `randomness/i/count`, for `i` from 1 to 1,000. The traffic and the exam come from the same number.
- The workflow [learning](../../.github/workflows/learning.yaml) starts with the push of these rules. It logs that the round does not exist yet, waits for it, and runs the 1,000 protocols on GitHub's servers.
- The branch `learn-first` holds the rules and the finished learner as they were before the number. It does not move again.
- The result is Learned out of 1,000. Gave up, Wrong and Refused stand next to it. Nothing leaves the list.
- The first complete run counts. If the learner gets better later, the new number stands next to the first one, not in its place. If the run stops because of a mistake in the workflow, the workflow is repaired, the same number runs again, and this page says so.

## 5. Known Before the Number

@KNOWN@

<!-- results: written by round.py -->
<!-- end of the results -->
