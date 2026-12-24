# Second judges from outside

The sealed protocols were judged by sigrok's decoders. For eight of them a second
judge read the chip's signal: software that other people wrote for real
devices. Every result here is a simulation. Nothing was connected to a real
receiver, lamp or radio.

Each row has one command. The judges come from Ubuntu 24.04 packages or PyPI,
so the chip tests in CI do not need them, and CI does not run them.

| Protocol | Judge | Who wrote it | Direction | Rate | Messages | Controls | Command, from `test/judges/` |
|---|---|---|---|---|---|---|---|
| [ir_nec](../programs/ir_nec/README.md), [ir_rc5](../programs/ir_rc5/README.md), [ir_rc6](../programs/ir_rc6/README.md), [ir_sirc](../programs/ir_sirc/README.md) | The infrared decoders of Linux 6.8.0-163, and `ir-ctl` 1.26.1 for the way back | Linux kernel and v4l-utils developers | both | real | 20 sent, 20 received | 12 | `ir_kernel.py` |
| [modbus](../programs/modbus/README.md) | pymodbus 3.17.0, client and server | The pymodbus project | both | real, 19200 bit/s | 10 exchanges as server, 10 as client | 6 | `modbus_pymodbus.py` |
| [dali](../programs/dali/README.md) | python-dali 0.16, control device and gears | The python-dali project | both | real, and 32 times faster for the address search | 640 commands | 2 | `dali_python.py` |
| [rc_encode](../programs/rc_encode/README.md) | rtl_433 23.11, decoder 30 | The rtl_433 project | sent by the chip | real | 5 codes, 4 words each | 2 | `rc_rtl433.py` |
| [morse](../programs/morse/README.md) | multimon-ng 1.3.0 | The multimon-ng project | sent by the chip | chip 100 times faster, recording stretched 100 times | all 36 letters and figures | 2 | `morse_multimon.py` |
| [pocsag](../programs/pocsag/README.md) | multimon-ng 1.3.0 | The multimon-ng project | sent by the chip | real, 1200 and 2400 bit/s | 6 pages | 2 | `pocsag_multimon.py` |
| [ax25](../programs/ax25/README.md) | multimon-ng 1.3.0 | The multimon-ng project | sent by the chip | real, 1200 bit/s | 5 frames | 2 | `ax25_multimon.py` |
| [ook_sensor](../programs/ook_sensor/README.md) | rtl_433 23.11, all default decoders | The rtl_433 project | sent by the chip | real | 2 readings of each of 2 sensors | 4 | `weather_rtl433.py` |

The last three are new protocols, `pocsag`, `ax25` and `ook_sensor`. sigrok's
decoders were not used for them, so rtl_433 and multimon-ng are their first
judges from outside, not the second.

At the nominal times no judge refused or misread a message of a chip program.
The random messages come from a fixed seed. `SEED=2` in front of a command picks others.

## What each run does

**Infrared.** The chip sends in Verilator. The pulses of its pin go into a
Linux guest in QEMU, through `ir-ctl --send` and the kernel's `rc-loopback`
driver. The kernel names the protocol and the scancode. In the same guest
`ir-ctl` makes pulses for random scancodes, and the chip must receive them.
Controls: a frame with a wrong mark or a missing edge and a program with one
wrong word must not give the scancode; the chip must not read a damaged frame as
the original.

**Modbus.** pymodbus talks over a pseudo-terminal. A bridge turns its bytes
into 8E1 characters on the chip's pin and back. As server, the chip answers
reads, writes and a request for an address that does not exist. As client, it
writes registers of pymodbus's server and reads all 40 back. Controls: a
flipped bit in each direction, a wrong CRC, and a sender with a wrong CRC
polynomial.

**DALI.** python-dali has the search that gives each lamp an address, and
simulated control gear with memory for addresses, groups and levels. In one run
the chip is the control device and two of those gears are on its bus. In the
other the chip is a gear, one of python-dali's gears is its host software, and
the rest is python-dali. The same search also runs inside python-dali without
wires: all 304 commands and answers must be equal. In each search both gears say yes at once two times, and
their pulses overlap on the wire. The search runs 32 times faster than the
standard, groups and levels at 1200 bit/s.
Controls: a frame and an answer that are one bit too short.

**RC codes, Morse, POCSAG, AX.25, weather sensors.** The pulses of the pin go to the
judge as a radio receiver would give them. There is no radio: the pin is the
signal that would key a transmitter. Controls: a damaged pulse, and a program or
table with one wrong word.

## More tolerant than sigrok?

`test/judges/tolerance.py` makes one recorded message faster and slower, all
its times by the same factor, and asks both judges. The table has the range in
which each still reads the message. The steps are 0.02 near 1 and up to 0.1
further out. This was measured on one message.

| Protocol | Judge | Judge reads from | sigrok reads from | Stricter |
|---|---|---|---|---|
| ir_nec | Linux kernel | 0.88 to 1.12 | 0.92 to 1.06 | sigrok |
| ir_rc5 | Linux kernel | 0.80 to 1.20 | 0.80 to 1.25 | about equal |
| ir_rc6 | Linux kernel | 0.85 to 1.15 | 0.92 to 1.08 | sigrok |
| ir_sirc | Linux kernel | 0.94 to 1.12 | 0.75 to 1.25 | Linux kernel |
| rc_encode | rtl_433 | 0.88 to 1.15 | 0.50 to 1.50 | rtl_433 |
| morse | multimon-ng | 0.55 to 1.50 | 0.80 to 1.20 | sigrok |

0.50 and 1.50 are the ends of the test, not of the judge. sigrok's `rc_encode`
only compares the pulses of a digit with each other, and multimon-ng learns the
speed of Morse code from the first letters.

A tolerant judge says less about the times on the wire. The chip tests measure
those against the documents, so these judges add a second opinion on the
meaning of the bits, not on the timing. python-dali and pymodbus do not see
times at all. The bridge code in `test/judges/` makes and checks them.

## What disagreed

Two findings, both in programs of the chip. Both are fixed now
([firmware-verification.md](firmware-verification.md)). The text describes the
programs as they were. The judges ran before the fixes, the chip tests also after them.

**FV-52, `modbus` answers too early.** Modbus frames need 3.5 character times of
silence between them ("Modbus over serial line" guide, RTU transmission mode).
`modbus_rx` hands over a request after about 3.3, and a host that answers at
once starts its reply at 3.46 at 19200 bit/s. pymodbus does not complain,
because it gets bytes without times. The bridge measured it.
[test_cross_modbus_reply_chip.py](../test/test_cross_modbus_reply_chip.py)
shows it.

**FV-53, `dali_controller` takes some overlapping answers for a clean yes.** Two
gears that both answer 0xFF, the second one 1.1 to 1.6 half bits later, give
0xFF. The README promises 0x200, because the second gear breaks the stop time
of the first. The program looks at the line again only 1.6 half bits after the
last bit. A sweep in steps of 0.1 from 0 to 3 half bits gave 0xFF at 0 to 0.6
and at 1.1 to 1.6. Two pairs of different answers gave 0x200 at every step. In
python-dali's search a yes and an invalid answer count the same, except at its
last step. There the difference shows that two gears have the same random
address. [test_cross_dali_overlap_chip.py](../test/test_cross_dali_overlap_chip.py)
shows it.

Three other failures on the way were faults of the judge scripts, and are
corrected: a sub-address in the wrong bits of a SIRC word, too short a silence
before the first RC-5 frame, and a pseudo-terminal opened with a parity that
Linux does not support there.

## What it does not show

- No judge here is a physical device.
- The kernel's decoders, rtl_433 and multimon-ng are receivers. They accept
  signals that a strict reading of the standard refuses.
- rc_encode and morse were judged as senders only.
- Each judge can share a wrong reading of a standard with sigrok.
- LIN has no second judge. No package on PyPI was found that makes or checks LIN
  frames: `lin` is a library for polyhedra, and `ldfparser` reads description
  files but has no protected ID or checksum.
