Read the source as much and as long as you want. And you can watch the program run, on a simulated board with the same devices, where the same thing happens. A chip sits in the middle of the I2C bus and on the debug port, and GDB is connected to both.

    ./gdb.sh COMMANDS_FILE

runs one session: it loads the program, and then your GDB commands from the file, one per line. It prints what GDB said, and takes up to a few minutes. **You have at most 6 sessions.** A session ends after 20 minutes. No command may ask a question.

The registers of the I2C devices are memory for GDB. Register RR of the device with the address DD is at

    0xC0000000 + (0xDD << 16) + (0xRR << 8)

so register 0x07 of device 0x48 is `*(unsigned char *) 0xc0480700`. The last two digits count the bytes inside of one message: in a message that writes 3 bytes from register 0x10 on, they are at 0x..1000, 0x..1001 and 0x..1002, and not at 0x..1100.

Stop the bus:

- `watch *(unsigned char *) ADDRESS if CONDITION` stops at a byte that the program writes to this register, `rwatch` at one that it reads, `awatch` at both. The condition may use the same expression. At most three of them at once. `ignore 1 16` after it lets 16 such bytes pass and stops at the next one. The chip stops while the byte is on the wire, and the processor with it, so the call stack shows who sends it.
- `backtrace`, `frame function NAME`, `info locals`, `print X`, `x/8xb &X`, `tbreak FUNCTION`, `list FILE:LINE` work as usual. GDB knows only the thread that runs.
- `tbreak finished`, and then `continue`: the end of the program. Without a stop somewhere, `continue` waits until the session ends.

Look at the bus:

- `monitor here` names the byte on the wire, and `monitor trace` lists the last bytes of the bus.
- `monitor history 0xDDRR00` lists the bytes at register RR of device DD since the start.

Go back:

- `monitor record writes`, before the first `continue`, keeps the processor's state at every byte that the program writes. Then `watch ...` with `reverse-continue` goes back to the write before, and `backtrace` works there too. It is slow: up to a minute for each byte that the program writes before the stop, so it does not fit a long run.
- `monitor author`, while the chip holds a byte that the program writes, says which lines computed this byte: a chain from the wire backwards. `monitor author 0x38` follows only the bits that should have been others, if 0x38 is the right value. `monitor author register` follows the register number instead of the byte. It can say "I do not know".
