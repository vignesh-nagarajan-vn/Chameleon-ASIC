# can

Classical CAN 2.0B on hardware that knows nothing of CAN. All of it was
written after the first RTL freeze. A lane is set up with registers alone:
CRC15 (poly 0x4599), stuffing after 5 identical bits, NRZ.

| Program | Words | What it does |
|---|---|---|
| `can_tx.cham` | 13 | Sends standard data frames on a line with no other sender |
| `can_rx.cham` | 88 | Receives standard, extended and remote frames and drives the ACK slot |
| `can_node_tx.cham` | 67 | Sends on a shared bus: waits for the bus, arbitrates, checks every bit and the ACK, and tries again |

`can_rx` and `can_node_tx` together are a node. They use two engines, both
lanes and 175 words with their buffers. Two engines stay free.

## How the node keeps time

Both programs run at 15 engine ticks per CAN bit (`DIV` = `LDIV` / 60). For
the sender this ratio is exact, so it stays at the same place in every bit
without looking at the line. At 60% of each bit it compares its own TXD with
the bus. A 1 that reads back as 0 means another node has a lower ID, or an
error. The program then lets go of TXD before the next bit starts, so the
winner's frame is not damaged. The receiver engine has been reading along all
the time. It acknowledges the winner and delivers the frame.

Event flag 0 tells the receiver that the frame on the bus is the chip's own.
Then it neither acknowledges nor delivers it. A host can set the flag itself
to listen without acknowledging; frames are then dropped as well.

## Pins

| Signal | Setting |
|---|---|
| RXD | Any input pin, to lane 1 `rx_p`, input 0 of both engines |
| TXD | A `uio` pin: source lane 0 `line_p`, enable from the sender's pin 0, open drain. Also input 1 of the sender |
| ACK | A second `uio` pin: source the receiver's pin 0, open drain. Tie it to TXD, with a pull-up |

For `can_rx` alone, ACK is the whole TXD signal and can be push-pull. An
output pin is 0 after reset, and 0 is dominant. Turn the CAN transceiver on
only after the program has started, or the chip holds the bus.

RXD and TXD must be two nets with a transceiver between them, as in a real
node. The sender compares TXD with RXD. On one shared wire the two are always
equal, and it never sees that it lost an arbitration.

ACK route: `host.route(ack, ack, open_drain=True)` with
`ack = host.src_engine(RX, 0)`. The engine settings of both programs are the
defaults of `host.cfg_words`, apart from `DIV`.

## Host words

`tools/chameleon/host.py` builds and reads all of them: `can_words` for
`can_tx`, `can_rx_words` and `can_rx_frame` for received frames,
`can_node_tx_words` for the sender, `can_rx_lane_regs` and
`can_node_tx_lane_regs` for the lanes. Frames travel in line order, because
CAN sends the highest bit first and the lane takes the lowest one first.
`can_tx` runs on lane 0 with the lane registers of `can_node_tx_lane_regs`. Its
engine needs `AUTOPULL` 1. It does not wait for data in the middle of a frame:
write the first two words in one SPI frame, or the line goes idle inside the
frame at 1 Mbit/s.
Buffers are at 0x3EC to 0x3EF (sending) and 0x3F0 to 0x3FF (4 received
frames). Each RX FIFO word of `can_rx` is the address of a received frame
(0x3F0, 0x3F4, 0x3F8 or 0x3FC). Read 4 words from there. Do not run all four engines while the host writes a frame
(host-interface.md 3.1).

## Tests

- `test/test_can_chip.py`: every bit of a transmitted frame against a
  separate encoder.
- `test/test_can_rx_chip.py`: 20 frames back to back, 1 Mbit/s, a sender
  clock 1% off in both directions, wrong CRC, wrong stuff bit, dominant
  delimiter, error flags during and after a frame, a start in the middle of a
  frame, and a host that does not read.
- `test/test_can_node_chip.py`: the chip with other nodes. They are a small
  CAN controller in Python, written from ISO 11898-1, which arbitrates,
  acknowledges and retries by itself. Nine contests start in the same bit and
  are lost or won at the first ID bit, the last one, RTR and IDE.
- sigrok's `can` decoder reads the bus in all three. It looks for data bytes
  in remote frames and takes a DLC above 8 as a byte count, so those frames
  are checked by the other means only.

## Limits

- Up to 1 Mbit/s at 60 MHz, the top rate of classical CAN and the shortest bit
  the engine loop fits (`DIV` 1.0). No CAN FD.
- No error flags and no error counters. After an error the node stays silent,
  as an error-passive node does. It cannot make others drop a bad frame.
- The sender does not adjust its bit clock while it sends. At 1 Mbit/s,
  arbitration down to the last of 29 ID bits works with clocks 0.6% apart and
  fails at 1%. Two crystals of 100 ppm are at most 0.02% apart.
- One frame at a time to send, in one buffer.
- No acceptance filter. The host sees every ID.
- With a host that does not read, two frames wait. Later ones are
  acknowledged and dropped, and nothing tells the host.
- After an error flag of 6 bits the receiver can need 11 recessive bits before
  the next frame, not 10. ISO 11898-1 always gives 11.
- A dominant pulse on the idle bus, as short as 17 ns, less than 8 bits before a
  frame can cost that frame (FV-03 in
  [firmware-verification.md](../../docs/firmware-verification.md)). The lane has
  no glitch filter for this; the pin filter can hide pulses of up to 8 clocks.
