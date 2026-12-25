# A breakpoint on the Enter key

A USB keyboard types `rm -rf /data` at a Linux shell. Chameleon sits in the
keyboard's cable, and a stock GDB has a breakpoint on the Enter key:

```text
(gdb) rwatch *(char *) 0x28
(gdb) continue
Hardware read watchpoint 1: *(char *) 0x28
Value = 40 '('
(gdb) x/8xb $pc
0x100000c0:     0x00    0x00    0x28    0x00    0x00    0x00    0x00    0x00
(gdb) set var ((char *) $pc)[0] = 1
(gdb) set var ((char *) $pc)[2] = 6
(gdb) detach
```

`0x28` is the code of Enter. The whole command is on Linux's screen, and Enter
has left the keyboard. It has not reached Linux. GDB turns it into Ctrl and C,
and Linux shows this:

```text
linux: screen: # rm -rf /data^C
linux: screen: #
linux: /data holds: orders payroll users
```

The launcher plays it twice. In the first round GDB stays away, the chip is a
piece of cable, and the files are gone.

```
Linux in QEMU, its UHCI, HID and console drivers
    | usbredir
  USB host port (usbsim/hostctl.py)
    |
    +-- D+/D- --> Chameleon (RTL) -- D+/D- --> USB keyboard of a second QEMU
                      |  programs/usb_break
                  host SPI <-- bench.py, gdbstub.py <-- stock GDB
```

Run it:

```bash
bash demos/usb-break/run.sh
```

It needs the same tools as [the I2C demo](../breakpoints/README.md) and ends
with `run.sh: PASS` or `FAIL`. The files that get lost are in the guest's
memory. Nothing outside the guest is touched.

![Both cables around the stop: the keyboard's report with Enter is in the chip for 0.48 ms while Linux asks five times and gets NAK, then Linux gets Ctrl+C](../../docs/images/usb.svg)

## Why the stop is legal

A USB device that has nothing to say answers NAK, and the computer asks again a
few milliseconds later. A keyboard does it all day, whenever nobody types. The
chip gives the same answer while it holds the report. To Linux the user has not
pressed Enter yet.

The other side needs care. A device that hears nothing for 3 ms goes to sleep.
So the chip keeps the device's cable alive during the stop, and the judge
checks that it was never quiet for that long.

## The keyboard is not ours

It is `usb-kbd`, the keyboard that QEMU gives to virtual machines, in a second
QEMU. Nothing runs there: a BIOS of four bytes halts the processor. The bench
gives each packet from the chip to that machine's USB controller, as a driver
would, and presses the keys through QEMU's own control port. So the
descriptors, the answers and the reports come from code that has never heard of
the chip.

## GDB's view of a keyboard

| In GDB | On the cable |
|---|---|
| `rwatch` on `0x28` | Hold a report with Enter in its first key place. Other keys have [their codes](https://usb.org/document-library/hid-usage-tables-15). If another key is still down when Enter goes down, Enter comes in the second place and passes. `stepi` sees it |
| `$pc` | The report in the chip: `0x10000000` plus 8 for each report before it |
| `x/8xb $pc` | Its 8 bytes: modifier keys, a zero, six keys |
| Memory below `$pc` | The reports that have passed |
| `set var` at `$pc` | Change the report. One that has passed is refused |
| `stepi` | Let one report pass |
| `reverse-stepi`, `reverse-continue` | Go back through the reports, by one or to a watchpoint. The report on the cable stays held, and nothing in the past can be changed ([how it works](../breakpoints/README.md#who-wrote-this-value)) |
| `monitor here` | Which report this is |

## Who judges

- **Linux**: it still has its files, and its own screen shows `^C`. It also
  names the keyboard, not the chip, as the device at the end of the cable:
  `usb 0627:0001 'QEMU QEMU USB Keyboard' at 1.5 Mb/s, driver usbhid`.
- **GDB**: stock. It reports the watchpoint once.
- **sigrok** decodes both cables. The reports must differ in Enter and nowhere
  else, without a bad packet.

`judge.py` has the thirteen checks.

## Damaged packets

`faults.py` leaves out Linux and GDB and sends random traffic for a device with
two report endpoints. It damages packets in all four directions, changes the
breakpoints, holds reports, edits them, and runs other requests meanwhile. It
knows what each side must receive. Each seed also runs without damage, and with
spikes of 50 ns on the lines. The damage alone had hidden three faults
([FV-55 to FV-57](../../docs/firmware-verification.md)).

```bash
python3 demos/usb-break/faults.py demos/usb-break/build/obj/Vtt_um_vignesh_nagarajan_vn_chameleon 1 2 3
```

## What it does not prove

- **It is a simulation.** The chip is its RTL in Verilator on ideal wires.
- **What puts packets on the wires is ours.** Linux makes the requests, and QEMU's
  keyboard answers them. Sync, checksums, data toggles and repeats are added by
  `usbsim/hostctl.py` on one side and `qemukbd.py` on the other, and sigrok
  checks them. No real controller or keyboard was on the cable.
- In QEMU this keyboard is a full-speed device. Its packets have at most 8 bytes,
  as low speed wants, and the cable carries them at low speed.
- **Low speed only.** Many keyboards are full-speed devices, which the chip
  cannot follow.
- GDB's stop is short on the cable. The simulation only moves on while Linux
  polls, so seconds at the desk are a fraction of a millisecond there. A chip
  test holds a key for 3.6 ms of cable time.

## Files

| File | Does |
|---|---|
| `bench.py` | Joins the guest, the simulated chip, the keyboard and GDB |
| `cable.py`, `harness.cpp` | The chip between two cables |
| `qemukbd.py` | QEMU's keyboard on the end of one of them |
| `session.gdb` | What GDB is told |
| `judge.py` | The thirteen checks |
| `faults.py` | Random traffic with damaged packets, without damage, and with spikes |
| `run-local.sh` | `run.sh` with unpacked Ubuntu packages |
| [`../breakpoints/gdbstub.py`](../breakpoints/gdbstub.py) | The GDB remote protocol, shared by the three breakpoint demos |
| [`../usb/usbsim`](../usb) | The host port and usbredir, from the USB keyboard demo |
