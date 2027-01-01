# sent

Receives SENT (SAE J2716), one wire from a sensor in a car. It measures the calibration pulse of each frame, so the sensor's tick can be 2.7 to 3.3 us. Engine only, 45 words. Written from the description in [the pool](../../pool.md), not from the standard.

- **Pins:** engine input 0 is the wire. The test uses engine 0 on `ui[0]`. The program drives no pin.
- **Settings:** `DIV` 0x100, `IN_RIGHT` 0, entry and wrap from the assembler.
- **Host words:** one RX word for each frame: the status in bits 31:28, the six data nibbles in 27:4 with the first one highest, the CRC in 3:0. No TX words.
- **CRC:** the host checks it. `crc` in the test does this: start with 5, shift in the 24 data bits and then four zero bits, and XOR with 0b11101 when a 1 leaves the 4 bits.
- **A bad frame:** a nibble that is not 12 to 27 ticks, or 200 us without an edge, drops the frame in silence. An interval of 120 us or more starts a new frame, wherever it comes.
- **A slow host:** the program never waits for it. The FIFO holds two frames. The next ones are lost, and `RX_OVERFLOW` in STATUS says so. A frame takes at least 0.41 ms.
- **Memory:** the program writes three of its own words (`divide`, `mark`, `half`), so the program memory does not read back as it was loaded. It sets each of them before it uses it, so a restart needs no new load.
- **Tested in simulation:** `test/test_sent_chip.py`, with a sensor written from the description. sigrok has no decoder for SENT.
- **Limits:** the low time of a pulse is not checked. There is no filter for spikes on the wire. A pause pulse was not tested as such, only a rest of the line between two frames.
