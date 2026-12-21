# can

CAN 2.0A data frames (11-bit ID, 1 to 8 data bytes), transmit only.

Added after the RTL freeze, as part of the blind protocol challenge: the
chip has no CAN-specific hardware. Lane 0 is set up for CAN with registers
alone: CRC15 (poly 0x4599), stuffing after 5 identical bits, NRZ. The
engine program sends the header and data, asks the lane for the CRC, then
turns stuffing off for the fixed-form tail (delimiters, ACK slot, EOF).

The chip test `test/test_can_chip.py` sends a frame at 500 kbit/s on
`uo_out[0]`. sigrok's `can` decoder reads the ID, DLC and data, and the test
compares every bit on the line, stuff bits and CRC included, against a CAN
encoder written separately in Python.

Not done: receive, arbitration (the program does not watch the bus while
sending), extended IDs, remote frames.
