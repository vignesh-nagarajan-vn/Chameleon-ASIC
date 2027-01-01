# A Repair That Stays in the Wire

A debugger finds the wrong byte. But the product is in the field, and its program cannot be changed today. Here the chip stays in the I2C bus and changes this one value from now on. The bus is not held for it, and no host is needed any more.

Everything on this page is simulation. The [rules](rules.md) were on `main` before the runs that count.

## How

[`programs/i2c_break`](../../programs/i2c_break) already compares every byte with four places while it passes. A breakpoint jumps from there to the part that stops the bus. A repair jumps to at most 12 instructions of its own instead, changes the byte and goes on. These are 48 clocks at most, and one bit at 100 kHz has 600. [`repair.py`](repair.py) makes the instructions from a rule:

| Rule | What happens to the byte |
|---|---|
| `always(0x38)` | It becomes 0x38 |
| `instead_of(0x30, 0x38)` | A 0x30 becomes 0x38, all others pass |
| `bits(0xBF, 0x00)` | AND with the first number, OR with the second |
| `at_most(80)` | A larger number becomes 80 |

Three places can have a repair at the same time. In GDB, when the chip holds the wrong byte:

```
(gdb) monitor repair 0x38
```

## Linux Reads a Sensor That Lies

Linux reads a temperature sensor with its own driver, `lm75`. In the sensor, which is a model, one bit is stuck: every reading is 64 degrees too high. The true temperature changes all the time. The chip clears the bit, and the host program stops the run if anybody uses the chip's SPI after the start.

<!-- linux: written by page.py -->

| | Reads | Linux prints the true temperature | 64 degrees too high | Errors in the kernel log |
|---|---|---|---|---|
| With the repair | 10,000 | **10,000** | 0 | 0 |
| Without | 10,000 | **0** | 10,000 | 0 |

The kernel is `Linux 7.0.0-56-generic`. The temperatures had 128 different values.

<!-- end of linux -->

The prediction was the same. It also said that a transfer takes less than 1% longer. The run does not show that: both kinds took the same time, but the simulation looks at the clock only every 2,000 clocks, and a transfer has 65,000.

## Programs With a Bug of Others

The list is that of [demos/author/exam](../author/exam/list.md): 24 bugs in drivers of Zephyr, NuttX and esp-idf-lib that are fixed today. The program with the bug runs as it is, and the chip puts the right value in the place of the wrong one. I predicted 17, 13 and 9.

<!-- products: written by page.py -->

| | Bugs | The place of the bug is right | Every setting as with the repaired driver | Every byte on the bus as well |
|---|---|---|---|---|
| New bugs, by the rule | 24 | **18 of 24** | **12** | 7 |
| The bugs I made it with, no exam | 20 | **19 of 20** | **13** | 9 |

Of the 12 new bugs whose settings are not all right:

- In 6 the repaired driver sends the byte to another register (`pcal6534`, `adp5585`, `lp5012`, `nx_mcp23x17`, `nx_tca64xx`, `esp_pca9557`). A value can be changed in the wire, and a byte cannot be sent somewhere else.
- In 6 another place is wrong as well, so one repair is not enough (`rx8130ce`, `max17055`, `bq274xx_energy`, `nx_mpu60x0`, `esp_pcf8563`, `esp_ccs811`).

In 1 of the 24 the device is left with the same values even without a repair, so PLACE and SETTINGS say nothing there (`bq27427`).

<!-- end of products -->

## What It Does Not Show

- Somebody has to know the place and the right value first. Here both came from the list of bugs.
- It is a repair of a symptom. The program still believes that it sent the old value.
- A device that counts its registers up by itself is not followed: a repair names the register that the message began with and the number of the byte after it. So the same place reached by another message is not repaired.
- A checksum over the changed byte would be wrong afterwards. SMBus with PEC needs more than this.
- The chip has to sit in the wire, and it needs its program loaded again after power was off.

## Run It

```bash
bash demos/live-repair/linux.sh 200                     # needs QEMU 9 or newer, about 2 minutes
python3 demos/live-repair/products.py new as6212        # one bug, after: bash demos/real-bugs/build.sh
python3 demos/live-repair/page.py --check
```

The workflow [`live-repair.yaml`](../../.github/workflows/live-repair.yaml) runs both.
