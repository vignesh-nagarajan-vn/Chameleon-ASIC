# ev1527

Receives the 24 bits of an EV1527 remote control for a door, from the output of a radio receiver. Engine only. The program has 46 words.

I worked from the description in [pool.md](../../pool.md), not from a data sheet.

- **Pins:** engine input 0 is the receiver's output, high while the carrier is on. The test uses engine 1 and `ui_in[0]`, which is the map after reset.
- **Settings:** `DIV` 0xF00 (one tick is 1 us), `IN_RIGHT` 0, `PUSH_BITS` 32.
- **Host words:** one RX word for each frame. The first bit on the wire is bit 23, so the address is in 23:4 and the keys are in 3:0. No TX words.
- **Any unit from 200 to 450 us:** the program measures the low time of 31 T after the sync pulse. A sixteenth of it is the limit between short and long in this frame.
- **What counts as a frame:** a low time of 5.6 to 16 ms, and then 24 bits, each with one short and one long half. Anything else gives no word, and the program looks for the next sync.
- **When the word comes:** if the last bit is 1, at its falling edge. If it is 0, at the next sync pulse, or after 16 ms of silence. Until then that 0 could be the sync pulse of the next frame.
- **Tested in simulation:** `test/test_ev1527_chip.py`, with a remote written from the description and sigrok's `rc_encode` decoder on the wire. `python3 test/test_ev1527_chip.py` plays frames at their real times.

Limits:

- A held key gives the same word again for each frame. The host has to drop the repeats.
- The FIFO holds two words. While it is full, new words are lost and the old ones stay.
- If the last bit is 0 and noise follows the last frame within 16 ms, that frame is lost. The ones before it are not.
- A spike on the wire of 2 us or more can spoil a frame.
- The first frame after the start is lost if the engine starts in the middle of its sync.
