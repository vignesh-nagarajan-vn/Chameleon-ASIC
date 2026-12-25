# Intel MCS-48 external program memory

Public draw #7, group (a). All words are new.

| Role | Programs |
| --- | --- |
| Program memory of an 8048 or 8035 (1 KB in the chip's SRAM) | `mcs48_rom_data.cham`, `mcs48_rom_control.cham` |
| CPU side, to read out a memory | `mcs48_cpu_data.cham`, `mcs48_cpu_control.cham` |

Each role takes two engines, because the bus has 14 lines and an engine has 8 pins.
The output enable of all data pads comes from the control engine, so the bus opens and
closes with PSEN_N in about 100 ns.

Source: the Intel MCS-48 user's manual, bus timing of the 8048, known from general use.
Not opened in this session.

Limits:

- The chip has 13 inputs, so the memory role has no A11. It sees 2 KB of address space.
- An engine samples the address up to 200 ns after ALE falls, but an 8048 at 6 MHz
  holds it for 80 ns only. So the host sets the glitch filter of the eight data pads to
  8 clocks. It delays them by 133 ns against ALE. The test has 150 ns of setup and
  80 ns of hold.
- Only program fetches. RD_N, WR_N and the ports of the bus are not handled.
