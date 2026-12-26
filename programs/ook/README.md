# On-off keying

Public draw #25, group (a), class `X-NOPROTO`: a line code without a protocol above it.

| Role | Program | New words |
| --- | --- | --- |
| Sender, drives the key input of a transmitter | `ook_tx.cham` | all |
| Receiver, behind a data slicer | `ook_rx.cham` | all |

A frame has any length up to 65536 bits. The receiver finds the bit clock from the
middle edge of each bit.

Source: no standard. Manchester code as in the decoder's description: a 1 is high then
low.

Limits: Manchester only. The decoder also knows NRZ and differential Manchester. The
test runs at 62 kbit/s to save simulation time; sensors use about 1 kbit/s.
