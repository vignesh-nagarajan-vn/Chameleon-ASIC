# ax25

AX.25 packet radio transmitter, 1200 bit/s with Bell 202 tones, as used by APRS. One engine and a lane make the HDLC frame. A second engine makes the audio. Not on the sealed list. Judged by multimon-ng, not by sigrok.

**There is no radio.** The chip makes the audio signal, in simulation. It would need a filter, a transmitter and a licence behind it.

| Program | Does |
|---|---|
| `ax25_tx` | Opening flags, bit stuffing, CRC-16/X.25, closing flags, NRZI, transmitter key |
| `afsk_tone` | 1200 Hz while its input is 1, 2200 Hz while it is 0, as a sine |

## Pins

- **Line:** `line_p` of lane 0, on a bidirectional pin, so that `afsk_tone` reads it back on its input 0. The idle level is 1.
- **Transmitter key:** pin 0 of the engine with `ax25_tx`, 1 from the first flag to the end of the last one.
- **Tone:** pin 1 of the engine with `afsk_tone`. It is a pulse density signal at 1.15 Mbit/s. A resistor and a capacitor turn it into audio.

## Settings

- **Lane 0:** `LDIV` = 50000.0 (`0xC35000`) for 1200 bit/s. `LCFG5`: CRC width 16, stuffing after 5 ones. CRC polynomial 0x1021, init and final XOR 0xFFFF, all left-aligned.
- **`ax25_tx`:** `OUT_RIGHT` 1, `PULL_BITS` 32. Any `DIV` up to 1/40 of a bit. 1 us (`0xF00`) works.
- **`afsk_tone`:** `DIV` 1.0 (`0x100`). The tones depend on it.

## Host Words

For each frame:

1. A header: bits 15:0 the number of bytes, 31:16 the number of opening flags less one. 16 flags take 107 ms. A real transmitter may need more to start.
2. The bytes from the first address byte to the last information byte, 4 per word, first byte in bits 7:0. Without the check sequence.

If the next header is in the FIFO when a frame ends, the next frame follows in the same transmission. The host builds the addresses. `frame()` in [ax25_multimon.py](../../test/judges/ax25_multimon.py) does it, with the C bits of a version 2 command (AX.25 2.2, 6.1.2): bit 7 of the last address byte is 1 for the destination and 0 for the source.

ISA features used: `lane mode` between bits of one queue, `lane crc emit`, `ld` with an index, the ALU's carry through `mov pins, status`.

## How the Sine Works

Each turn of the loop is 52 clocks. It adds a step to a 16-bit phase, reads a sine table of 32 words, and adds the value to a sum. The carry of that sum is the output bit, so the pin is 1 as often as the sine is high. The steps, 68 and 125, give 1197 and 2200 Hz. The phase goes on when the bit changes.

## Tested in Simulation

- **multimon-ng** at the real rate ([ax25_multimon.py](../../test/judges/ax25_multimon.py)): four random frames, two in each transmission, and a fixed one. It must print the call signs and the text and mark a version 2 command, and it drops frames with a wrong check sequence. Controls: a wrong bit in the lane's polynomial, and one wrong word in the program that turns stuffing off.
- **Chip test** ([test_cross_ax25_chip.py](../../test/test_cross_ax25_chip.py)), the line 1000 times faster than 1200 bit/s: the fixed frame, bit by bit. Six random frames in one transmission, one all ones and one with a stuffed bit after its check sequence. A second transmission. The tone at its real rate: both frequencies, the shape and the phase where the bit changes. Two controls must fail.

## Limits

- Transmit only.
- 1200 bit/s is close to the slowest rate of a lane, 916 bit/s. 300 bit/s packet does not work.
- The host must bring a word every 27 ms. If one is late, the line stays at 1 in the middle of the frame, and receivers drop it.
- The chip does not listen before it sends. That is for the host.
- multimon-ng gets a clean signal. It was not tested with noise.

Source: [AX.25 2.2](https://www.ax25.net/AX25.2.2-Jul%2098-2.pdf), sections 3.1 to 3.12 (frame, stuffing, check sequence, addresses) and 6.1.2 (C bits). Opened and compared with the program and the tests on 2026-12-26. The program agrees with it. The example frames of the tests did not: both C bits were 0, which marks a version before 2.0. They are corrected. Bell's own document on the 202 modem was not opened. The tones, 1200 Hz for a 1 and 2200 Hz for a 0, agree with the [TI TCM3105 data sheet](https://www.rigpix.com/components/tcm3105.pdf).
