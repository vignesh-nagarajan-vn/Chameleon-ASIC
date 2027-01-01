# Who Can Make It Late: the Rules

I pushed this page, [predictions.json](predictions.json) and [link_predictions.json](link_predictions.json) before I measured any deadline in them. The commit that adds them shows it. What I change here later is listed at the end.

Everything on this page is about programs, a model and simulations of the RTL. No chip has been made yet. The chip cannot refuse a program by itself: a program that misses its times is loaded and runs like any other.

## 1. Definitions

- **Clock, slot, tick.** The chip runs at 60 MHz. An engine has one slot every 4 clocks. A tick is DIV slots on average, and with a fractional DIV some ticks are one slot longer. So *n* ticks last from `4 * floor(n * DIV)` to `4 * ceil(n * DIV)` clocks.
- **Wait.** A place where a program can stand until something happens. Either one instruction stands still (`PULL block`, `PUSH block`, automatic pull and push, `WAIT`, the lane queues), or a few instructions ask again and again and no pin moves meanwhile (a poll). Every wait has somebody it waits for: the **host**, another **device** on the wire, a **lane**, another **engine** (through a flag or through a pin that it drives), or a **time** that is known or read from data.
- **Output edge.** A moment at which the program changes the level of a pad, or may change it. Its time is counted from the completion of the last wait before it. Between the two nothing can hold the program up, so the time is a range of clocks that only the program and DIV decide.
- **Late.** An edge is late if a wait before it ended later than it could have. So an edge can be late only through a wait, and whoever ends that wait is the one who can make it late.
- **On time for the host.** The word is in the TX FIFO, or a place is free in the RX FIFO, when the program asks, so that the program does not wait, does not lose a word and does not take another way.
- **Inside a frame.** Everywhere except at the waits where the protocol lets the line rest for any time. Which waits these are is not in the code, so it is a reading of the protocol: [verdicts/](verdicts) gives for each wait on the host the place, a source and one of three answers. *Allowed*: the source permits a wait of any length, or up to a stated limit. *Broken*: a source or the program's own README gives a time that a late host breaks, or a word is lost. *Unknown*: no source says. A source with only shortest times counts as unknown inside a frame. The tool also compares the pad levels at the wait with those at the first wait on the host. Equal levels are a hint and decide nothing.
- **Followed completely.** The explorer reached an end, and the separate checker accepts the certificate. Every state that the program can reach with these settings is then covered, for every host word, every input and every answer of a lane.
- **Open.** The explorer gave up, the certificate is rejected, or the question could not be decided. Open is never counted as a pass.

## 2. Settings

Each program is followed with the settings of a chip test, recorded from its host writes: entry, wrap, DIV, shift sides, FIFO widths, side-set, pin bases, crossbar, filters, and words that the host writes over the program. [chosen.json](chosen.json) names the test of each program. The program's own test comes first, otherwise the first test that starts it. Many tests run faster than the protocol does. Ticks do not change with that, clocks do.

## 3. Deadlines

`predictions.json` has one entry for each pair of places where a program takes a word and asks for the next one.

| Table | The host has | The word must be in the FIFO at the latest |
|---|---|---|
| `take1` | one word ahead: the FIFO is empty after the take at `from` | `clocks` after the take, so that the ask at `to` finds it |
| `take2` | both entries filled before the take at `from` | the same, for the second ask behind it |
| `give2` | RX: the word pushed at `from` lies in the FIFO | `clocks` after the push it must have been read, so that the second push behind it, at `to`, has room |

`ticks` is the shortest way between the two that exists in the graph, and `clocks = 4 * floor(ticks * DIV) - 1`, because a word pushed in clock *c* is seen from clock *c* + 1 on. A wait in between counts as 0, so the real time can only be longer.

What happens one clock later, in the column `late`:

| `late` | Meaning |
|---|---|
| `moves` | The program waits one tick, and at least one edge before its next wait comes exactly one tick later |
| `waits` | The program waits one tick, and no edge comes before its next wait |
| `misses` | `PULL noblock` finds no word and goes on with the old one. No edge moves |
| `loses` | `PUSH noblock` drops the word and sets RX_OVERFLOW |
| `branches` | A jump on the FIFO state goes the other way |

## 4. Answer Times

For a wait on a pin: the shortest and longest time from the input edge at the pad to an output edge at the pad. 3 clocks in, the filter, up to one tick until the program looks (or the longest way round a poll), the ticks of the program, 2 clocks out. An answer that passes another wait is not in this table.

## 5. Measured on the Golden Model

For **every** deadline of every program that is followed completely:

1. z3 looks for a real run from the start of the program along the shortest way: host words, pin levels, flags, lane answers and memory. If data for the shortest way is not found, a longer way is taken. Then the deadline holds with room to spare, and the row says so. If no way is found at all, the run starts at `from` in a state that the certificate lists, which the program may or may not be able to reach, and the row says that too. If there is still none in the time limit, the deadline is **not measured** and counted as that.
2. The run is repeated with the word one clock before the deadline, at it, and one clock after it. With a fractional DIV, a wait before `from` is held so long that the way takes the fewest clocks it can.
3. A deadline is **right** if the run took the shortest way, its length in clocks is the predicted one, nothing waits or is lost one clock before and at the deadline, and one clock later exactly the predicted thing happens. For `moves` every edge up to the next wait is compared.

The lanes are free stand-ins here: they always have room and give the answers that the run needs. Runs longer than 200,000 clocks use the whole part 1 and the same fraction of DIV, which changes no order of events.

For every answer time behind a `WAIT` on one pin, the input edge moves over eight ticks. No time may lie outside the predicted range. For polls nothing is measured here.

## 6. Measured on the RTL

Through the SPI pins and the pads of the chip top, in Icarus. The programs:

1. Every program that the front page of the repository names: UART (`uart_tx`, `uart_rx`, `lane_uart_tx`, `lane_uart_rx`), USB (`usb_ls_tx`, `usb_ls_rx`, `usb_ls_packets`), the USB charger (`usb_pd`), I2C (`i2c_controller`, `i2c_transfer`, `i2c_target`), the breakpoints (`i2c_break`, `uart_break`, `usb_break_*`), JTAG (`jtag`), Ethernet and pings (`eth10_tx`, `eth10_rx`, `ping_answer`, `ping_send`, `mdio_sta`) and the flash memory (`spi_controller`).
2. Then the others in the order of the SHA-256 of their key, until at least 40 have been measured.

Of each program one deadline: the first in the order of the table whose run needs no lane and whose effect can be seen at the pads or over SPI, `moves` before the others. A program without one is listed with the reason. Same three runs, same test of right and wrong. If the link is too slow for the words before the deadline, DIV is larger with the same fraction, and the row says so.

## 7. One Link, Four Engines

[link.py](link.py) decides whether one SPI host can serve several programs at once. Clocks follow [host-interface.md](../../docs/host-interface.md) at 5 MHz. 6 clocks of hold after the last SCK are my choice.

| Transfer | Clocks |
|---|---|
| Write 1, 2 words | 682, 1066 |
| Read 1, 2 words | 778, 1162 |
| FIFO_STATUS | 778 |

Deadlines that may be late do not count.

- **Fits:** a simple host is on time at every phase. It serves the programs in turn, or one of them every second turn, and reads FIFO_STATUS first. A second version skips that for programs that keep their own time.
- **Does not fit:** the wire can ask for more than the link carries, even for a host that knows the future and never asks. It pays 384 clocks a word, and 286 or 382 when it changes to another program.
- **Open:** neither is shown.

[sets.json](sets.json) has the sets of the demos and of `testbench/`, and [link_predictions.json](link_predictions.json) has those and all pairs.

I measure 14 sets, 6 that fit and 8 that do not. They come from 13 programs, chosen by me because I can build the other end of their wire. Sets of 2 to 4 with room are sorted by the SHA-256 of their names. I take the first ones at the edge: a set that fits stops fitting when any program of the 13 is added, or has four already, and a set that does not fit is no longer shown not to fit when any program is left out. No two sets with the same answer have the same programs with deadlines.

Each set runs on the RTL from four start phases, those that fit with the host above, the others with the earliest deadline first. Wrong is a late edge or bit at a pad, a lost or wrong word, RX_OVERFLOW or TX_DROP. Sets that fit must show none, the others at least one in every phase.

## 8. Planted Faults

I plant 300 changed programs and 100 changed certificates with `faults.py`. I draw from the programs with a certificate of at most 1,000 states in which no register was forgotten (114 of 161). Fault *n* has its own generator, seeded with `ontime faults 1 program n` or `ontime faults 1 certificate n`. It draws the program, then a kind that fits, then the place. Repeated ones are drawn again.

- **Programs:** a delay, a jump target, the number of a `SET` or of the ALU, or the count of an `OUT` or `IN` changed by 1. A condition, the level of a `WAIT` or a side-set bit turned round. `block` and `noblock` exchanged. DIV plus 1/256. Two neighbours exchanged.
- **Certificates:** a time, an entry, a deadline, a state, a bit, a next state, a poll, a constant, a loose store, a setting or a pad changed, added or removed.

The checker notices if it rejects the old certificate with the new program, or the changed certificate. The tool notices if `since_wait`, the deadlines, the waits with their timeouts or the polls differ, or if it refuses.

For each miss, both programs run in the same random worlds on the golden model. The script puts it into one of these: never executed, equivalent, only data changes, waits for the other level, in another table, no table for it, inside a range, other order of the same times, not reached, MISSED. In five of them a time can change, and these are counted separately. MISSED is a bug: the model contradicts a table.

## 9. What I Expect

- At least 140 programs are followed completely. If fewer than 100 are, the sentence of the goal is not used.
- All deadlines whose shortest way is found are right. Where the shortest way is not found, the deadline is a safe bound and not exact.
- All answer times lie in their ranges.
- At least one program breaks its protocol in silence when the host is late, in a way that its README does not say.

## 10. Changes After the Push

**2027-01-01, a longer search.** [witness.py](witness.py) looks for more ways and for more time than in the commit of the rules: the start in a listed state may also take a longer way. No definition and no prediction changed.

**2027-01-01, the measurement on the model, after its first run.** The first run called 14 of 902 predictions wrong, all of the kind `moves`: the program waited one tick, as predicted, but no edge moved. It also put 7 answer times out of their range and failed to run 66 deadlines. The predictions stay as they are. These six faults were in [measure.py](measure.py) and [scenarios.py](scenarios.py):

1. The run stopped at the next wait, two clocks before the side-set edge of that wait was at the pad (`dcf77_source`, `jtag`).
2. The inputs stood still behind the deadline. `qi_tx` inverts what it reads from its own pad, so it made no edge.
3. The data found by z3 led to a way without an edge. Now other bits of the same words are tried until an edge follows (`i2c_transfer`, `ade77xx_spi`, `spi_stream_mode1`).
4. A wait with a time limit ended by itself before the edge came, and that was taken for an answer (`sae_j1850_vpw_tx`, `swim_host`).
5. A scenario that looks at an empty FIFO before the first word ended with an error.
6. The time of an answer was taken where the instruction ran, also if it wrote the level that was there already (`swim_host`).

The third one makes a prediction `moves` weaker than it sounds: an edge moves for some data, not for all. The first results stay in [first_model_results.json](first_model_results.json), and the page gives both numbers.

**2027-01-01, the planted faults.** `faults.py` was not in the commit of the rules, only what it does. After the first results its text for "other order" was corrected, and "not reached" got a list of its own, because it is open and not a fault of the tool. The run was repeated, and every fault, verdict and category stayed the same. The page also counts two more tables of times now. Both numbers are there.

**2027-01-01, before the run: the 1,000 random protocols.** [random_protocols.py](random_protocols.py) takes the programs that the compiler made for the [random protocols](../../docs/random-protocols/README.md), a sender and a receiver for each. It starts no new round. Each program is followed and its certificate checked as above. A protocol counts if both certificates are accepted, if the sender stands still for the host in one place only, which is between two frames, and if the lane has bits until the end of each frame, on the longest way between any two places that feed it. Data behind the code counts as unknown. I expect this for all 927 that run. I had tried the script on the first six before I wrote this down, and they passed.

**2027-01-01, after the first run of the random protocols.** I had expected all 927 to pass, and 925 did. Protocols 714 and 977 were called wrong, because their lane could seem to run empty 11 clocks and 1 clock too early. The fault was in my check. It looked at each two places that feed the lane alone, and forgot the bits that are still in the queue from before: 28 and 27 bits of the header. The check now carries the queue along every way, never more than its 32 bits, and starts with an empty one. [test_random.py](test_random.py) shows that it still notices a frame with a gap. The rows of the two are kept in [random_first_results.json](random_first_results.json), and both numbers are on the page. Then all 1,000 ran again.

**2027-01-01, `maple_rx` is repaired (FV-91).** It has one instruction more, so its certificate, its lines and its settings are new. The one deadline that was predicted for it stays at 519 clocks, and measured again it is right. No other prediction changed. Four of the 400 planted faults were drawn for the program as it was ([faults.json](faults.json)). They stay as they were noticed then.
