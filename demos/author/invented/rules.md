# Rules: A Protocol That Nobody Knows, Down to the Line of C

Pushed before the scored run. The first complete run counts.

**What is asked.** A device speaks a protocol that a random number invented. There is no document. The chip listens, and a [learner](../../../docs/learning/README.md) on the host writes a data sheet from what it hears. Then a C program sends values that it has computed in the same protocol. Which line computed a value?

**The protocols.** `tools/chameleon/protogen/draw.py` with the key `down to the line` and the numbers 0, 1, 2 and so on. The first ten that fit are taken. These do not fit, and each is counted:

- the payload is not made of bytes, because then a C program has no byte to ask about
- a chip, the shortest time between two edges, is shorter than 3.3 microseconds. That is too fast for a processor at 60 MHz that moves the pin by hand
- the learner does not learn it, or finds another width for the payload. How often it learns is the subject of [another exam](../../../docs/learning/README.md)

**The program.** One seed of [`../random/randomc.py`](../random/randomc.py) for each protocol, built with `-O0`, `-Og`, `-Os` or `-O2` by the number of the protocol modulo 4. Its sender is made from the inventor's data sheet, because the program's author knows the protocol. The debugger gets the learned one only.

**The score** is that of the [random programs](../rules.md): the first step of the chain that makes a value is the line that the compiler notes. "I do not know" counts as not right. The frames on the wire are also compared with the inventor's own encoder.

**The control.** In each recording one chip of one message is turned around. The second run has to notice it at this message.

**Before this.** I built it with the key `dev`. There protocols 7, 80 and 99 had all of their 38, 31 and 50 values right, and 24 was left out because of its learner. No number of the key above was drawn.

**Prediction.** 97% or more of 250 to 450 values right, and the control 10 of 10. About 200 protocols are left out, nearly all for their payload.

```bash
python3 demos/author/invented/exam.py --key "down to the line" --save demos/author/invented/results.json
```
