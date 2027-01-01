# Who Can Make It Late?

**The answer.** For 160 of the 161 programs in the library I can say which pin edges can come late, who can cause it, and by when the host must answer. No engine can make another one late, unless the program lets it. One program is open.

The chip cannot refuse a program by itself. It loads and runs any program, also one that misses its times. This is a check on the host, before loading. Everything here is about programs, a model and simulations. No chip has been made yet.

The library has 158 program files. Two of them hold more than one program, so there are 161.

<!-- summary -->
| What | Number | Detail |
|---|---|---|
| Programs followed completely | 160 of 161 | 599,749 states. A separate checker accepts every certificate |
| Places that can wait or lose a word | 1,052 | 429 other device, 340 host, 217 lane, 41 another engine, 34 time or value from the data. A place can wait for more than one |
| Places where the host can be late | 340 | the protocol allows it in 147, it breaks something in 155, no source says in 38 |
| Deadlines for the host, predicted | 902 | pushed before the first was measured |
| Right on the golden model, to the clock | 780 of 902 | 56 more hold and have room to spare, because no run on the shortest way was found. 0 wrong, 66 not measured |
| The same in the first run | 700 of 902 | 54 held with room to spare, 14 wrong, 134 not measured. The measurement was at fault, see below |
| Of the right ones, started in the middle | 21 | the run begins in a state of the certificate that the program may or may not be able to reach |
| Answer times measured | 134 | 134 inside the predicted range, in 126 both ends are reached |
<!-- end -->

In plain words, with one program from the line to the deadline: [explainer 31](../../docs/explainers/31-who-can-make-it-late.md).

```bash
python3 formal/ontime/gate.py programs/uart_tx/uart_tx.cham   # one program: who can make it late, and by when
python3 bringup/load.py programs/uart_tx/uart_tx.cham         # asks the gate, and loads it onto a board only if that agrees
python3 formal/ontime/library.py                              # all certificates again, about 2 minutes
python3 formal/ontime/checker.py formal/ontime/certificates/*.gz   # the separate checker, 10 seconds
python3 formal/ontime/scenarios.py --short                    # some of the measurements again
```

## What Was Measured

Every deadline was tried on the golden model: the word one clock before it, at it, and one clock after it. *Right to the clock* means that the run took the shortest way, and that one clock later exactly the predicted thing happened.

The first run called 14 predictions wrong. I kept [those results](first_model_results.json). No prediction was at fault and none was changed: the measurement stopped too early, or had chosen data behind which no edge follows. [rules.md](rules.md#10-changes-after-the-push) has each cause. One thing I had put too strongly, though. Where the table says that an edge *moves*, an edge moves for some data and not for all.

## What a Late Host Does

<!-- groups -->
| A late host | Programs |
|---|---|
| No wait on the host | 23 |
| A late host is allowed everywhere | 45 |
| A late host can lose or repeat data, and holds up no edge | 58 |
| A late host can hold up an edge, and it breaks the protocol | 18 |
| A late host can hold up an edge, and no source says if that is allowed | 16 |
<!-- end -->

Whether a wait is allowed is a reading of the protocol and not a result of the tool. [verdicts/](verdicts) has each answer with its place and its source. Where no source says anything, the answer is *unknown*.

**[All programs in one table](programs.md):** who can hold up an edge and at which line, the shortest deadline, the answer times, and how many deadlines were right.

## What It Found

<!-- late_summary -->
| A late host, tried on the model | Cases |
|---|---|
| The program does something wrong that its README did not say on 2027-01-01 | 26 |
| The program does what its README, or the instruction set, says | 18 |
| I had suspected a fault, and there is none | 2 |
<!-- end -->

The explorer shows where a late word matters. It does not show what comes of it. So I ran each place that looked bad on the golden model, once with a host on time and once with a late one ([late_host.py](late_host.py), [late_host.json](late_host.json)). These are faults in programs or gaps in their pages, and not in the hardware. **None is repaired here**, because a changed program loses its saved scores. But since then the README of each program says at its end what the host has to do, by when, and what happens otherwise. The times there are in real units and for legal signals, so they can be longer than the shortest way in the certificate, where an edge may come at once. For a few of them one can argue about the word fault: the page gives the time limit, and leaves out or contradicts what happens after it.

<!-- faults_found -->
| Program | Line | What a late host does | Seen on the model | The host is told |
|---|---|---|---|---|
| [usb_pd](../../programs/usb_power_delivery/usb_pd.cham) | 171-187 | Two good messages wait in the FIFO. The sender repeats a third one three times. The third time it lands in the buffer of the first message, which the host has not read yet. | message 1: header 1561 with object 33333333. Reports: 2, status [0] | nothing: the report still says good message |
| [usb_pd](../../programs/usb_power_delivery/usb_pd.cham) | 251-254 | The same, and the host reads the first message while the third one is being written over it. | message 1: header 1561 with object 11111111 | nothing: the report still says good message |
| [sae_j1850_vpw_tx](../../programs/sae_j1850_vpw/sae_j1850_vpw_tx.cham) | 62-66 | A byte comes late. The program cuts the frame off and says so, but it does not drop the rest. The bytes that come later go out as a frame of their own with a right CRC. After a lost arbitration the rest is dropped. | a receiver hears 68 6A F1 100 01 00 F2 101. Replies [2, 1] | reply 2 for the cut frame, then reply 1 (sent) for the rest |
| [pocsag_tx](../../programs/pocsag/pocsag_tx.cham) | 23-48, 99-100 | The last message word comes after the transmission has ended. It starts a new one, but is never sent, and it keeps the transmitter on with batches of idle code words until the host writes another word. | 1 batches, not idle: ['address 96B43', 'message 0001F']; then still on after 5 batches, not idle: [] | nothing |
| [i2s_controller](../../programs/i2s/i2s_controller.cham) | 37 | The right word comes more than half a frame after the left one. Zeros go out for it, and then it is sent as the left word of the next frame. Left and right stay swapped from then on. | L=A1 R=B1 L=A2 R=B2 L=A3 R=00 L=00 R=00 L=B3 R=A4 L=B4 R=A5 L=B5 R=A6 | nothing |
| [i2s_target](../../programs/i2s/i2s_target.cham) | 37 | The right word comes more than half a frame after the left one. Zeros go out for it, and then it is sent as the left word of the next frame. Left and right stay swapped from then on. | L=A1 R=B1 L=A2 R=B2 L=A3 R=00 L=00 R=00 L=B3 R=A4 L=B4 R=A5 L=B5 R=A6 | nothing |
| [cec_tx](../../programs/cec/cec_tx.cham) | 48 | A block of a broadcast comes 10 ms late. The acknowledge bit before it gets too long, a follower gives the frame up, and the program reports that it was sent. | a follower gets 0F 87 01. Reply [0] | reply 0 (sent), which is wrong |
| [em4100_tag](../../programs/em4100/em4100_tag.cham) | 24, 64 | Only the first word of a new tag is there at the end of a frame. The program takes it, and the line stays high until the second one comes. With both words in time a change of the tag takes 11 half bits. | longest level between two edges: 122 half bits | nothing |
| [lpc_host](../../programs/lpc/lpc_host.cham) | 11 | The clock stops between words, but high and not low. | longest level of LCLK between two edges: 1 for more than 2,000 clocks | nothing |
| [replay](../../programs/capture_replay/replay.cham) | 7-11 | The second word, with the idle level, is late. The output stays at 0 until then, and a UART receiver takes that for a byte with a framing error. With both words there at the start the output is 0 only from the reset to the first instructions. | a UART receiver reads 100 048 069 | nothing |
| [dali_gear](../../programs/dali/dali_gear.cham) | 57-62 | The answer to a frame is written after the next frame has ended, within 5.7 ms. It goes out as the answer to that frame. | lamp 1 answers nothing, lamp 2 answers 11 | nothing |
| [pdi_target](../../programs/avr_pdi/pdi_target.cham) | 31 | The answer to a request is written after the programmer has given up and sent the next request. It goes out as the answer to that one. | request 80 is answered with nothing, request 81 with 7F | nothing |
| [pjdl_receive](../../programs/pjdl/pjdl_receive.cham) | 42-44 | The answer to a frame is written when the next frame has begun. It goes out as the answer to that frame. | answers that the sender gets: 100 06 (06 yes, 15 no, 100 none) | nothing |
| [pjdl_receive](../../programs/pjdl/pjdl_receive.cham) | 82-94 | The host reads late, so the program stands still at line 82 while the sender gives up and sends the next frame. Then it takes that frame for the old sender, and the answer is driven into it. | clocks in which both sides drive the wire to different levels: 793. Words of the receiver: 01 02 201 | nothing |
| [usb_host_rx](../../programs/usb_request/usb_host_rx.cham) | 28, 34 | A packet of 8 data bytes gives four words, and the FIFO holds two. Flag 0, which starts the ACK, comes after the third. If the host has not read one by then, the ACK waits for it. | the ACK begins 57.0 bit times after the packet. Words of the packet: 4 | nothing |
| [z80_data](../../programs/z80/z80_data.cham) | 9 | The word for the data lines comes after the word for the control lines. The cycle runs without the data: a write puts nothing on the bus, and the reply to a read has the byte of a later cycle or of none. | the memory is written with nothing, and the host gets 72 (sent: 55, 71 and 72) | nothing: the reply looks like any other |
| [z80_data](../../programs/z80/z80_data.cham) | 23 | Two replies wait, so the program stands still with the third. The next read cycle passes without it, and the reply has what is on the bus after that cycle. | the memory gives 71 72 73 74, and the host gets 71 72 73 FF | nothing: the reply looks like any other |
| [lane_uart_rx](../../programs/lane_uart/lane_uart_rx.cham) | 13 | While the FIFO is full the lane is not armed. Bytes are lost, and the program starts again in the middle of a byte. | sent 11 22 33 44 55 66 77 88, received 11 22 33 95 D6 17 FC | nothing: RX_OVERFLOW stays 0 |
| [eth10_rx](../../programs/10base_t/eth10_rx.cham) | 102 | Two reports wait, so the program stands still with the third. Frames that pass meanwhile are lost, also with a free buffer, and are not counted in `dropped`. | frames sent 5, reported [0, 1, 2, 4], `dropped` = 0, `no_sfd` = 0 | nothing |
| [modbus_rx](../../programs/modbus/modbus_rx.cham) | 142-147 | Two reports wait, so the program stands still with the third. The next frame is lost, also with a free buffer. | frames sent 1 to 4, reported [1, 2, 3] with status [0, 0, 0] | nothing |
| [miller_rx](../../programs/miller/miller_rx.cham) | 19-55 | The host reads late in the middle of a frame. The program stands still at a 16th bit and misses pauses. The frame then has too few or wrong bits, and the bit count agrees with them. | 72 bits sent. The count says 65, and from bit 48 on they are wrong | nothing |
| [lin_node](../../programs/lin/lin_node.cham) | 92, 141 | The next frame with the same ID is stored in the same buffer. A host that reads during it gets one byte of each, with the report of a good frame. | first report 011, data B1 A2. Reports: 2 | nothing |
| [ac97_controller](../../programs/ac97/ac97_controller.cham) | 22-26 | The next frame follows without a pause and is stored in the same 16 words. A host that begins to read a third of a frame late gets words of two frames. | the 16 words are of frame 1 (9 words) and 2 (7 words) | nothing |
| [ac97_codec](../../programs/ac97/ac97_codec.cham) | 30-34 | The next frame follows without a pause and is stored in the same 16 words. A host that begins to read a third of a frame late gets words of two frames. | the 16 words are of frame 1 (10 words) and 2 (6 words) | nothing |
| [maple_rx](../../programs/maple_bus/maple_rx.cham) | 33, 38 | The ring has 64 words. Three frames of 33 words run over the first one, which the host has not read yet. | of the first 32 words of frame 1, right: 0 | nothing |
| [wiegand_controller](../../programs/wiegand/wiegand_controller.cham) | 47-51 | A frame gives three words and the FIFO holds two. The host has to read one before the next frame begins. If not, the first bits of that frame are missing, and its error bit is 0. | two frames of 26 bits. Counts ['1A', 'F'], second frame 0005555 | nothing |
<!-- end -->

One fault needed no late host. It turned up next to the others. It is repaired since 2027-01-01, by one more instruction in the program. The table keeps what was seen before:

<!-- without -->
| Program | Line | What happened | Seen on the model before the repair | Seen now | Repaired |
|---|---|---|---|---|---|
| [maple_rx](../../programs/maple_bus/maple_rx.cham) | 16, 33-34, 38 | No late host is needed here. The address turned round at the start of a frame only. Two frames of 41 words, or of 21 on the other run: the second long one wrote past the end of the ring. | words behind the ring that were written: 18 | words behind the ring that were written: 0 | [FV-91](../../docs/firmware-verification.md#a-late-host) |
<!-- end -->

## Another Engine

An engine has every fourth clock for itself, and a load or a store takes no clock from another one. [formal/isa](../isa/README.md) proves that a slot changes no register of another engine. So an engine can only be held up by another one through something that they share, and its program has to wait for it: a flag, a pin that the other one drives, a word in memory, or the same lane. These are all such places in the library:

<!-- engines -->
| Program | Lines |
|---|---|
| [ac97_controller](../../programs/ac97/ac97_controller.cham) | 17, 19 |
| [em4305_carrier](../../programs/em4305/em4305_carrier.cham) | 7 |
| [gpib_acceptor](../../programs/ieee488/gpib_acceptor.cham) | 16 |
| [gpib_dio](../../programs/ieee488/gpib_dio.cham) | 10 |
| [gpib_source](../../programs/ieee488/gpib_source.cham) | 26 |
| [gpib_take](../../programs/ieee488/gpib_take.cham) | 7 |
| [maple_rx](../../programs/maple_bus/maple_rx.cham) | 21, 23, 29 |
| [mcs48_cpu_control](../../programs/mcs48/mcs48_cpu_control.cham) | 9, 15 |
| [mcs48_cpu_data](../../programs/mcs48/mcs48_cpu_data.cham) | 14, 18 |
| [mcs48_rom_data](../../programs/mcs48/mcs48_rom_data.cham) | 8 |
| [nes_pad](../../programs/nes_gamepad/nes_pad.cham) | 12, 13, 15, 16 |
| [parallel_clock](../../programs/parallel/parallel_clock.cham) | 8 |
| [ping_send](../../programs/ping/ping_send.cham) | 19 |
| [qi_rx](../../programs/qi/qi_rx.cham) | 12, 43 |
| [rgb_led](../../programs/rgb_led_spi/rgb_led.cham) | 16, 17, 22, 24 |
| [sd_host](../../programs/sdcard_sd/sd_host.cham) | 28, 29, 56, 110 |
| [digit_select](../../programs/seven_segment/digit_select.cham) | 6, 8, 10, 12 |
| [stepper_count](../../programs/stepper_motor/stepper_count.cham) | 8 |
| [usb_break_down](../../programs/usb_break/usb_break.cham) | 444 |
| [usb_ack](../../programs/usb_request/usb_ack.cham) | 12 |
| [z80_data](../../programs/z80/z80_data.cham) | 12, 16, 21 |
<!-- end -->

One thing is assumed and not proved: that no engine stores into the program of another one.

## One Link for Several Programs

One computer serves all four engines over one SPI link. At 5 MHz, a write of one word takes 682 clocks and a read 778, and the host has to ask for the FIFO levels too. [link.py](link.py) adds that up against the deadlines of a set of programs. *Fits* means that a simple host is on time at every phase. *Does not fit* means that the wire can ask for more than the link carries. *Open* means that neither is shown.

<!-- link_named -->
| Set | Programs | One host |
|---|---|---|
| testbench, fastest | uart_tx, uart_rx, spi_stream, i2c_transfer | open: neither shown |
| testbench, slowest | uart_tx, uart_rx, spi_stream, i2c_transfer | open: fits if a late host is allowed here: spi_stream line 12, spi_stream line 16 |
| demos/breakpoints: sensor, reverse, monitor, patience | i2c_break | fits |
| demos/breakpoints: wires | i2c_break | fits |
| demos/serial-break | uart_break, uart_break | fits |
| demos/usb-break | usb_break_up, usb_break_reset, usb_break_down | fits |
| demos/usb | usb_dev, usb_dev_reset | fits |
| demos/ping | ping_send, ping_answer | fits |
| demos/jtag-gdb | jtag | open: fits if a late host is allowed here: jtag line 14, jtag line 15 |
| demos/wire-to-code, demos/real-bugs, fpga/debugger | jtag, i2c_break | open: fits if a late host is allowed here: jtag line 14, jtag line 15 |
| test_concurrent: four protocols at once | usb_ls_tx, lane_uart_rx, uart_tx, ws2812 | open: neither shown |
<!-- end -->

These demos ran, and their results stand. An open set means only that I cannot promise it for every moment.

<!-- link_pairs -->
| All pairs | Fits | Does not fit | Open | No room on the chip | Together |
|---|---|---|---|---|---|
| Pairs with every slow protocol at its real rate | 6,166 | 335 | 6,168 | 372 | 13,041 |
| Pairs with the settings of the tests | 3,936 | 335 | 8,398 | 372 | 13,041 |
<!-- end -->

Of the pairs that do not fit, nearly all have the receiver of 10BASE-T or of XY2-100 in them. Each of the two can ask for more than the link carries all by itself, if its wire never rests. In practice a wire does rest, so read this as a limit for the worst traffic.

Then I measured 14 sets on the RTL, through the real SPI pins, from four start phases each. Of these, 6 were predicted to fit and 8 not to fit ([link_measure.py](link_measure.py), [link_results.json](link_results.json)):

<!-- link_sets -->
| Programs | Predicted | Runs as predicted | What went wrong at the first phase |
|---|---|---|---|
| i2s_controller, i2s_target, spi_target | does not fit | 4 of 4 | i2s_controller: received word 22 is 0xAD96 and not 0xB528; i2s_target: received word 2 is 0xEE5A and not 0x508; spi_target: received word 2 is 0xF8 and not 0xF9 |
| i2s_target, tdm_controller, spi_target, spi_target | does not fit | 4 of 4 | i2s_target: received word 3 is 0xAB51 and not 0x14FA; tdm_controller: received word 10 is 0x6344886F and not 0x5036F684; spi_target: 1 of 7 received words are missing; spi_target: received word 2 is 0x3 and not 0x2 |
| lane_uart_rx, i2s_target, i2s_target | does not fit | 4 of 4 | lane_uart_rx: received word 20 is 0xEB and not 0x19; i2s_target: received word 2 is 0xA856 and not 0xC207; i2s_target: received word 2 is 0xCAE3 and not 0xE41 |
| lane_uart_rx, i2s_target, spi_target | does not fit | 4 of 4 | lane_uart_rx: received word 13 is 0x53 and not 0xE4; i2s_target: 2 of 4 received words are missing; spi_target: received word 2 is 0x49 and not 0x48 |
| uart_rx, tdm_controller | does not fit | 4 of 4 | uart_rx: received word 10 is 0xF7 and not 0xCF; tdm_controller: received word 5 is 0xD3E47141 and not 0x2E9C60EE |
| ws2812, lane_uart_rx, spi_target | does not fit | 4 of 4 | ws2812: bit 0 of word 4 comes 1007 clocks late at clock 15224; lane_uart_rx: received word 13 is 0xE4 and not 0xAF; spi_target: received word 3 is 0xF9 and not 0x7E |
| ws2812, uart_rx, spi_target | does not fit | 4 of 4 | ws2812: bit 0 of word 5 comes 1157 clocks late at clock 14919; uart_rx: received word 14 is 0xAB and not 0xE4; spi_target: 1 of 3 received words are missing |
| ws2812, ws2812, dmx512_rx, tlc5620_dac | does not fit | 4 of 4 | ws2812: bit 0 of word 5 comes 624 clocks late at clock 18556; ws2812: bit 0 of word 4 comes 699 clocks late at clock 15161; tlc5620_dac: received word 9 is 0x55DC and not 0x6694 |
| can_tx, can_tx, uart_tx, uart_tx | fits | 4 of 4 | nothing |
| dmx512_rx, dmx512_tx, uart_tx, uart_tx | fits | 4 of 4 | nothing |
| ws2812, dmx512_tx, dmx512_tx, uart_tx | fits | 4 of 4 | nothing |
| ws2812, spi_target | fits | 4 of 4 | nothing |
| ws2812, ws2812, dmx512_rx | fits | 4 of 4 | nothing |
| ws2812, ws2812, uart_tx, uart_tx | fits | 4 of 4 | nothing |
<!-- end -->

The sets that do not fit ran with a better host than a real one: it serves the earliest deadline first and knows all levels without asking. After the first results I added a control that the rules do not have: each of the nine programs in these sets also ran alone with this host, and none had an error. So the errors come from sharing the link.

## On the RTL

The same three runs, one clock before, at and after the deadline, through the SPI pins and the pads of the chip top in Icarus ([rtl.py](rtl.py), [rtl_results.json](rtl_results.json)). The order of the programs was fixed by the rules, and the minimum was 40.

<!-- rtl_count -->
| On the RTL | Programs | Detail |
|---|---|---|
| Measured, one deadline each | 66 | 44 one tick later, 16 loses, 5 branches, 1 misses |
| Right to the clock | 63 | in 66 of all measured ones every output pad was equal to the golden model in every clock |
| Held, with room to spare | 3 | the shortest way was not found, or the real lane took longer |
| Wrong | 0 |  |
| With a larger DIV than the test has | 28 | the link is too slow for the words before the deadline, or the wait could not be seen |
| Tried and not measured | 30 | 15: no deadline; 8: needs a lane; 4: the run is too long with a DIV at which the wait can be seen; 3: no run from the start of the program found |
<!-- end -->

[rtl.md](rtl.md) has one row for each program. Of the programs that the front page names, five have no measurement on the RTL. Three are receivers with a lane (`lane_uart_rx`, `usb_ls_rx`, `eth10_rx`). For the USB charger and the I2C breakpoint no run from the start of the program was found. Another six have no deadline at all.

## Planted Faults

<!-- faults -->
| Planted | Who looks | Noticed |
|---|---|---|
| 300 changed programs | the explorer, by the four tables of the rules | 193 |
| the same | the explorer, with its two other tables of times too | 218 |
| the same | the checker, with the certificate of the old program | 244 |
| 100 changed certificates | the checker | 84 |
<!-- end -->

The explorer is not a test of the program. It answers who can be late, and many faults do not change that answer. Each miss ran in random worlds on the model next to the old program ([faults.json](faults.json)):

<!-- fault_misses -->
| Why the explorer did not notice | Programs | What it is | A time changes |
|---|---|---|---|
| Only data changes | 28 | the program sends other data at the same times | no |
| In another table | 25 | a time changes in `since_last` or `arrive`, which the rules did not count | yes |
| Waits for the other level | 16 | the program waits for a 1 in place of a 0, at the same place and for the same device | yes |
| Equivalent | 10 | no run showed any difference | no |
| Inside a range | 10 | the new time lies between the shortest and the longest of the table | yes |
| Other order of the same times | 9 | two ways swap their times, so the table stays the same | yes |
| Not reached | 8 | no random run came to the changed line. This stays open | not known |
| No table for it | 1 | only the moment of a lane command changes | yes |
<!-- end -->

So in 60 of the 107 misses a time does change, and the tables of the rules do not show it. No run contradicted a table, which would be a fault of the tool. But the worlds are random, and "equivalent" means only that nothing was seen. For one of these programs, in `seven_segment`, a longer run showed other data.

<!-- fault_certificates -->
| Change in the certificate | Planted | Rejected |
|---|---|---|
| Deadline raised | 7 | 7 |
| Entry added | 9 | 9 |
| Entry removed | 9 | 9 |
| Known bit turned round | 8 | 8 |
| Loose store removed | 1 | 1 |
| Next state removed | 4 | 4 |
| Next state replaced | 2 | 2 |
| Pad changed | 8 | 0 |
| Setting changed | 11 | 3 |
| Start state changed | 11 | 11 |
| State removed | 10 | 10 |
| Time changed by 1 tick | 6 | 6 |
| Time changed by 4 clocks | 8 | 8 |
| Unknown bit called known | 6 | 6 |
<!-- end -->

The 16 accepted certificates are still true: explored again with the changed setting or pad, the program gives the same tables. All of them change a setting or a pad that makes no difference for this program. So this run does not show that the checker notices a wrong pad that matters. [test_pads.py](test_pads.py) tries that apart from the count: it takes the pads out of each small certificate, and the checker refuses every one whose tables have an edge.

## Programs Written by a Compiler

After the freeze, a public random number made up 1,000 protocols, and a compiler wrote the programs ([random protocols](../../docs/random-protocols/README.md)). Nobody had looked at the timing of their waits. [random_protocols.py](random_protocols.py) follows the sender and the receiver of each. No new number was drawn.

<!-- random_count -->
| The 1,000 random protocols | Protocols |
|---|---|
| The host can be late between frames only | 927 |
| Refused by the compiler | 73 |
| The host can be late between frames only, in the first run | 925 |
| Both certificates accepted by the checker | 927 |
| Least time for the next word, over all senders | 1,111 clocks |
| Least time to read a word, over all receivers | 311 clocks |
<!-- end -->

So for each of these the only late edge is the start of a frame, and the protocol allows that. Inside a frame nobody can make the sender late. A word that the host does not read in time is dropped.

I had expected this for all 927 that the compiler does not refuse. The first run called two of them wrong. That was a fault of my check, which forgot the bits that still wait in the queue of the lane ([rules.md](rules.md#10-changes-after-the-push)). I repaired it and ran all 1,000 again.

## What Is Assumed

- **The settings** are those of one chip test for each program ([chosen.json](chosen.json)). With another DIV the ticks stay and the clocks change. With other shift, FIFO or side-set settings the certificate does not hold, and the gate has to run again. Many tests run faster than the protocol does, so their deadlines in clocks are shorter than in real use.
- **Words in memory** that a program only reads are as the test wrote them. Words that another program or the host writes count as unknown.
- **Stores without a bound.** 10 programs store to an address that the explorer cannot bound. It is assumed that they do not hit code or constants.
- **The lanes** may answer anything at any time. What a lane does with its bits is not followed here ([formal/lane](../lane/README.md) is about that).
- **Times** are in clocks at the pads. The delay of the wires inside the chip is in the [layout reports](../../docs/layout-margin.md).
- **The engine** does what the instruction set says. That is proved for the RTL in [formal/isa](../isa/README.md), not here.

## What Is Open

- **`aud_receive`** jumps through a table whose index the explorer does not know. It is not counted in any pass.
- **38 waits in 21 programs**, where no source says if the host may be late there. The protocol column in [programs.md](programs.md) says *unknown*. Most of them are in the middle of a transfer with a clock that the program makes itself, as on SPI or JTAG. Parts often allow such a pause, but I did not find it written.
- **Deadlines that were not measured.** For some waits, mostly in receivers with long messages, no data was found that leads there in the time limit. They are in [model_results.json](model_results.json) with the reason.
- **Most pairs on one link.** *Open* is not a small remainder there. The two hosts of [link.py](link.py) are simple, and a cleverer one may serve more.
- **A real host.** Linux or MicroPython can pause at any time. None of this says how long.
- **The repairs.** The 26 faults with a late host are not repaired. That is for the owner to decide (D-96).

## How It Works

1. [explorer.py](explorer.py) follows a program through every state. A bit of a register is 0, 1 or unknown. What no later jump, wait or address depends on is forgotten. Where that gives too many states, a register is forgotten earlier than needed, and the times can only get wider.
2. The result is a certificate: all states, their next states, and the times ([format.md](format.md)). They are in [certificates/](certificates).
3. [checker.py](checker.py) accepts a certificate only if it holds the start, covers every next state, and has exactly the times that follow. Its author, another agent, had the instruction set, the architecture page and the format, and never saw the explorer, `hw/` or `src/`. It found one difference in the first run: the explorer took two bits of the status word for 0, and `isa.md` does not say what they are.
4. [predict.py](predict.py) writes the deadlines. They were pushed with the [rules](rules.md) before any was measured.
5. [witness.py](witness.py) looks for host words and pin levels that take the shortest way, and [measure.py](measure.py) runs them on the golden model. [rtl.py](rtl.py) does it through the SPI pins and the pads of the RTL.
6. [page.py](page.py) writes the tables on this page from the raw results.
