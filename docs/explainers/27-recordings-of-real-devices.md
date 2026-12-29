# 27. Recordings of Real Devices

**The doubt.** Every test partner in this project was written from a document, by an AI
session or by the authors of Linux, QEMU and GDB. Real devices are built by people in a
hurry. They round, they shorten, they do things that the standard does not allow.

**The idea.** The sigrok project collects recordings that people made with a logic
analyzer on their own devices: a charger, a mouse, a car key, a thermometer. A
recording is a list of times at which a wire moved. That is all an input pin needs. So
a script moves the pins of the simulated chip at those times, and the program says what
it hears. sigrok's own decoder reads the same recording, and the two lists are compared.

**Where the chip has to answer.** On I2C, SPI and MDIO a device answers while the other
side is still talking. There the chip plays the device: it gets the bytes that the real
one said, and the recorded controller goes on as if nothing had changed. The recording
cannot react. If the chip answered too late, the recorded controller would not wait,
and the difference would show.

**What happened.** Six programs failed that had passed every test. Three examples:

- A USB thermometer ends its reads in a way that I2C does not allow: it says "one more
  byte, please" and then stops. The program was still holding the data line for that
  byte, so the bus hung for good.
- A lighting desk follows the rules of 1986, with a pause of 4 µs before its first byte.
  Since 1990 it has to be 8, and the program wanted at least 5. It missed most bytes.
- A phone charger holds the first half bit of a message too long. The chip took its
  rhythm from that edge and misread the whole message. The test partner had always sent
  a perfect first bit.

All six are fixed, and each fix has a test that fails without it.

**Then the edges were bent.** A recording is clean: its edges are where they were. So a
script moved them a little, by speed, by width and at random, and the recordings played
again. Two receivers had less room than their own text said. Now they have more.

**The result.** sigrok hears a message in 407 of the 416 recordings. In 373 of these the
chip hears every one. [The page](../recordings.md) goes through the others one by one.

**Why the numbers can mislead.** The first version of the comparison took sigrok's
reading of a bent recording as the truth. But sigrok can be wrong about it too. So the
measure became the reading of the recording as it was made.

**What can be said against it.** A recording is not a device. It cannot react, it has no
voltages, and most have only a few messages. The chip here is a simulation. Its
first real wire came a day later ([30](30-the-chip-on-a-borrowed-board.md)).

**Try it.** Five of the recordings [play on the website](https://vigneshnagarajan.me/Chameleon-ASIC/#devices).
