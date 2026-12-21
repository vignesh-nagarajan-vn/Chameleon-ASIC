# usb_ls

USB low-speed (1.5 Mbit/s) packet transmit, written only in firmware on
top of a lane. The lane does NRZI, bit stuffing, CRC16 and the
differential pair; the engine moves bytes and orders the end of packet.

- `usb_ls_tx.cham`: SYNC, PID, 1 to 256 data bytes, CRC16, EOP. Register
  values and the host word layout are in the program header.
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

Not done: sending handshake packets (ACK, NAK) needs a variant that skips
`crc emit`; a device-side USB stack (addresses, endpoints) would be host
firmware.
