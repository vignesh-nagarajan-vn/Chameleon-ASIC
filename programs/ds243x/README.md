# Maxim DS2432 1-Wire EEPROM

Public draw #36, group (b). No new program words, the controller is
`programs/onewire_link/onewire_controller.cham`.

The host words are Match ROM and then Write Scratchpad (0x0F), Read Scratchpad (0xAA) and
Read Memory (0xF0). The host checks the inverted CRC16.

Source: [Maxim DS2432 data sheet,
abridged](https://www.fpga.agh.edu.pl/russek/sprzetowa/XS3E1600/DS2432.pdf), address
registers and transfer status, writing with verification. Opened and compared on
2026-12-25. Could not be opened: the full DS2432 data sheet (no reachable copy found).
The E/S byte, the forced zeros of the address and the inverted CRC16 agree with it. It
leaves out the family code and the codes of the memory commands. A search result quotes
Write Scratchpad as 0Fh.

Limits: controller role only. The commands with a secret (SHA-1) are not tested, the host
would compute the MAC. `programs/onewire_network/onewire_device.cham` answers one read
command of 9 bytes, too short for this device. Runs 15 times faster than life.
