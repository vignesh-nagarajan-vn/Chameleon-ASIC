# Intel MCS-48 external program memory

Public draw #7, group (a). All words are new.

| Role | Programs |
| --- | --- |
| Program memory of an 8048 or 8035 (1 KB in the chip's SRAM) | `mcs48_rom_data.cham`, `mcs48_rom_control.cham` |
| CPU side, to read out a memory | `mcs48_cpu_data.cham`, `mcs48_cpu_control.cham` |

Each role takes two engines, because the bus has 14 lines and an engine has 8 pins.
The output enable of all data pads comes from the control engine, so the bus opens and
closes with PSEN_N in about 100 ns.

Source: [Intel MCS-48 user's manual
9800270D](https://ftp.mirrorservice.org/sites/www.bitsavers.org/components/intel/8048/9800270D_MCS-48_Family_Users_Manual_Jul78.pdf),
A.C. characteristics of the 8048 and 8035-8. Opened and compared on 2026-12-25. The test
had not checked the read time tAD. As a memory the chip answers up to 1.2 us after ALE.
That is too late for a 6 MHz 8048 (950 ns), so the memory test runs at the limits of the
8035-8 with a 3.6 MHz crystal.

Limits:

- The chip has 13 inputs, so the memory role has no A11. It sees 2 KB of address space.
- An engine samples the address up to 200 ns after ALE falls, but an 8048 at 6 MHz
  holds it for 80 ns only. So the host sets the glitch filter of the eight data pads to
  8 clocks. It delays them by 133 ns against ALE. The test has 150 ns of setup and
  80 ns of hold.
- The memory answers up to 1.2 us after ALE. So the CPU can run at 3.6 MHz, not at 6 MHz.
- The memory lets go of the bus up to 200 ns after PSEN_N rises. That is the limit of the
  data sheet (tDR), without margin.
- Only program fetches. RD_N, WR_N and the ports of the bus are not handled.
