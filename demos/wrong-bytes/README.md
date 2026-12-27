# Wrong Bytes for Real Drivers

Eight sensor drivers from Zephyr, unchanged, run on a simulated microcontroller. The chip sits in the middle of the I2C bus. In each run it changes one byte that the sensor sends. The question is what the driver does with it.

```bash
bash demos/wrong-bytes/run.sh --short     # the first reading, one value for each byte, 5 minutes
bash demos/wrong-bytes/run.sh             # everything, over an hour on 4 cores
```

Everything here is simulation. The sensors are models. They stay correct all the time: only the byte on the wire changes.

## The Result

| Driver | Bytes sent | Runs on the chip | Error | Right values | Wrong once | Stays wrong | Wrong setting left | Hangs | Hangs if the byte stays wrong |
|---|---|---|---|---|---|---|---|---|---|
| ina219 | 42 | 274 |  | 29% | 60% | 6% | 5% |  | 10% |
| th02 | 24 | 143 |  | 38% | 62% |  |  |  | 25% |
| ens210 | 22 | 155 | 9% | 88% | <1% |  | 2% |  |  |
| ens210-single | 28 | 190 | 8% | 90% | 2% |  |  |  | 16% |
| bmp180 | 50 | 369 | 8% | 23% | 30% | 39% |  |  |  |
| dht20 | 22 | 150 | 7% | 25% | 68% |  |  |  |  |
| dht20-crc | 22 | 151 | 95% | 5% |  |  |  |  |  |
| max17262 | 86 | 579 |  | 18% | 77% | 1% | 5% |  | 2% |
| pmsa003i | 96 | 635 | 100% |  |  |  |  |  |  |
| bq27z746 | 30 | 203 |  | 10% | 90% |  |  |  |  |

- **Error**: the driver returns an error.
- **Right values**: the byte did not matter, or the driver read again.
- **Wrong once**: a wrong value and no error, in the reading that held the byte.
- **Stays wrong**: later readings are wrong too, although every byte is right again.
- **Wrong setting left**: right values so far, but the driver has written a wrong setting into the sensor.
- **Hangs**: the driver never comes back. The last column is for a byte that is wrong at every read, as with a stuck sensor.

The shares are over all 255 other values of every byte, from the replay on this computer. The 2,849 runs on the chip are a sample of them. Every run that is compared ends the same way: the same result, the same settings and the same bytes sent. Of a run that hangs, only the hang is compared. [results.md](results.md) has every line of driver code behind the numbers.

## What Counts Against a Driver, and What Does Not

**A wrong reading alone is not a bug.** The INA219, the MAX17262, the TH02 and the registers of the BQ27Z746 send no checksum for a reading. No driver can notice. Those rows show what the device leaves open.

These cases are different, because the driver had something to compare with:

| Driver | One wrong byte does this | The driver could have known because |
|---|---|---|
| `ina219` | **Current and power read 0 from then on, without an error.** Each reading takes the settings from the sensor, changes two bits and writes them back. If bit 15 arrives as 1, the driver writes a reset, which is [the same as switching the sensor off and on](https://www.ti.com/lit/ds/symlink/ina219.pdf), and the calibration is gone. Other bits change the range or the resolution for good | It wrote the settings itself at the start |
| `bmp180` | All later values are wrong. The table of 22 calibration bytes is read once, at the start | Only for 0x0000 and 0xFFFF: the [data sheet](https://cdn-shop.adafruit.com/datasheets/BST-BMP180-DS000-09.pdf), section 3.4, says that no word has these values, so that the transfer can be checked. The driver does not check. Other values cannot be noticed |
| `max17262` | The whole set-up is skipped, without an error. One bit says whether the gauge has lost its power | Only by reading twice, or by reading a register that the set-up writes |
| `dht20` | A wrong value, although the sensor sends a CRC | It is an option, `CONFIG_DHT20_CRC`, and it is off by default. With it no wrong value is left |
| `ens210`, single shot | A wrong value in 2% of the runs. Most are a false "ready": the driver then takes the reading before the new one | The old reading has a right CRC, so only by looking at the status again |

Four drivers wait for the sensor in a loop with no limit: `ina219`, `th02`, `max17262` (twice) and `ens210` in single-shot mode. One wrong byte never hangs them, since the next question gets the right answer. A sensor that never says "ready" does.

`pmsa003i` is the good example. Its frame has a checksum over everything, the driver checks it, and all 24,480 changes give an error. `ens210` in continuous mode is close: it reads again. 12 of 5,610 changes slip through, all of them the pattern 0x89 that a CRC of 7 bits cannot see.

**Is this in Zephyr today?** The eight drivers were compared with Zephyr's `main` at `9bec3165f1d2e995dc96b8e9bfa4b9487684c643` (26 December 2026). Nothing named here has changed since v4.5.1. No one at Zephyr has been contacted.

## Found on the Way: a Wrong Current With No Wrong Byte

`max17262.c` turns the current into nanoamperes in a signed 32-bit number. From 2,147.5 mA on, that number is too small:

| Current in the battery | The driver gives |
|---|---|
| -2,147.3 mA | -2,147.3 mA |
| -2,147.5 mA | **+2,147.5 mA** |
| -3,000.0 mA | **+1,295.0 mA** |

The register itself goes to 5.12 A, and the part is [sold for pulses up to 3.1 A](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX17262.pdf). So a correct sensor on a clean bus can show a battery that charges while it is being drained. `python3 beside.py` repeats it without the chip. A tool of the compiler noticed the overflow during the runs above.

## How a Run Works

1. The bench is the one of [wire-to-code](../wire-to-code/README.md): a RISC-V microcontroller (Hazard3), Zephyr's I2C driver on two pins, and the chip's RTL with `i2c_break` between the microcontroller and the sensor.
2. The program starts the driver and takes three readings.
3. A breakpoint sits on one byte: this sensor, this register, this position. The chip holds the bus there. The host puts another byte in, and lets go.
4. The run ends when the program is done, or after four times the usual time.
5. The values, the return codes, the settings in the sensor and the memory are compared with a run without a change.

For each byte the values are 0x00, 0xFF, one flipped bit and three random ones, once. The first three also run with the byte wrong at every read.

**The replay.** The same drivers also run on this computer, without the chip, with all 255 other values. That takes minutes, and the compiler's checks for memory and arithmetic are on. It is also the second judge: each run on the chip has to end like its twin.

**Which line?** [where.py](where.py) holds the bus at each byte and asks GDB for the call stack over JTAG. So every row of [results.md](results.md) names the line of the driver that asked for the byte.

## The Controls

`judge.py` fails if one of these breaks:

- Without a change, every driver gives the values that the sensor model measures.
- Every byte of every driver is changed at least once on the chip, and the chip's own record shows the new byte.
- Each run on the chip ends like the same run in the replay: the same values, codes, settings and number of bytes.
- **Two planted mistakes are found** ([planted](planted/README.md)). A `pmsa003i` that skips its checksum must give wrong values on the chip. One that believes the length in the frame must read outside its buffer in the replay. The real `pmsa003i` must do neither.

## Which Drivers, and Why

[drivers.md](drivers.md) has the list and was committed before the first run. All eight were built, all eight give right values without a change, and none was dropped. I had read them before picking, and looked for loops, tables and checksums. So the list leans to drivers where a wrong byte matters. **It says nothing about how common this is in Zephyr.**

## Limits

- **How likely is a wrong byte?** Not measured. I2C has no check of its own, so noise, a weak pull-up or a second device can cause one. This shows what happens then, not how often.
- **The sensor models have one author, who had read the drivers first and had no data sheet at hand.** The network of the machine did not reach the makers' sites. A web search confirmed the facts behind the findings: the reset bit and the zero current of the INA219, the calibration rule of the BMP180, and the range of the MAX17262. The other details, such as when a "ready" bit clears, come from general knowledge. A mistake shared by model and driver would not show.
- **Waiting times are 1,000 times shorter** than in the drivers, so that a run takes seconds. A model says "busy" once and then "ready". Nothing here depends on real waiting times, and nothing is said about them.
- **The rest of Zephyr is a thin copy.** `shim/` has the few headers that the drivers need, with one thread and no power management. The drivers and the I2C code are the original files.
- Of `bq27z746` only the numbers are read, not the blocks of text.
- Only bytes from the sensor change. Bytes to the sensor and refused bytes do not.

## Licence

The drivers are Zephyr's, Apache-2.0, at v4.5.1 (`4e66dbffab0d56bca34990519c5d1cdcc98dcf36`). `build.sh` fetches them and their licence. They are not in this repository.
