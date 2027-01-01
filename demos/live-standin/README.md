# A Stand-In for a Device That Dies

The chip sits in an I2C bus and learns what a sensor has in its registers, from every byte that passes. When the sensor does not answer any more, the chip answers in its place. When the sensor comes back, the chip steps back. No host is needed for it.

Everything on this page is simulation. Linux runs in QEMU, a model of a controller makes its transfers on the wires, and the sensor is a model. The [rules](rules.md) were on `main` before the run.

## Result

<!-- written by page.py -->

| What Linux gets | Reads, with the stand-in | Writes, with the stand-in | Reads, without | Writes, without |
|---|---|---|---|---|
| The value of the sensor | 474 | 492 | 219 | 220 |
| The chip answers with a kept value | 478 | 472 | 0 | 0 |
| A wrong value | 0 |  | 0 |  |
| An error | 0 | 0 | 763 | 762 |
| The sensor dies in this transfer: any value | 40 | 13 | 9 | 0 |
| The sensor dies in this transfer: an error | 8 | 23 | 9 | 18 |
| The sensor was dead before two values had passed | 0 |  | 0 |  |

The sensor died 84 times in the first run and 36 times in the second. An error takes Linux less time than an answer, so the two runs differ. The kernel is `Linux 7.0.0-56-generic`.

<!-- end -->

## How

[`standin.py`](standin.py) puts about 70 instructions behind one of the four slots of [`programs/i2c_break`](../../programs/i2c_break) and changes two of its own instructions. The program in the repository stays as it is.

- A byte that passes waits until the sensor has answered to its address once more. Then it goes into a table. A sensor can die in the middle of a byte, and a broken byte must not be kept.
- If nobody answers to the address, the chip gives the ACK itself. A read gets its bytes from the table, and a write goes into it.
- One word of the memory says that the device is gone. A host can read it.

## Limits

- **An old value looks like a new one.** A program that has to know that its sensor is dead must not get this. It is for a bus that should go on until somebody repairs it, and somebody has to look at that word.
- The transfer in which the device dies can fail.
- The kept value can be the last but one.
- A device that is gone for less than one transfer and then answers again is not noticed, and the broken byte of that moment is kept.
- When the device comes back, the chip does not write its settings again. The values are in the table, and a host could do it.
- One device, 16 registers of up to two bytes. A device that counts its registers up by itself is not followed.

## Run It

```bash
bash demos/live-standin/linux.sh 1000           # needs QEMU 9 or newer
python3 demos/live-standin/talk.py try 100      # after it, or after demos/breakpoints/setup.sh
```
