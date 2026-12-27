# Layout Margin

What the open warnings of the layout to submit mean, and how much worse its wires may be.

Made by `scripts/layout_margin.py` from [run 51751824255](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51751824255). Do not edit. That run is a repeat of the layout to submit, with the same netlist ([netlist checks](netlist-checks.md#layout-to-submit)).

The script runs static timing again on the final netlist and the extracted wires, with OpenSTA. It gives the same worst slacks as the flow (+0.890 ns setup, +0.091 ns hold). All numbers include 0.25 ns of clock uncertainty.

## The Warnings

| Warning | Count | Where | Least setup slack there (slow corner) | Least hold slack there (fast corner) |
|---|---|---|---|---|
| Capacitance | 7 | All on data outputs of the SRAM | 5.56 ns | 2.37 ns |
| Slew | 32 | Logic, slow corner only | 1.17 ns | 0.84 ns |
| Fanout | 5 | 11 loads at most, the limit is 8 | 1.84 ns | 0.21 ns |
| Magic overlap | 23 | One row over the SRAM | no timing | no timing |
| Power grid | 12,859 | Before the stripes are finished; 17 in the final layout | no timing | no timing |

**Capacitance.** The SRAM's delay table ends at 64 fF. The worst of these outputs drives 95 fF, so the tool extrapolates. At the slope of the end of the table that is 0.06 ns. The paths have 5.6 ns to spare.

**Slew.** The library describes edges of up to 2.51 ns. The slowest one here takes 3.21 ns, and the delay behind it is extrapolated too. The error on any of these paths would have to be larger than 1.17 ns to matter.

**Magic overlaps.** The SRAM has two supply pins in each power column, `VDD!` and `VDDARRAY!`, with a gap between them. Its abstract view blocks Metal4 in that gap. Our stripes cross it on purpose, to feed both pins. LVS sees the SRAM as a black box, and a design rule check accepts metal that merges, so neither would notice a short to another signal there. So the script opens the SRAM's own layout. 17 stripes join `VDD!` to `VDDARRAY!`. No Metal4 of ours touches anything in the SRAM except its supply pins, never a supply and ground together, and no via of ours lands inside it.

**Power grid.** The flow checks that every supply shape is connected, but it does so before the step that draws the stripes over their full length. That gives 12,859 warnings. The script runs the same check (OpenROAD, `check_power_grid`) on the final layout. Nothing is unconnected, on either net. The check still names 17 shapes on VPWR. They are the 17 stripes of the paragraph above, where they cross the gap between `VDD!` and `VDDARRAY!`.

## Worse Wires

The flow has one set of wire resistances and capacitances for this PDK, the nominal one. Real wires vary. Here every wire of the chip gets the same factor on both.

| Corner | Wires | Setup slack | Hold slack | Highest clock |
|---|---|---|---|---|
| Slow (1.08 V, 125 °C) | x 1 | +0.89 ns | +0.585 ns | 63.4 MHz |
| Slow (1.08 V, 125 °C) | x 1.05 | +0.42 ns | +0.586 ns | 61.6 MHz |
| Slow (1.08 V, 125 °C) | x 1.1 | -0.05 ns | +0.586 ns | 59.8 MHz |
| Slow (1.08 V, 125 °C) | x 1.2 | -0.97 ns | +0.586 ns | 56.7 MHz |
| Typical (1.20 V, 25 °C) | x 1 | +6.69 ns | +0.272 ns | 100.2 MHz |
| Typical (1.20 V, 25 °C) | x 1.4 | +4.37 ns | +0.267 ns | 81.3 MHz |
| Fast (1.32 V, -40 °C) | x 0.8 | +10.84 ns | +0.098 ns | 171.6 MHz |
| Fast (1.32 V, -40 °C) | x 1 | +10.10 ns | +0.091 ns | 152.2 MHz |
| Fast (1.32 V, -40 °C) | x 1.2 | +9.37 ns | +0.081 ns | 137.0 MHz |

**What it says.** In the slow corner the chip keeps 60 MHz with wires up to about 9% worse than nominal. At 20% worse it would run at 57 MHz there. In the typical corner 4.4 ns are left with wires 40% worse. Hold is met in every run.

If a chip came out that slow, its clock can go down. Most programs then need another divider. 10BASE-T needs 60 MHz as it is written.

## What This Leaves Out

- Coupling between wires (crosstalk), and wires that vary against each other.
- Variation between cells on one die, beyond the clock uncertainty.
- The SRAM's fast corner is characterized at -55 °C, the cells' at -40 °C.
- The [supply drop](ir-drop.md) has its own page.
