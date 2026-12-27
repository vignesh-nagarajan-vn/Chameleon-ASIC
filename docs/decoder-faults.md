# Faults in the Judge

Most of my protocols were judged by the decoders of [sigrok](https://sigrok.org), an open-source logic analyzer. They are the reason I can say that somebody else's software read the pins. When a decoder and my program disagreed, I opened the document of the part to see who was right. Sometimes it was my program. Section 9 of the [public draw](draw/README.md) lists those faults.

This page is about seven times when it was the decoder. Each fault is shown **without Chameleon**: a script builds the message from the document, writes it as a sigrok capture and runs the decoder on it.

**State on 2026-12-27: none of them is reported yet.** Nobody at sigrok has looked at this page or agreed with it. I read the list of open pull requests and found none for these seven. sigrok's bug tracker does not answer automated requests, so I have not searched it.

```bash
python3 scripts/decoder_faults.py                    # with pysigrok
python3 scripts/decoder_faults.py --cli sigrok-cli   # with the real tool
```

| Decoder | The message | What the document says | What the decoder does |
|---|---|---|---|
| `rfm12`, a radio chip | `A640`, set the frequency | F is the low 12 bits, 1600 ([RF12B guide V1.2](https://www.argentdata.com/files/RF12B_code.pdf), command 4, page 2) | Stops with `IndexError`. It reads a third byte of a two-byte command |
| | `CA81`, `CED4`, set the sync pattern | 2DD4h, because bit `sp` is 0 (commands 8 and 9, pages 4 and 5) | Stops with `NameError`. With that repaired, it would still take the two lengths the wrong way round |
| | `9810`, set the deviation | 30 kHz (command 12, page 6; the sample code on page 12 says it too) | Prints 15 kHz, one step too small |
| `nrf905`, a radio chip | `8275`, set the channel | Channel 117, 868.2 MHz ([nRF905 rev. 1.1](https://www.sparkfun.com/datasheets/IC/nRF905_rev1_1.pdf), table 8, page 17) | Stops with `TypeError` |
| `xfp`, an optical module | An alarm limit for AUX 1 | A 16-bit number at bytes 42 and 43 ([INF-8077i 4.5](https://members.snia.org/document/dl/26514), table 35, PDF page 97) | Stops with `TypeError` |
| | Laser current, 3000 steps | One step is 2 uA, so 6 mA (section 5.6, PDF page 88) | Prints 0.0 mA. It is 1,000 times too small |
| `amulet_ascii`, a display | `E1 '0' '3' '1' '0' 'E' '8'`, an answer | Word 3 is 10E8h ([Amulet user's guide](https://www.amulettechnologies.com/wp-content/uploads/2021/10/Users_Guide.pdf), printed example on PDF page 187) | Stops with `AttributeError` |
| | `E6 '7' '6' '0' '2' 'C' '9'`, an answer | The word is 02C9h (page 188) | Prints 0339h. Digits A to F are wrong |
| `mlx90614`, a thermometer | An SMBus word read | The second address has the read bit, and the sensor sends the data ([data sheet](https://www.sparkfun.com/datasheets/Sensors/Temperature/SEN-09570-datasheet-3901090614M005.pdf), figure 5, PDF page 16; SMBus 2.0, section 5.5.5) | Prints nothing |
| `avr_isp`, the programming port of AVR chips | `FF` in place of the vendor code | The first signature byte is 1Eh ([ATmega48 data sheet](https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-2545-8-bit-AVR-Microcontroller-ATmega48-88-168_Datasheet.pdf), section 32.3, page 368). A programmer with no chip connected reads FFh | Stops with `KeyError`, one line before its own warning for this case |
| `mxc6225xu`, a tilt sensor | `FB`, the X axis | -5, in 2's complement ([data sheet](https://hands.com/~lkcl/eoma/kde_tablet/MXC6225XU.pdf), page 9) | Prints 251 |
| | A write to register 04h | DETECTION, bit 7 powers the part down (pages 9 and 11) | Stops with `AttributeError`. It has this register at 03h |

## With sigrok's Own Captures

sigrok keeps recordings of real parts and the output it expects for them. I ran those with the original decoder and with a small patch, through the real `sigrok-cli` 0.7.2 and the decoders of commit `71f4514`, the newest one on 2026-12-27.

| Decoder | Recordings | With the patch |
|---|---|---|
| `nrf905` | 1 | The same output |
| `mlx90614` | 3 | The same output. This demo board really sends a write bit there, which is why the decoder was written that way. The patch takes both |
| `amulet_ascii` | 2 | One is the same. In the other, two "Unknown command" warnings become the address they are, 9Fh |
| `rfm12` | 1 | One line changes, from 75 to 90 kHz |
| `avr_isp` | 10 | The same output |
| `xfp` | 1 | The current alarm of a real Sumitomo module goes from 0.1 mA to 100 mA. The labels of the limits move by one byte, to the bytes they describe |

There is no recording of an `mxc6225xu`.

So the recordings of sigrok show two of the wrong values and one of the missing reads themselves. They only have none of the messages that stop a decoder.

## Smaller Ones

These are in section 9 of the [public draw](draw/README.md), and I have not prepared a report for them: `xy2_100`, `lfast`, `sipi`, `ltc26x7`, `ad79x0`, `usb_request`, `cc1101`, `atsha204a`, `jtag_ejtag`, `lm75`, `sdcard_spi` and `ltc242x`.

`lpc` was found by others before me. Three open pull requests repair it ([78](https://github.com/sigrokproject/libsigrokdecode/pull/78), [94](https://github.com/sigrokproject/libsigrokdecode/pull/94), [107](https://github.com/sigrokproject/libsigrokdecode/pull/107)). They see the same late START that I saw, and that is the one case in which somebody else confirms a fault on this list.

## What It Means for the Results

- **No score changes.** `mlx90614` and `lpc` stay failed in the public draw, although the document is on the program's side. The rule was that sigrok decides.
- **A pass against a decoder is not a pass against the standard.** The other six passed because their tests leave out the messages above. Section 9 of the draw page names them.
- One correction: until 2026-12-27 the draw page said that `xfp` prints the current ten times too small, and `programs/xfp/README.md` still says it. The factor is 1,000. That file belongs to a scored program, so it stays as it was when it was scored.
- The faults were found, and the patches written, by the AI sessions that built the rest ([log](ai-log.md)).
