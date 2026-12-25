# The Lane, Proved

The lane is the hardware block that turns bits into line signals and back. The statements come from [architecture.md](../../docs/architecture.md) section 4 and [isa.md](../../docs/isa.md) 4.5.

- [lane.sby](lane.sby) has the older tasks. They send 8 bits and look for a bounded time.
- [stream.sby](stream.sby) has no bound. An engine sends and takes bits as it likes, for as long as it likes. Twelve tasks are proofs by induction.

## What the Twelve Proofs Say

With the output of a lane connected to its own input:

- Every data bit comes back once and in order. Nothing else comes back.
- The lane never stands still. While there is something to send, a bit leaves the queue or arrives within 2 symbols and 2 clocks, or 3 symbols with stuffing.
- After `crc emit`, the bits behind the data are the CRC. That holds for each one of any number of `crc emit`s in a row.
- `IN crc` gives the CRC of all bits that arrived. The reference is the definition: the rest of a division of polynomials.

| Task | Line code | Also | Time |
|---|---|---|---|
| `nrz`, `nrzi` | NRZ, NRZI | | 7 s each |
| `ieee`, `thomas` | Both Manchester codes | | 14 s each |
| `ones`, `zeros`, `both` | NRZI, NRZ, NRZ | Stuffing after ones, zeros, or any run | 9 s each |
| `crc` | NRZ | CRC | 20 s |
| `usb` | NRZI | Stuffing after ones, CRC | 21 s |
| `can` | NRZ | Stuffing after any run, CRC | 23 s |
| `ether` | Manchester | CRC that starts behind the preamble | 26 s |
| `rxcrc` | NRZ from any line | The CRC on the receiving side alone | 2 s |

**Any setting:** every bit length `LDIV`, stuff length, CRC width from 1 to 32, polynomial, first value, final XOR and preset.

**Assumed:**

- One command a clock. The engine queues no more bits than there is room for, and takes no more than there are. It takes them before the buffer is full.
- The configuration is written once, before the start.
- The queue does not run empty before the end of the stream.
- `IDLE_BITS` is 0 in the loop. With stuffing after any run, the stuff length is at least 2 (V-41).
- One preamble: one bit for NRZ and NRZI, 16 bits for Manchester.

**Not covered:** a sender with another clock, inverted and differential lines, and the mirrored form of `IN crc`. The clock of another sender is the subject of [formal/timing](../timing/README.md).

## Run Them

```
scripts/formal.sh                    # writes formal/build/lane.v and runs every task of every folder
cd formal/lane && sby -f stream.sby usb
```

## The Proofs Can Fail

- **Thirteen planted bugs** (`bug_...`), one or more for each setting. Each is found from reset.
- **Twelve cover tasks** (`cover_...`) show that data, the end of the stream and a second CRC really happen.
- **The statement was too weak twice.** It did not see an extra bit that came in the same clock as the end, which a planted bug showed. And it allowed a lane that stops. Both are in the statement now.

An induction needs facts about registers inside the lane. They are in [stream_help.sv](stream_help.sv) and are proved with the rest. The statement was committed first, from the spec. After that `hw/src/lane.ml` was read for these facts only. [open_lane.py](open_lane.py) finds the registers in the generated Verilog and stops if one is missing.
