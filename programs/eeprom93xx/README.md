# 93Cx6 Microwire EEPROM

Public draw #48, group (b). No new program words.

| Role | Program |
| --- | --- |
| Controller | `programs/microwire/microwire_controller.cham` |
| Memory | `programs/microwire/microwire_eeprom.cham` |

Both are from the first round. In the test the chip is both sides of the four wires, at
1 MHz: a write while locked, EWEN, WRITE, ERASE, WRAL, READ and EWDS.

Source: 93C46 data sheet, known from general use. Not opened in this session.

Limits: the memory reads one word at a time, a second word in the same selection comes
out as 0. Only the 64 x 16 organization is tested.
