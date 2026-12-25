# Maxim DS28EA00 1-Wire thermometer

Public draw #11, group (b). No new program words.

| Role | Program |
| --- | --- |
| Controller | `programs/onewire_link/onewire_controller.cham` |
| Thermometer | `programs/onewire_network/onewire_device.cham`, family code 0x42 |

The host words are Match ROM, Convert T (0x44) with read slots until the device sends
ones, and Read Scratchpad (0xBE) with the CRC. In the device role the host of the chip
writes a new temperature and its CRC into memory.

Source: Maxim DS28EA00 data sheet, known from general use. Not opened in this session.

Limits: the chain and PIO functions (0x99, 0xF5, 0xA5) are not tested. The device role
answers Convert T with ones at once. Runs 15 times faster than life.
