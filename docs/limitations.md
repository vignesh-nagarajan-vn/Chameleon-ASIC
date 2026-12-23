# Limitations

What Chameleon does not do, and what its checks do not show. The [write-up](writeup.md) has the ones that matter most. Each row of [evidence.md](evidence.md) also says what its check leaves open.

| Area | Limitation |
|---|---|
| Sealed list | Judged by sigrok's decoders. 21 of the 37 programs were written from general knowledge, without the standard at hand, and 6 from articles or search extracts. For 10 the standard or the maker's document was open. Also, most slow protocols were tested faster than their real rate. |
| Breakpoints on I2C | A controller that gives up when the clock is held for long, as SMBus allows after 25 ms, gives up at a breakpoint. Linux's bit-banging driver waits one second, then asks again. The change is lost, and that one read can return a wrong value, both without an error (`SCENE=patience` in [demos/breakpoints](../demos/breakpoints/README.md)). One controller on the bus, and no breakpoints on address bytes. Tested against our models of a sensor and an EEPROM, and against QEMU's monitor. |
| Breakpoints on a serial line | 8N1, one direction, up to 468,750 baud. A stop longer than 63 bytes needs flow control, or bytes are lost. Bytes can change, but none can be added or removed. A protocol that counts pauses, such as Modbus RTU, does not survive a stop. Tested between two UART models. |
| Breakpoints in a USB cable | Low speed only, so no full-speed keyboard. Reports can be held and changed, control transfers only pass. A report comes one poll later than on a direct cable. While one is held, the device's other report endpoints wait. A report that the device repeats after a lost ACK stops twice. The computer's suspend is not passed on. In the demo the keyboard is QEMU's and the host port is a model of this project. In the chip tests both are |
| Silicon | Nothing here has run on real hardware yet. The evidence is RTL, gate-level and SDF simulation; the demo-board self-test is ready for the day the chip arrives. |
| USB | Functional, not compliant: no analog behavior, suspend or remote wakeup. LED writes are accepted and discarded. |
| CAN | No error flags and no error counters: after an error the node stays silent, as an error-passive node does. No CAN FD. Clocks up to 0.6% apart work in arbitration; crystals are far closer. A short glitch on the idle bus right before a frame can cost that frame (FV-03). |
| 10BASE-T | Receive takes 8.3 ns of edge jitter; the standard asks for 13.5 ns. No address filter in the receiver. Not tried with a real transceiver. |
| Ping | Answers only: no fragments, no IP options, no ICMP errors. One answer waits at a time, so short requests right behind a long one can be lost. |
| PS/2 | Device to host only; a host inhibit is checked only before a frame. |
| SWD | No overrun detection; a missing reply is reported, not retried. |
| JTAG | The host builds every TAP sequence. |
| Lanes | Lane configuration is write-only; the host keeps its own copy. |
| FIFOs | 2 entries deep (D-20), so the host refills often at high rates. |
| Physical design | The IR drop is my own static estimate, because the SRAM's layout view blocks OpenROAD's report. No dynamic drop, and how the shuttle feeds the power stripes is assumed. |
| Verification | 24 of the 45 formal tasks are bounded: they say nothing past their depth. Most chip tests share authors with the programs they test. A second session tested every program written before the sealed list was opened again from the standards. All 37 sealed programs have a second test, mostly without the standard at hand. It found 15 faults, since fixed, so a few of that kind may be left. The breakpoint programs `i2c_break` and `uart_break` have no second reader yet. The one for USB has, and it found six more faults, since fixed. A second session is still the same kind of model, so a shared misreading is possible. |
