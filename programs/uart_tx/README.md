# uart_tx

UART transmitter, 8N1, LSB first. This is the worked example of `docs/isa.md` section 6.

| Setting | Value |
|---|---|
| `DIV` | `60e6 / (4 * 2 * baud)` slots, 16.8 fixed point (one tick is half a bit) |
| `PULL_BITS` | 8 |
| `OUT_RIGHT` | 1 |
| `SIDE_BASE`, `OUT_BASE` | 0 (engine pin 0 is TX) |
| `SIDE_COUNT` | 1 (from `.side_set 1`) |

The host writes one byte per TX FIFO word. With no byte waiting, `pull block` stalls and the line idles high.

The first instruction, before `.wrap_target`, sets engine pin 0 as an output and drives it high, so TX works on a bidirectional pin too (isa.md section 6, ai-log V-12). It runs once; the loop wraps from `nop` back to `pull`.

Test: `tools/tests/test_uart_tx.py` runs the program on the golden model and decodes the pin as 8N1 at random baud rates, and checks the exact clock of every edge, including the start timing of ruling R11.

```sh
cd tools
python -m chameleon.sim ../programs/uart_tx/uart_tx.cham --clocks 2000 \
    --set div=0x400 --set pull_bits=8 --tx 0x55,0xA3 --vcd uart_tx.vcd
```
