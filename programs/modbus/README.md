# modbus

Modbus RTU framing by silent intervals, client and server. Sealed list #18; decoder `modbus` on top of `uart`.

Two programs serve both roles. `modbus_tx.cham` sends a client's request or a server's reply. `modbus_rx.cham` receives the other direction. The host writes the message and reads the function code. The chip does the character format (8E1), the parity, the CRC-16 and the silences.

Pins and configuration: the sender drives engine pin 0 (serial line) and engine pin 1 (driver enable for an RS-485 transceiver). The receiver reads engine input 0. One tick is 1/16 bit: `DIV` = 60e6 / (64 * bit rate) slots, 48.828 (`0x30D4`) at 19200 bit/s. Set `OUT_RIGHT = 1`, `IN_RIGHT = 1` and all bases 0.

Messages lie in the shared memory, four bytes to a word, first byte in bits 7:0. A frame can therefore not break the 1.5 character rule because the host is slow.

Sender word: bits 9:0 buffer address, bits 31:16 number of bytes without the CRC. After a frame the line stays silent for 3.5 characters before the next one. The first start bit comes at least 2.5 bits after the host word, so a reply that the host sends at once still starts 3.6 characters after the request ([FV-52](../../docs/firmware-verification.md)).

Receiver words: the host posts the address of a 64-word buffer (bits 9:0) for each frame, at least one bit time before the frame. After the frame the RX FIFO gives the number of bytes, CRC included, in bits 15:0 and the status in bits 31:16. Status 0 is a good frame. A frame that arrives while no buffer is posted is skipped.

| Status bit | Meaning |
|---|---|
| 1 | CRC wrong |
| 2 | Parity error |
| 4 | Stop bit low |
| 8 | Silence of more than 1.5 characters inside the frame |
| 16 | Fewer than 4 bytes |
| 32 | More than 256 bytes. The byte count and the buffer have started again |

The guide recommends fixed silences of 750 us and 1.75 ms above 19200 bit/s. They are words in the programs (`silence`, `idle`, `t15`, `t35`, in ticks), which the host changes for those rates.

Tested: at 937.5 kbit/s, 49 times 19200 bit/s, with the silences counted in characters. As client, the chip reads two registers. As server, it echoes a register write and refuses a read. Two frames queued together keep 3.5 characters apart. The receiver reads frames 3.5 characters apart from senders 2% fast and slow, and a frame with a pause of 1.4 characters inside. sigrok's `modbus` checks the address, function, data and CRC of every frame the chip sends. Negative controls: a flipped bit on the chip's line, and received frames with a bad CRC, a bad parity bit, a low stop bit, a 2 character pause and too few bytes. All in [test_modbus_chip.py](../../test/test_modbus_chip.py).

ISA features used: `ld` and `st` for messages and for saved registers, `call`, timed waits for both silences, ALU CRC-16.

A start bit must still be low after 9/16 bit. A shorter pulse is noise and is ignored.

Limits: 8E1 only. The guide requires even parity and recommends that a device also offers no parity. A noise pulse in the first 1.5 characters after a frame starts that silence again, so the next frame may then have to wait up to 4.6 characters instead of 3.5. Silence tests end a frame after 3.1 characters, so that the receiver is ready again at 3.5. The status 32 case was run once with a lower limit and is not in the chip test. The fixed silences of higher rates were not simulated. One request and its reply ran at 19200 bit/s ([real rate](../../docs/real-rate.md)), outside the chip tests. The server's register map is host software.

Source: [MODBUS over Serial Line, Specification and Implementation Guide](https://www.modbus.org/file/secure/modbusoverserial.pdf), sections 2.5.1 (characters, frame, silences, CRC) and 2.7 (bit rates, 1% for a sender and 2% for a receiver). Opened and compared with the program and the tests on 2026-12-26. The programs agree with it. One sentence here was wrong: it said that the standard fixes the silences above 19200 bit/s. The program was first written from general knowledge.

**What the host has to do, and by when.** Read the report of a frame before the second frame after it ends. For the shortest frames, 4 bytes and a silence of 3.5 characters, that is 165 bit times after the report: 8.6 ms at 19200 bit/s. If two reports wait, the receiver stands still with the third, and then it has to find a silence again. The next frame is lost, also if a buffer is posted, and nothing tells the host. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
