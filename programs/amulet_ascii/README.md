# amulet_ascii

Messages of the Amulet LCD controllers in their ASCII protocol. Public draw number 1, group b: a message format on UART.

- **Programs:** [uart_tx](../uart_tx) and [uart_rx](../uart_rx), unchanged. Only the host words are new.
- **Pins and settings:** those of the two programs. The test has TX on `uo_out[0]` and RX on `ui_in[0]`, 8 data bits, no parity.
- **Roles:** the host processor and the display.

| Message | Host words, one byte each |
|---|---|
| Set byte variable | `0xD5`, address as 2 hex digits, value as 2 hex digits |
| Set word variable | `0xD6`, address as 2 hex digits, value as 4 hex digits |
| Set string variable | `0xD7`, address as 2 hex digits, the characters, `0x00` |
| Reply | The same with the first byte plus `0x10` |

**Tested:** [test_amulet_ascii_chip.py](../../test/test_amulet_ascii_chip.py), all three messages and their replies in both roles, at 250 kbit/s. The negative control has a wrong digit in a reply and a flipped bit on the wire.

**Limits:**

- The reads (`0xD0` to `0xD4`) are not tested. The sigrok decoder ends such a command after its first byte, and it stops with an error at a reply `0xE0` or `0xE1`, because it calls a function that does not exist (`emit_add_bytes`).
- The decoder reads the digits A to F of a word reply wrong. The test compares those bytes itself.

**Document:** not open. The maker's page on the ASCII protocol was not reachable. Only a line in its forum confirms `0xD5` with an address in ASCII. The rest is general knowledge of the protocol, and the codes agree with the decoder's table.
