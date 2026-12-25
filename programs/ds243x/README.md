# Maxim DS2432 1-Wire EEPROM

Public draw #36, group (b). No new program words, the controller is
`programs/onewire_link/onewire_controller.cham`.

The host words are Match ROM and then Write Scratchpad (0x0F), Read Scratchpad (0xAA) and
Read Memory (0xF0). The host checks the inverted CRC16.

Source: Maxim DS2432 data sheet, known from general use. Not opened in this session.

Limits: controller role only. The commands with a secret (SHA-1) are not tested, the host
would compute the MAC. `programs/onewire_network/onewire_device.cham` answers one read
command of 9 bytes, too short for this device. Runs 15 times faster than life.
