# Rules for the Repair in the Wire

Pushed before the runs that count. I made this with the 20 bugs of `demos/real-bugs`, so their result is not an exam.

## Products

**List.** The 24 bugs of [demos/author/exam](../author/exam/list.md), all of them. Nothing of this demo has run with them.

**The repair** is the same rule for each: at the place of the wrong byte (`at` in `bugs.toml`), the wrong value becomes the right one, in every write. Both values and the place come from the list. In six bugs the repaired driver sends the byte to another register (`instead`). A byte cannot be moved to another register this way, so these six count as not repaired.

**The run.** Three recordings for each bug: the driver with the bug, the same file with the repair in the wire, and the repaired driver. The host makes the repair before the program starts, and then it is cut off.

**The score**, read by sigrok on the device's side:

- PLACE: the device is left with the right value at the place of the bug
- SETTINGS: every place that the driver writes is left with the same value as with the repaired driver
- BYTES: all bytes on the bus are the same as with the repaired driver, also the ones that are read

A repair that changes a byte which was right counts against SETTINGS or BYTES, and it is in the table.

**Prediction.** PLACE 17 of 24, SETTINGS 13, BYTES 9.

```bash
python3 demos/live-repair/products.py new --save
```

## Linux

A Linux guest reads a temperature sensor 10,000 times with its own driver, `lm75`. The sensor is a model that lies: bit 6 of every whole degree is stuck at 1, so each reading is 64 degrees too high. The true temperature changes from one reading to the next. The chip clears that bit, and the host is cut off before Linux starts.

**The score:** how often Linux prints the true temperature. **The control:** the same run with no repair has to give 0. **The time** of a transfer with the repair is compared with the time without it.

**Prediction.** 10,000 of 10,000 with the repair, and 0 of 10,000 without. The repair adds less than 1% to the time of a transfer.

```bash
bash demos/live-repair/linux.sh 10000
```
