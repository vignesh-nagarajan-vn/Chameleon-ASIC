# The frozen chip and a real Ethernet part

**State on 2026-12-30, 18:10 UTC: three rehearsals have run on one board, and the run that counts has not.** The rules for it are
written here first. The part [Before the counted run](#before-the-counted-run) says what the rehearsals showed.

This is a build of the frozen design (`src/chameleon.v`, tag `rtl-freeze-2`, not changed) for the Digilent Arty
A7-35T. That board carries an Ethernet PHY, a TI DP83848J. [fpgas.online](https://fpgas.online/) lends such boards
at its site `ps1`, each with a Raspberry Pi. A USB Ethernet adapter of that Pi is cabled to the RJ45 socket of the board.

Between the chip and the PHY there are only wires. The FPGA also gives the PHY its clock of 25 MHz and its reset,
as the board asks for. [top.v](top.v) has two more parts, and neither can change a signal of the PHY: a host port,
through which the programs are loaded over JTAG, and a recorder that counts frames and clocks.

The PHY makes the signals on the cable, and the chip talks to the PHY. So a ping here is not 10BASE-T from the
chip's own pins. That stays simulation ([programs/ping](../../programs/ping/README.md)).

## What runs in the chip

| Engine | Program | Words | Does |
| --- | --- | --- | --- |
| 0 | [mdio_sta](../../programs/mdio/README.md), from the sealed list, unchanged | see there | reads and writes the registers of the PHY |
| 1 | [mii_answer](firmware/mii_answer.cham), with lane 0 | about 230 | receives a frame, checks its FCS, turns an ARP or ping request into its answer in place, makes the ICMP checksum and the FCS |
| 2 | [mii_send](firmware/mii_send.cham) | 44 | sends it |

The host loads the programs. It does not see the frames.

## The parts, and where the facts come from

| Fact | Source |
| --- | --- |
| PHY DP83848J on MII; FPGA XC7A35TICSG324-1L; FT2232H for JTAG; 100 MHz clock on E3 | [fpgas.online, specifications](https://docs.fpgas.online/en/latest/boards/arty-a7/overview/specifications.html), which cites Digilent's board file and manual. Digilent's own site was not reachable for us |
| Pins | Digilent's `Arty-A7-35-Master.xdc`, in their repository `digilent-xdc` |
| ID registers 0x2000 and 0x5C90, the last 4 bits are the revision | TI, SNLS250E, tables 6-11 and 6-12 |
| PHY address 1 with no resistors fitted | the same, section 6.4.4 |
| Reset of 1 us, 3 us until MDIO; 167 ms after power on | the same, section 5.6, T2.2 and T2.1 |
| MII clocks of 2.5 MHz at 10 Mbit/s | the same, table of the MII pins |
| RXD stands still 100 ns before and after RX_CLK rises | the same, T2.12 |
| TXD stands still from 25 ns before TX_CLK falls until it rises | the same, T2.11 |

The place and route used the data of the part `xc7a35tcsg324-1`. The board has the low-power grade `-1L`. The free
tools have no data for that grade.

## In simulation

A model of the PHY ([sim.cpp](sim/sim.cpp)) complains when the chip breaks one of these times.

- 13 of 13 tests pass at 60 MHz ([test_mii.py](sim/test_mii.py)).
- Linux pings the simulated board ([tap.py](sim/tap.py)): 25 of 25, no answer for an address where nobody lives,
  and none of 5 accepted when one planted fault makes the ICMP checksum wrong.
- TXD moves 58 to 150 ns after TX_CLK rises. TI's limits, with its worst clock, are 0 and 165 ns. The delays of
  the FPGA's own pins are not in the model.

The first version of the sender broke TI's time for TXD. The first model had been written from memory, and did not
notice. It was corrected before any board was used.

A request that arrives while the chip makes the FCS of the answer before it is lost. `ping -A` waits for each answer.

## The bitstreams

60 MHz, 9,400 LUTs, 5 block memories. nextpnr reports 62.41 MHz for seed 107 (`chameleon.bit.xz`) and 62.12 MHz for
seed 207 (`chameleon-207.bit.xz`). [SHA256SUMS](SHA256SUMS) lists them. `build.sh bit 107 60` makes the first again. They
are the placements of the first bitstreams, with the pull of one pin turned around ([below](#before-the-counted-run)).

## What counts

Written on 2026-12-30, before any board was used.

1. **Boards.** Every Arty of `ps1` that answers, is free, and whose Ethernet adapter `all.sh look` calls "ours", up to
   three. Before the first counted run, their names are added here and pushed. **On 2026-12-30 that is one board, `pi7`.**
   Six of the nine did not answer (`pi2`, `pi5`, `pi9`, `pi11`, `pi13`, `pi23`). On `pi3` somebody had a capture running on
   the adapter of the Arty, and on `pi21` somebody's program was open, so both were left alone.
2. **MDIO** (`all.sh mdio`), four tests: the two ID registers are 0x2000 and 0x5C9x. Of all 32 addresses only 1
   answers, three times. 100 random values of register 4 read back as written. The link goes down in Linux when the
   chip powers the PHY down, and comes back at 10 Mbit/s when it negotiates again. All four have to pass. It ran in
   the rehearsals too. What counts is one run right before the counted ping.
3. **Ping** (`all.sh count`), one run on each board, with the seed 20270118: 500 different random sizes from 0 to
   1,472 bytes, once each, then 1,000 of 56 bytes and 500 of 1,472 bytes. 2,000 in all. It passes if every one is
   answered and the controls hold.
4. **Controls.** 5 pings to 192.168.0.3 get no answer. With one planted fault in the ICMP checksum, the answers leave
   the chip and Linux accepts none of 5. With the right program again, 5 of 5.
5. **Who judges.** Linux. `ping` uses a ping socket, so the kernel checks the ICMP checksum, and `ping` compares the
   data. The adapter drops a frame with a wrong FCS.
6. **Rehearsals** use other seeds and sizes (`all.sh ping WORD`), and their number is written down.
7. **One run only.** If a counted run fails, it stays here as a failure. A later one after a repair is a second run, and both are shown.

## Before the counted run

- **MDIO passed at its first try on the board,** 4 of 4, with the first bitstream.
- **Then the first try of a ping stopped, before any ping.** The PHY did not answer at address 1. It was at address 0, which also
  isolates it from the MII, and its clocks stood still. After a rest of 6 seconds with the cable up, 7 of 9 starts ended like that.
- **The cause is a pin that this build had left open.** At a reset the PHY takes bit 0 of its address from the pin COL, whose own
  pull-up is weak (TI, SNLS250E, section 4.8). An FPGA pin without a setting pulls down. No simulation had shown this, because
  the model of the PHY always has address 1.
- **The repair is one setting in the bitstream** ([build.sh](build.sh)), and not in the chip. With it, 9 of 9 starts were good after
  the same rest. That test ran on a trial build, in which COL was an input of the design. It reached only 59.6 MHz in 216
  placements, so the pull-up is set after the placement now, and the design is the first one again.
- **Two rehearsals of the ping on the way,** `one` with the first bitstream and a second reset at its start, `two` with the trial build. In
  each, 170 of 170 pings were answered and the controls held. MDIO passed again, 4 of 4.
- **The final bitstream** differs from the first one in two bits of 571,594, the two that make the pull-up. On it 5 of 5 starts
  after the rest were good, MDIO passed 4 of 4, and a third rehearsal, `three`, answered 170 of 170. The run that counts uses it.
- `ethtool` is missing on that Raspberry Pi, so the speed of the link comes from `/sys` now.

## Run it yourself

On the Raspberry Pi of an Arty, after looking whether somebody else is there:

```bash
git clone --depth 1 -b arty https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
cd Chameleon-ASIC/fpga/arty/pi && bash all.sh look
```

`bash all.sh` lists the steps. Nothing is written to a flash memory. The adapter goes into a network namespace of its
own, and [adapter.py](pi/adapter.py) refuses the network port over which the Pi boots.

Without a board: `fpga/arty/build.sh sim`, then `python3 -m pytest -q fpga/arty/sim` and `sudo python3 fpga/arty/sim/tap.py`.
