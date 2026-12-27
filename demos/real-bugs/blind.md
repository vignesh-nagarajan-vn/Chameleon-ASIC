# Blind Readers: From the Symptom to the Line

**This test does not show that the wire helps.** Readers with the tool named the right line, and so did a reader that had only the source code and the symptom. For an AI, these nine bugs are easy enough to find by reading. We expected the control to miss some, and it missed none.

What the page does show: somebody who knows a symptom and the lines of the data sheet, but not the wrong byte, gets to it with the tool. And the tool can check a guess before anybody changes the driver. The steps are below.

**The readers were AI agents (Claude), and not people.** Each one got one bug, a folder with the text below, and a script that starts GDB. It did not get the list, the fix, or the page. It had at most five sessions with GDB. Each has one try, and every one that was started is in the table. The bugs are the first nine of [the list](list.md), in its order.

<!-- table: blind.py --write -->
| Bug | What the reader was told | Sessions | The line it named | Changed by the fix? | The control, by reading alone | Changed by the fix? |
|---|---|---|---|---|---|---|
| `mcp9600` | With a thermocouple of type K the temperatures are right. After the program sets the type to J, they are far off. | 1 | mcp9600.c:48 | **Yes** | mcp9600.c:48 | **Yes** |
| `pcal6524` | The program asks for an interrupt from pin 16, on the rising edge. The pin interrupts on both edges. | 3 | gpio_pca_series.c:1605 | **Yes** | gpio_pca_series.c:1605 | **Yes** |
| `max30210` | The program sets the alarm for a fast rise of the temperature to 0.5 degrees. The alarm goes off all the time. | 3 | max30210.c:333 | **Yes** | max30210.c:333 | **Yes** |
| `adxl367` | The program sets the upper threshold for activity to 1 g. The sensor reports activity all the time, even on the table. | 4 | adxl367.c:806 | **Yes** | adxl367.c:806 | **Yes** |
| `2smpb_02e` | The temperature is much noisier than the data sheet promises for an average of 16 samples, which the driver is meant to use. | 3 | 2smpb_02e.c:135 | **Yes** | 2smpb_02e.c:135 | **Yes** |
| `mmc56x3` | The program sets the bandwidth bit BW0 to 1, and later back to 0. The sensor stays with the setting for 1. The call in question is the second one. | 2 | mmc56x3.c:141 | **Yes** | mmc56x3.c:141 | **Yes** |
| `bmi270` | The program sets the threshold for motion to 0.2 g and turns the motion interrupt on. The interrupt comes at about half of this already. The call in question is the one that turns it on. | 4 | bmi270.h:114 | **Yes** | bmi270.h:114 | **Yes** |
| `bma4xx` | The program sets the bandwidth parameter of the accelerometer to 3, at 100 Hz. The filter behaves as with parameter 0. | 3 | bma4xx.c:193 | **Yes** | bma4xx.c:193 | **Yes** |
| `lsm9ds0_mfd` | The program sets the rate of the magnetometer to 50 Hz. New values come 100 times a second. | 2 | lsm9ds0_mfd.c:143 | **Yes** | lsm9ds0_mfd.c:143 | **Yes** |

With the tool, **9 of 9** named a line that the fix changes. By reading alone, **9 of 9**.
<!-- end of table -->

A script compares the answer with the lines that the fix changed ([`blind.py`](blind.py), [`blind.toml`](blind.toml)). "Yes" needs one of these very lines. The right function is not enough.

**The control** was one more agent of the same kind. It got the same nine symptoms and data sheet lines, and the source of each driver before the fix. It had no GDB, no simulation and no recording. It read all nine in one go, which took less than a minute. It could not try its answers.

**What went wrong for them.** In five sessions, each with another reader, GDB waited for a stop that never came, and the reader saw nothing until it ended the session. `run.py --gdb` now stops after ten minutes and shows what GDB said up to there. That came late: only the reader of `bmi270` had it, after its first session.

## The Steps

Three of the readers, with the commands they typed. They start without knowing which byte is wrong.

**`pcal6524`: "The program asks for an interrupt from pin 16, on the rising edge. The pin interrupts on both edges."**

1. The data sheet puts pin 16 into register `0x64`, the fifth byte of a message that starts at `0x60`. Stop there, whatever the value is: `awatch *(unsigned char *) 0xc0226004`.
2. The byte is `0x00`, where a rising edge needs `0x01`. `monitor history 0x226000` shows a `0x01` in the first byte of the same message. That is the place of pin 0. So the right value went to the wrong pin.
3. `backtrace` leads to `gpio_pca_series_pin_interrupt_configure_extended`. `info locals` there: the shift is 32, which is right for pin 16, and the six bytes are already wrong. So the fault is in this function, before the bus.
4. A second session lists the function, and a third asks for the type: `ptype PCA_INTERRUPT_RISING_EDGE`. It has 32 bits, and it is shifted by 32. On this processor that is a shift by 0.

**`adxl367`: "The program sets the upper threshold for activity to 1 g. The sensor reports activity all the time, even on the table."**

1. The threshold is in the registers `0x20` and `0x21`. One step is 0.25 mg, so 1 g is 4000 steps. Stop at the first access to `0x20`.
2. The call stack has four functions of the driver. Go up, and print the threshold in each one. In `adxl367_attr_set_thresh` it is 10 already. The value that came in from the program is right.
3. List that function: 1 g becomes 10 steps in its line 806.

**`bma4xx`: "The program sets the bandwidth parameter of the accelerometer to 3, at 100 Hz. The filter behaves as with parameter 0."**

This is a bug where no line of the call stack is in the fixed code.

1. Stop at register `0x40`. It gets `0x08`, and the data sheet asks for `0x38`: the three bits of the parameter are 0.
2. One call up, `print/x *cfg` shows 0x30 for the parameter, and not 3. It was shifted before it was stored, and is shifted again on its way out.
3. Is that the cause? A new session stops in front of the write, and changes the value in memory: `set var cfg->accel_bwp = 3`. Then it lets the program go on, and `monitor history 0x184000` shows 56, which is `0x38`, on the bus. So the code that sends is right, and the code that stores is wrong. Nothing was compiled for this.

So the way is the same in all three. The data sheet names the register, the breakpoint has no condition on the value, and then one goes up the call stack to the first frame where the numbers are still right.

## What This Does Not Show

- **What the wire adds.** See the control. The source, the symptom and the right lines of the data sheet were enough. A fair test needs bugs that reading does not show, or people in place of an AI. We have neither.
- **What a person does.** An AI reads fast and knows many drivers. It may also know a fix from its training, although the text told it not to use that.
- **A symptom as users write it.** The author of the symptoms knew the list. Each one names the setting that goes wrong, and the task has the lines of the data sheet for the right register.
- **A closed room.** The agents were told to stay in their folder. Nothing forced them to. Each was asked to report what else it saw. Four looked at the script or at the list of processes when a session hung. Two saw a folder named `before` in a path that GDB printed, which says that the driver has a fix, and not where. None reported anything that points to a line.

## The Text They Got

`python3 demos/real-bugs/blind.py FOLDER` writes the folders again. `BASE`, `SYMPTOM` and `SHEET` come from [`blind.toml`](blind.toml).

````text
# The tool

A sensor driver of the operating system Zephyr runs on a simulated microcontroller. A small program calls it (function `call`). A chip sits in the middle of the I2C bus and on the debug port, and GDB is connected to both.

    ./gdb.sh COMMANDS_FILE

runs one fresh session: it loads the program, and then runs your GDB commands from the file, one per line. It takes about a minute and prints what GDB said. You have at most 5 sessions. No commands in the file may ask questions.

The registers of the I2C device are memory for GDB: `*(unsigned char *) 0xBASE` is register 0x00 of this device, the next register is at +0x100. The last two digits count the bytes inside of one message: in a message that writes 3 bytes from register 0x10 on, they are at 0x..1000, 0x..1001 and 0x..1002.

- `tbreak call`, `continue`: run until the program makes the call in question.
- `awatch *(unsigned char *) ADDRESS if CONDITION`: stop the bus, and with it the processor, at a byte that is written to or read from that register. The condition may use the same expression. At most three of them. The stop comes while the byte is on the wire, so the call stack shows who is sending it.
- `backtrace`, `frame function NAME`, `info locals`, `print X`, `list FUNCTION`, `list FILE:LINE`, `info scope`, `info line` work as usual. `set listsize 60` shows more lines.
- `monitor here` names the byte on the wire. `monitor trace` lists the last bytes of the bus.
- `monitor history 0xDDRR00` lists the bytes at register RR of device DD.
- `tbreak finished`: the end of the program.

# Your task

SYMPTOM

What the data sheet says:

SHEET

Find the place in the driver that has to be changed. Use only this tool: no other files of this computer, no search in the web, and not what you remember of the history of this driver. End your answer with exactly one line of the form

    ANSWER path/of/the/file.c:LINE

for the one line that you would change, as GDB counts lines, and one sentence before it on what is wrong there.
````
