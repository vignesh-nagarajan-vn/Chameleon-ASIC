# usb_ls

USB low-speed (1.5 Mbit/s) packet transmit, written only in firmware on
top of a lane. The lane does NRZI, bit stuffing, CRC16 and the
differential pair; the engine moves bytes and orders the end of packet.

- `usb_ls_tx.cham`: SYNC, PID, 1 to 256 data bytes, CRC16, EOP. Register
  values and the host word layout are in the program header.
- `usb_ls_packets.cham` (ISA v1.4): every packet kind on one lane.
  Tokens and SOF end in a CRC5, data packets in a CRC16, handshakes in no
  CRC. The lane holds CRC16 in preset A and CRC5 in preset B, and the
  engine picks one per packet with `lane crc reset tx [preset b]`. Before
  v1.4 the host had to rewrite the lane's CRC registers between packets.
- `usb_ls_rx.cham`: lane 1 finds SYNC, recovers the clock with its DPLL,
  decodes NRZI, destuffs and checks the CRC16; the engine packs bytes into
  words and reports the byte count and `CRC_OK` at SE0.

The chip test `test/test_usb_chip.py` sends a DATA0 packet on `uo_out[1:0]`.
sigrok's `usb_signalling` decoder reads the pair, and the test checks the
decoded bytes, including the CRC, against a CRC16 written separately from
the lane.

`chip_usb_ls_rx` drives packets built in Python (no shared code with the
lane) into `ui_in[1:0]` from a sender 1% slow, and checks the bytes and that
`CRC_OK` is 1 for a good packet and 0 for a corrupted one.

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

Not done: a device-side USB stack (addresses, endpoints) is host firmware
(`demos/usb/`).
