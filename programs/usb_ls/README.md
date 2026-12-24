# usb_ls

USB low-speed (1.5 Mbit/s) packet transmit, written only in firmware on
top of a lane. The lane does NRZI, bit stuffing, CRC16 and the
differential pair; the engine moves bytes and orders the end of packet.

- `usb_ls_tx.cham`: SYNC, PID, 1 to 256 data bytes, CRC16, EOP. Register
  values and the host word layout are below.
- `usb_ls_packets.cham` (ISA v1.4): every packet kind on one lane.
  Tokens and SOF end in a CRC5, data packets in a CRC16, handshakes in no
  CRC. The lane holds CRC16 in preset A and CRC5 in preset B, and the
  engine picks one per packet with `lane crc reset tx [preset b]`. Before
  v1.4 the host had to rewrite the lane's CRC registers between packets.
- `usb_ls_rx.cham`: lane 1 finds SYNC, recovers the clock with its DPLL,
  decodes NRZI, destuffs and checks the CRC16; the engine packs bytes into
  words and reports the byte count and `CRC_OK` at SE0.

## Setup

`line_p` is D- and `line_n` is D+, because a low-speed J is D- high. Engine
settings are the arguments of `host.cfg_words`; what is not listed is at its
default.

| | `usb_ls_tx` | `usb_ls_packets` | `usb_ls_rx` |
|---|---|---|---|
| Lane | 0 | 0 | 1 |
| Engine | `OUT_RIGHT` 1, `AUTOPULL` 1, `PULL_BITS` 32, any `DIV` | the same | `DIV` 0x100, `IN_RIGHT` 0, `AUTOPUSH` 1, `PUSH_BITS` 32 |
| Lane registers | `LDIV` 40.0, `CTRL` 0x610, preset A CRC-16 | the same, and preset B CRC-5 | `LDIV` 40.0, `CTRL` 0x610, preset A with residue 0x800D, `SYNC` `host.lane_sync(0x01, 8)` |

`host.lane_crc_preset` gives the CRC words: CRC-16 is poly 0x8005, init and
xorout 0xFFFF; CRC-5 is poly 0x05, init and xorout 0x1F.

**TX words.** Word 0 has SYNC (0x80) in 7:0 and the PID byte in 15:8. The rest
depends on the program:

- `usb_ls_tx`: 23:16 is the number of data bytes minus 1.
- `usb_ls_packets`: 17:16 is the kind. 0 is data, with the number of data bytes
  minus 1 in 25:18. 1 is a token or SOF, with the 11 bits after the PID in 28:18,
  bit 18 first (address, then endpoint). 2 is a handshake.

Data bytes follow, 4 per word, first byte in 7:0. A data packet has at least one
byte, so neither program can send the empty data packet of a status stage.

**RX words.** The bytes of a packet from the PID on, CRC included, 4 per word,
first byte highest. A last word with fewer bytes has them in the low bits. Then a
status word: 7:0 the number of bytes, 15:8 the lane status, so bit 15 is `CRC_OK`
and bit 14 `STUFF_ERR`. `CRC_OK` means nothing after a handshake or a token.
The RX FIFO holds two words. While it is full the program waits, and a packet
that starts then is lost.

**Limit: a data word can look like a status word (FV-11).** Nothing marks the
status word. DATA0 with the payload `55` gives `0xC3558080, 0x0000AB04`, and DATA0
with the payload `55 80 80 00 00 AB 04` begins with the same two words. A host can
do two things. It can check that the byte count in 7:0 matches the words received
since the last status word: with n words before it, the count is 4n - 3 to 4n. That
rejects most data words but not the one above. And it can wait until the bus is
quiet, so no more words come, and take the last word as the status word. A host that
knows the length to expect needs neither.

## Tests

The chip test `test/test_usb_chip.py` sends a DATA0 packet on `uo_out[1:0]`.
sigrok's `usb_signalling` decoder reads the pair, and the test checks the
decoded bytes, including the CRC, against a CRC16 written separately from
the lane.

`chip_usb_ls_rx` drives packets built in Python (no shared code with the
lane) into `ui_in[1:0]` from a sender 1% slow, and checks the bytes and that
`CRC_OK` is 1 for a good packet and 0 for a corrupted one.

`chip_indep_usb_ls_rx_skew` changes D- and D+ 15 to 205 ns apart, with SE0 or SE1 in
between. USB 2.0 allows up to 210 ns of SE0 there. The program takes SE0 for the end of
the packet only when it is still there 5 ticks (333 ns) later.

`chip_usb_ls_packets` sends SETUP (address 5, endpoint 0), DATA0 with a
GET_DESCRIPTOR request, ACK and IN (address 5, endpoint 1) from
`usb_ls_packets.cham`. sigrok's `usb_packet` decoder, stacked on
`usb_signalling`, checks both CRC5s and the CRC16 with its own code. The
check that must fail, `chip_usb_ls_packets_wrong_preset_b`, loads a wrong
init value into preset B only: both CRC5s decode as errors and the CRC16
stays good. `lockstep_lane_usb_packets` runs the same program against the
golden model every clock, received by `usb_ls_rx.cham` on lane 1.

The host feeds `usb_ls_packets.cham` one packet per SPI frame. Host SPI
moves a word in about 37 USB bit times, so a data packet longer than 8
bytes needs the next word before the host can write it; a longer packet
needs a faster host link or a program that reads the bytes from program
memory with `LD`.

The same limit holds for `usb_ls_tx`: with the host SPI of the tests 8 data bytes
arrive and 12 do not, although the program counts up to 256.

Not done: a device-side USB stack (addresses, endpoints) is host firmware
(`demos/usb/`).
