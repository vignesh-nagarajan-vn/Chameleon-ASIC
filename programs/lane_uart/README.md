# lane_uart

UART 8N1 with the bit timing done by a lane instead of by engine ticks.

- `lane_uart_tx.cham`: engine with lane 0. The host frames each byte as
  `(1 << 9) | (byte << 1)`; the engine queues 10 bits per word.
- `lane_uart_rx.cham`: engine with lane 1. The lane's sync matcher finds
  the start bit, the DPLL samples mid-bit, and the engine pushes each byte.

Because the lane runs every clock, the bit rate is set by `LDIV` alone and
the engines can run at any `DIV`. The chip test `test/test_lane_chip.py`
sends bytes from lane 0 out of `uo_out[0]`, wires that pin back to
`ui_in[0]` and receives them in lane 1, and the sigrok decoder reads the line.

Setup: `LDIV` of both lanes is `60e6 / baud`; no other lane register is needed on
lane 0. Lane 1 needs its sync word, a 1 and then the start bit:
`host.lane_sync(0b10, 2)`. The receive engine needs `AUTOPUSH = 1`,
`PUSH_BITS = 8` and `IN_RIGHT = 0`, which puts the byte in bits 7:0. Start it at
least one bit before the first start bit.

Limits: no framing-error check; the host does the framing on TX.

**What the host has to do, and by when.** Read every byte within 20 bit times after it
came: 174 us at 115200 bit/s, 20 us at 1 Mbit/s. If two bytes wait in the FIFO and a
third is complete, the lane does not look for the next start bit until one has been
read. Bytes are then lost, and the program can start again in the middle of a byte and
give wrong ones. Nothing tells the host: `RX_OVERFLOW` stays 0. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
