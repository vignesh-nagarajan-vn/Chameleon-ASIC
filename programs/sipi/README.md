# SIPI (Zipwire)

Public draw #24, group (b): messages on LFAST. No new program words, the programs are
`programs/lfast/lfast_tx.cham` and `programs/lfast/lfast_rx.cham`.

The host adds the 16-bit header (tag, command code, channel), address, data and
CRC-16 CCITT with start value 0xFFFF. The test runs write, read, trigger and JTAG ID
with their answers.

Source: [Infineon TC3xx user's manual, part
2](https://www.infineon.com/assets/row/public/documents/10/44/infineon-aurix-tc3xx-part2-usermanual-en.pdf),
35.3.1.2, figures 358 to 361, tables 306 and 307. Opened and compared on 2026-12-25. The
test had an address in the answer to a read, as the decoder expects it. The manual has
only header, data and CRC. The test now sends what the manual says, and reads those
answers without the decoder.

Limits: 5 Mbit/s as LFAST here. The 32-byte stream command is not tested: its LFAST
frame has 36 bytes, which `lfast_rx` can take.
