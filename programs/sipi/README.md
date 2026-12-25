# SIPI (Zipwire)

Public draw #24, group (b): messages on LFAST. No new program words, the programs are
`programs/lfast/lfast_tx.cham` and `programs/lfast/lfast_rx.cham`.

The host adds the 16-bit header (tag, command code, channel), address, data and
CRC-16 CCITT with start value 0xFFFF. The test runs write, read, trigger and JTAG ID
with their answers.

Source: Infineon TC27x user's manual, HSSL chapter, and NXP SIPI, known from general
use. Not opened in this session.

Limits: 5 Mbit/s as LFAST here. The 32-byte stream command is not tested: its LFAST
frame has 36 bytes, which `lfast_rx` can take.
