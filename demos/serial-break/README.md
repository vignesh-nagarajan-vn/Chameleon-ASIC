# A breakpoint on a serial line

Two Linux machines share a serial line. A laptop types `rm -rf /data` to a
server. Chameleon sits in the wire, and a stock GDB has a breakpoint on it:

```text
(gdb) rwatch *(char *) 0x0a72 if ((char *) $pc)[1] == 'm'
(gdb) continue
Hardware read watchpoint 1: *(char *) 0x0a72
Value = 114 'r'
(gdb) x/s $pc
0x10000012:     "rm -rf /data\n"
(gdb) set var ((char *) $pc)[0] = 'l'
(gdb) set var ((char *) $pc)[1] = 's'
(gdb) set var ((char *) $pc)[5] = 'l'
(gdb) continue
```

The command has left the laptop and has not reached the server. It waits in
the chip, and GDB can read it and change it. The server runs `ls -rl /data`,
and the laptop gets a list of the files that it wanted to delete.

```text
laptop: typed rm -rf /data
laptop: screen: ls -rl /data
laptop: screen: -rw-r--r--    1 0        0                2 Dec 23 11:10 users
laptop: screen: -rw-r--r--    1 0        0                2 Dec 23 11:10 payroll
laptop: screen: -rw-r--r--    1 0        0                2 Dec 23 11:10 orders
server: the shell ended, /data holds: orders payroll users
```

The launcher plays it twice. In the first round GDB stays away, the chip is a
piece of wire, and the server loses its files.

```
laptop (Linux in QEMU)                                   server (Linux in QEMU)
  ttyS1                                                    ttyS1, a shell
    | bytes                                                  | bytes
  UART model, clock 1 % fast                               UART model, 1 % slow
    |                                                        |
    +-- line, RTS/CTS --> Chameleon (RTL) -- line, RTS/CTS --+
                              |  programs/uart_break
                          host SPI <-- bench.py, gdbstub.py <-- stock GDB
```

Run it:

```bash
bash demos/serial-break/run.sh
```

It needs the same tools as [the I2C demo](../breakpoints/README.md) and ends
with `run.sh: PASS` or `FAIL`. The files that get lost are in the memory of
the server guest. Nothing outside the two guests is touched.

## GDB's view of a serial line

| In GDB | On the wire |
|---|---|
| `$pc` | The place in the text: `0x10000000` plus the number of bytes that have passed |
| `x/s $pc` | What has left the sender and still waits in the chip, up to 63 bytes |
| Memory below `$pc` | What has passed already |
| `set var` at `$pc` or after it | Change what waits. What has passed is refused |
| `rwatch` on `0x72` | Stop before every `r` |
| `rwatch` on `0x0a72` | Stop before an `r` that follows a newline (`0x0a`) |
| `if ...` | GDB looks at the waiting text and lets the line go on if it does not like it |
| `stepi` | Let one byte pass |
| `reverse-stepi`, `reverse-continue` | Go back through all that A has sent, by a byte or to a watchpoint. The line stays stopped, and nothing there can be changed ([how it works](../breakpoints/README.md#who-wrote-this-value)) |
| `monitor here` | Where this is, and what A sent if GDB changed it |

The laptop first types `readlink -f /data`, which also starts with an r. The
chip stops there too. GDB sees that no m follows and continues without a word.

GDB can only look at letters that have arrived. After a stop the bench waits
until nothing new has come for 60 ms. Somebody who types one letter a second
would get past this condition. Then stop on the r alone, and use `stepi`.

## Why the stop is legal

A serial line may rest between two bytes for any time, so the server only sees
a slow typist. The laptop's UART sees its CTS line go up when the chip has
little room left, and waits. That is what the line is for.

## Who judges

- **The server**: its files are still there, and in the first round they are not.
- **The laptop**: it typed `rm` and sees the answer to `ls`.
- **GDB**: stock. It reports the watchpoint once, on the right command.
- **sigrok** decodes the recorded line on both sides of the chip. The two
  texts must differ in the three changed letters and nowhere else, without a
  bad frame.

`judge.py` has the twelve checks.

## What it does not prove

- **It is a simulation.** The chip is its RTL in Verilator on ideal wires. The
  two UARTs on the wire are models. QEMU hands them bytes; the timing, the
  flow control and the clock error happen between them and the chip.
- **It needs flow control for long stops.** Without RTS and CTS the chip can
  take 63 bytes while the line is stopped, and loses what comes after.
- It cannot stop a line with its own time limit, such as Modbus RTU.
- The number of bytes stays the same: letters can change, not appear.
- Only the direction from laptop to server has breakpoints. The other passes
  straight through the crossbar.

## Files

| File | Does |
|---|---|
| `bench.py` | Joins the guests, the simulated board and GDB |
| `session.gdb` | What GDB is told |
| `judge.py` | The twelve checks |
| `run-local.sh` | `run.sh` with unpacked Ubuntu packages |
| [`../breakpoints/harness.cpp`](../breakpoints/harness.cpp) | The board: the chip, the two UARTs, and the I2C bus of the other demo |
| [`../breakpoints/gdbstub.py`](../breakpoints/gdbstub.py) | The GDB remote protocol, shared by both demos |
