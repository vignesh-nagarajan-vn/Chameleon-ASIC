# sdcard_sd

SD card bus in native SD mode, CMD line, host. Sealed list #16; decoder `sdcard_sd`.

Two engines and one lane share the work. `sd_clock` runs SCLK without a break
and sets flag F0 at each rising edge. `sd_host` starts the lane's bit clock
from that flag, so CMD changes in step with SCLK. The lane shifts CMD both
ways, appends the CRC7 of a command and checks the CRC7 of a response. Its bit
sampler follows the edges of the response, so the card's output delay does not
matter.

Pins and configuration:

| Item | Setting |
|---|---|
| CLK | `sd_clock` pin 0 (side-set), any output pin |
| CMD | lane 0 `line_p` with the lane's `oe`, on a bidirectional pin with a pull-up; also the lane's `rx_p` input |
| `sd_host` | engine 0, `DIV` 1.0, `OUT_RIGHT` 1, `IN_RIGHT` 0 |
| `sd_clock` | engine 1, `DIV` = d (a whole number). SCLK is 7.5 MHz / d |
| Lane 0 | `LDIV` 8 d clocks, CRC width 7, polynomial 0x09, residue 0x09 (after the end bit), sync pattern `10` |

The clock engine must own the slot after `sd_host`'s, as engines 0 and 1 do.
At 7.5 MHz another pair would move CMD away from the falling edge. To change the rate,
stop both engines, write `DIV` and `LDIV`, and start `sd_clock` and then
`sd_host`. `sd_host` gives the card 80 clocks before the first command.

Host words, two per command: the 32-bit argument, then `(0x40 | index) << 24 | kind`.
Kind 0 has no response (CMD0), 1 a 48-bit one (R1, R1b, R3, R6, R7), 2 a
136-bit one (R2). CMD8 is `0x000001AA, 0x48000001`.

Replies: the argument field of a short response, or the four words of an R2
register. Then one status word:

| Bits | Meaning |
|---|---|
| 0 | CRC7 and end bit correct. Always 0 for R3, which has no CRC |
| 1 | No response within the 64 clocks the standard allows. This word comes alone |
| 2 | No response expected |
| 14:9 | Command index in the response (63 for R2 and R3) |
| 15 | Transmission bit of the response, 0 from a card |

Tested: 395 kHz (card identification) and 7.5 MHz, in
[test_sdcard_sd_chip.py](../../test/test_sdcard_sd_chip.py). A card
model runs CMD0, CMD8,
ACMD41 twice, CMD2 and CMD3. At 7.5 MHz it takes random arguments and answers
after 2 to 64 clocks. The test checks the 74 start-up clocks, the 8 clocks
between a response and the next command, and that CMD never moves within one
clock (17 ns) of a rising SCLK edge. sigrok must read every token bit for bit. The
negative controls flip response bits (short, long, CRC and end bit), silence
the card, and flip a bit on the recorded line.

ISA features used: lane CRC with emit and residue, lane sync and DPLL, a flag
as a clock between two engines, `LD` and `ST` for the R2 buffer.

Limits: the CMD line only. Data blocks on DAT0 to DAT3 and the busy signal of
R1b are not handled. SCLK does not stop between commands. 7.5 MHz is the
fastest clock an engine can make this way; the standard allows 25 MHz.
CMD is push-pull at both rates.

Source: general knowledge of the SD Physical Layer Simplified Specification. It
was not opened in the session that wrote this. The sigrok decoder was read for
its channels, its output and the order of responses it expects. The test also checks
the published CMD0 and CMD8 frames (CRC bytes 0x95 and 0x87).
