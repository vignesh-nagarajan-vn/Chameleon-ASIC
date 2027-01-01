# Rules for a New Program in the Middle of a Byte

Pushed before the run that counts. Before it, I ran `talk.py try` with a controller of my own: 95 swaps with no wrong transfer, after a first try of 20 with 2 wrong ones, which was a mistake of mine in `swap.py`. The control ran 20 times and broke 20 times. Linux has not run with this yet.

**The run.** A Linux guest uses a temperature sensor with its own driver, `lm75`. 900 times it reads the temperature and writes a limit. Meanwhile the engine gets another program 1,000 times, at a random clock of a running transfer. Two programs take turns. Both are `programs/i2c_break`, at two places in the memory. The second one also clears bit 6 of the temperature, by which the sensor lies. So each reading tells which program has carried it.

**Right is**

- a reading that is true if the second program carried it, and 64 degrees too high if it was the first one. If the program changed during this transfer, both are allowed, and nothing else is
- a limit that arrives at the sensor as Linux wrote it, read by sigrok on both sides of the chip
- no error in the kernel's log

**Places.** The engine can be stopped before each of the 8 bits of an address, of a register number, of a byte to the device and of a byte to the controller, and at the two kinds of ACK. These are 34 places. The table says how often it was at each.

**The control.** 100 times the same program is simply stopped and the new one started, which is what one does with a microcontroller. Then two transfers of my own controller have to be right. The bus is not held, and nothing is carried over.

**Prediction.** 1,000 swaps, 900 of 900 readings and 900 of 900 limits right, all 34 places used. In the control 95 or more of 100 go wrong. SCL is held for less than 1 ms each time.

```bash
bash demos/live-swap/linux.sh 900 --save
python3 demos/live-swap/talk.py reload 100
```

## A Second Run

**The first run** had 1,000 swaps, and all readings and limits were right, as predicted. But only 31 of the 34 places were used: the engine never stopped before bit 6 of an address, a register number or a byte to the device. The host wrote the four changes always in the same order. An engine that had just passed the first place reached the second one before it was changed.

Now the order is random each time. Nothing else is different, and the random numbers are others because of it. Both runs stay on the page.

**Prediction.** 1,000 swaps, 900 and 900 right, 34 of 34 places.
