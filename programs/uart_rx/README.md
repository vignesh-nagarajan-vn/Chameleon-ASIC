# uart_rx

Receives UART 8N1 data on engine input pin 0, least significant bit first,
and reports framing errors. Set `IN_BASE = 0`, `IN_RIGHT = 1`,
`AUTOPUSH = 1`, and `PUSH_BITS = 32`. Set `DIV` to `60e6 / (4 * 4 * baud)`
in 16.8 fixed point: each engine tick is one quarter of a bit.

Each RX FIFO word holds one frame: the data byte in bits 7:0, and bit 8 set
when the stop bit was low (a framing error). A correctly framed byte reads
back as the byte alone. After a framing error the receiver waits for the line
to go high before it looks for the next start bit, so a break (the line held
low) gives one word, `0x100`, however long it lasts.

The receiver samples each data bit near its center. It checks the stop bit a
quarter of a bit after the stop bit starts, so the next start bit is still
detected on the same tick as without the check. It does not check the start
bit again after detecting it. A full RX FIFO stalls the receiver and can lose
later frames, so the host must drain it in time. The host must leave the pin
as an input and start the engine before the first frame.

At a 60 MHz chip clock and the minimum divider of one slot, the nominal
maximum is 3.75 Mbaud. The chip tests run at 1 Mbaud with back-to-back bytes,
with a transmitter 1% fast, and with a bad stop bit and a 25-bit break that
sigrok's `uart` decoder also flags as invalid frames
([test_uart_rx_chip.py](../../test/test_uart_rx_chip.py)). The model tests
cover dividers from 1 to 4.9 slots, every start phase, and senders 1% fast
or slow. At 500 kbaud (a divider of 7.5) senders
from 2.5% slow to 2.5% fast worked at 160 phases of the start edge, with the
host reading in time. Other rates were not swept.

**Between whole dividers below 2 it takes less.** The ticks are whole slots, so
some are twice as long as others. At a divider of 1.086 a sender may be only
0.24% off, and from 2 to 4 at least 1.46%. That is
[proved](../../formal/timing/receivers.md) for any data, and the tests had
missed it: they used dividers where the limit is above 2%.

**Changed on 2026-12-21.** Before, the program did not check the stop bit:
a bad frame read back as an ordinary byte, and a break as one or more
`0x00` words. Now bit 8 flags a framing error and a break gives one `0x100`
word. A host that masked words with `0xFF` still reads good frames
unchanged, but would read a break as `0x00`; check bit 8 instead
(`chameleon.host.uart_rx_frame`).
