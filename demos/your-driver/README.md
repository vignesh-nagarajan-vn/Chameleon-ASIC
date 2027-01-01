# Your Driver

Give me a C file that talks to an I2C device. It runs on a simulated microcontroller with the Chameleon chip in the wire, and for every byte on the wire you get the line that computed it.

```bash
bash demos/your-driver/run.sh                   # the example
bash demos/your-driver/run.sh mine.c --at 48 --regs "0F=33 01=80"
```

The second line says: my device has the address 0x48, its register 0x0F starts with 0x33, and its register 0x01 with 0x80. All other registers start with 0.

The first run builds the board and fetches one version of Zephyr's I2C driver. That takes some minutes, and every run after it less than one. On Ubuntu it needs `sudo apt install verilator g++ make git python3 python3-pyelftools gcc-riscv64-unknown-elf`.

## What Comes Out

[`example.c`](example.c) has a mistake: the fan runs too slowly. The value 0x4F goes out in `send`, and that line is fine.

```
0x4F written to register 0x30
    sent 0x4F at example.c:30, in send
    stored 0x4F at example.c:24, in prepare
    computed 0x4F at example.c:19, in duty
    from the first value of settings 0x28 at example.c:14, in settings
```

**You look for the wrong byte yourself.** The tool lists every byte that your program wrote, and does not know which one is wrong. Here 40% should be 0x66, which is 102 of 255, so you look at 0x4F. Line 19 divides by 128, and percent are parts of 100. [Who computed this byte?](../author/README.md) says how this works, and how often it is right.

## Your File

- It includes `bus.h` and has a function `void app(void)`. That is your `main`.
- It talks to the device with `i2c_put(device, register, data, n)` and `i2c_get(...)`, or with Zephyr's own functions such as `i2c_burst_read(&i2c0, ...)`. [`bus.h`](bus.h) has all of it.
- The device is 256 registers. `--at` is its address and `--regs` is what they have at the start, both hexadecimal. A register keeps what you write. Many drivers first read an identity number and give up if it is not right. So give that register its value from the data sheet: the example needs `FE=5D`. If your device has to do more than that, such as set a bit when it is ready, give it that value at the start.
- Several files are fine: name all of them.
- There is no operating system, no interrupt and no C library besides `memcpy`, `memset` and `memcmp`.

## Without Installing Anything

Make a fork of this repository. Put your file into it, open **Actions**, choose **your driver**, and press **Run workflow** with the path of the file. The result is on the page of the run, after about ten minutes. It runs in your fork, and nobody else sees or starts it unless your fork is public.

Here the workflow starts only when I press the button. No issue and no pull request of anybody starts it.

## Limits

- This is a simulation, not your board. For a real board you need the chip in the wire, and a recording from it. [That ran](../../docs/real-hardware.md) for the call stack only.
- I tried it on Ubuntu. On Windows, use WSL. I have not tried a Mac.
- The answer comes from a second run of the program on this computer. If that run does something else, for example because your program reads the time, the tool says so and gives no line for the bytes after it.
- The compiler does not optimize, unless you say so. With `--level -O2` it joins lines and adds steps about addresses, so a chain is longer and can end before the line you look for. A chain has at most eight steps, and it says when the way goes on.
- A step can be about where a value lies, and not about the value: an index, or the condition that chose between two values.
