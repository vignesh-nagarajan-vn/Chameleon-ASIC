# 93Cx6 Microwire EEPROM

Public draw #48, group (b). No new program words.

| Role | Program |
| --- | --- |
| Controller | `programs/microwire/microwire_controller.cham` |
| Memory | `programs/microwire/microwire_eeprom.cham` |

Both are from the first round. In the test the chip is both sides of the four wires, at
1 MHz: a write while locked, EWEN, WRITE, ERASE, WRAL, READ and EWDS.

Source: [Microchip 93XX46 data sheet
DS20001749K](https://ww1.microchip.com/downloads/en/DeviceDoc/20001749K.pdf), table 1-2
and section 2. Opened and compared on 2026-12-25. The program and the test agree with
it.

Limits: the memory reads one word at a time, a second word in the same selection comes
out as 0. Only the 64 x 16 organization is tested.
