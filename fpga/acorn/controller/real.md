# Rules for Bugs That Others Made, in Programs for Linux

Written before I looked at the history of any project below. They are programs and libraries that talk to I2C devices from Linux without a kernel driver of their own.

## Which Bugs

**The projects, in this order:** i2c-tools, smbus2, luma.core, luma.oled, and then Pimoroni's bme280-python, ltr559-python, bme680-python and as7262-python. I know i2c-tools and smbus2 from [the other runs](more.md). The rest are names I knew, and I have not read their histories.

**The candidates:** all commits on the main branch whose subject has the word "fix" (also fixes, fixed) and that change a source file of the program or library. Tests, examples, pages and build files do not count. From new to old.

**A candidate is taken** if all of this is true:

1. For one same command or call, the code before and the code after the fix put different bytes on the wire, to a device that answers. This is decided by running both against a model of the bus in Python or in C, not by reading alone.
2. Both versions run on the Raspberry Pi with what is installed there or comes with the project.
3. The device needs no more than the chip can play now: an EEPROM, or a device with registers.
4. The commit does not describe a security problem.

At most two from one project, and five in all. The first ones that fit are taken. Each candidate that was looked at and not taken is listed with its reason.

## What Counts

The same call runs twice on the board, with the code before the fix and with the code after it. The debugger is told the first byte that differs from the good run, as an address and a value. It is not told where the bug is.

| Result | Meaning |
| --- | --- |
| **On the stack** | A function that the fix changes is on the call stack at that byte |
| **Innermost** | The innermost function that belongs to the project, without its plain wrappers around `ioctl`, is one that the fix changes |
| **Repaired** | With the fix, the same breakpoint does not find the wrong byte |

If the wrong run sends fewer bytes than the good one, there is no wrong byte to stop at. Then the bug is counted as not shown.

**Expected:** three to five bugs in all. Each one that sends a wrong byte is stopped. The changed function is on the stack in at least two of three, and innermost in about half. The debugger does not find these bugs. Somebody has to know which byte is wrong.
