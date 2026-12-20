# usb_ls

USB low-speed (1.5 Mbit/s) packet transmit, written only in firmware on
top of a lane. The lane does NRZI, bit stuffing, CRC16 and the
differential pair; the engine moves bytes and orders the end of packet.

- `usb_ls_tx.cham`: SYNC, PID, 1 to 256 data bytes, CRC16, EOP. Register
  values and the host word layout are in the program header.

The chip test `test/test_usb_chip.py` sends a DATA0 packet on `uo_out[1:0]`.
sigrok's `usb_signalling` decoder reads the pair, and the test checks the
decoded bytes, including the CRC, against a CRC16 written separately from
the lane.

Not done: receive, handshake packets without data, and packets without a
CRC. A handshake (ACK, NAK) needs a variant that skips `crc emit`.
