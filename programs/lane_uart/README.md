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

Limits: no framing-error check; the host does the framing on TX.
