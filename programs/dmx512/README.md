# dmx512

DMX512-A (ANSI E1.11), controller and receiver, with break and mark after
break. Sealed list #13; decoder `dmx512` on `uart`.

Pins and configuration: one line, 1 = mark, to and from an RS-485 transceiver.
`dmx512_tx.cham` drives engine pin 0, `dmx512_rx.cham` reads engine input 0.
`DIV` 15.0 (0xF00) gives a tick of 1 us and the standard's 250 kbit/s. Shift
settings are the defaults, `PULL_BITS` 32.

Controller, host words: a header with the number of bytes in bits 15:0 (start
code included, 1 to 513), then the bytes, 4 per word, first byte in bits 7:0.
Start code 0 with slots 255 and 128 is the words `3`, `0x80FF00`. The program
sends a break of 176 us, a mark of 16 us and the slots without gaps. If the
host is late, the line waits at mark between two slots. Packets shorter than 23
bytes are followed by idle time, which keeps breaks 1204 us apart.

Receiver, host words, one per byte: bits 7:0 the byte, bit 8 a framing error,
bits 18:9 the slot number, 0 for the start code. A packet starts with a break
of 88 us and a mark of 8 us, or 4 us from equipment of before 1990. After a framing error the rest of the packet is
dropped. A break may begin inside a slot: that slot is reported with a framing
error, and the packet after the break is read.

Tested, in [test_dmx512_chip.py](../../test/test_dmx512_chip.py), at the real
rate. Controller: two packets queued together, 6 and 30 bytes, start codes 0
and 0x17, read by sigrok; the test also checks break, mark after break, break
to break time and every bit. Receiver: break 88 us with a mark of 8 us, bit
times of 3.92, 4.00 and 4.08 us, slots with and without a gap. Negative
control: the receiver ignores a low of 80 us and reports a stop bit at 0, and
sigrok reports a flipped stop bit and a break cut to 80 us in the
controller's waveform.

Recordings of a lighting desk and a USB adapter were played into the receiver
([recordings](../../docs/recordings.md)). The desk sends a mark of 4 us, the
length in the first DMX512 of 1986, and the receiver lost most of its packets
(FV-78, fixed, `cross_dmx512_rx_old_mark`).

ISA features used: timed waits, `JMP !osre` to refill between slots.

Limits: the receiver takes a mark of about 4 us or more after a break. Full
packets of 513 bytes run only in the recordings. The receiver takes a low
as a break from about 87 us and has no limit for a lost signal (1 s in the
standard). It reports every slot, so the host must read one word per 44 us.
There is no driver enable output, because a controller always drives the line.

Source: general knowledge of ANSI E1.11. The session that wrote the second test
([test_cross_dmx512_chip.py](../../test/test_cross_dmx512_chip.py)) opened the
standard and compared the times (tables 5 to 7).
