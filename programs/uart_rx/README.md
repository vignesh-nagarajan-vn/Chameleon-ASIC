# uart_rx

Receives UART 8N1 data on engine input pin 0, least significant bit first.
Set `IN_BASE = 0`, `IN_RIGHT = 1`, `AUTOPUSH = 1`, and `PUSH_BITS = 32`. Set `DIV` to
`60e6 / (4 * 4 * baud)` in 16.8 fixed point: each engine tick is one quarter of a
bit. Each RX FIFO word contains one byte in bits 7:0.

The receiver samples each data bit near its center. It assumes an idle-high
line and correctly framed data; it does not validate the start or stop bit or
report framing errors. A full RX FIFO stalls the receiver and can lose later
frames, so the host must drain it in time. The host must leave the pin as an
input and start the engine before the first frame.

Four ticks per bit reduce start-detection quantization compared with the
earlier two-tick loop. At a 60 MHz chip clock and the minimum divider of one
slot, the nominal maximum baud is 3.75 Mbaud. Tests include back-to-back bytes
with a transmitter period 1% shorter or longer than nominal; a complete baud
error tolerance has not been characterized.
