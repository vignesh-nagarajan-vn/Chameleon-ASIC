# The random tests with more seeds

Many chip tests draw their data from a fixed seed, so every check in CI sends the
same data. This page is about the same tests with other seeds, on unchanged
programs. All of it is simulation (RTL, Icarus).

**12 whole rounds with the seeds 101 to 112: 427 module runs, 1704 tests passed, 2 failed.**
The tests simulated 4.3 s of chip time and took 9.2 hours of
processor time. The round with seed 113 was not finished: 19 of 34 modules. It is in the sums.

## What ran

- **Seeds.** The variable `BLIND_SEED` changes the data of a test. CI leaves it
  at its default, 1.
- **Programs.** 31 of the 37 sealed protocols. `onewire_link`, `sdcard_sd`, `dsi`,
  `tdm_audio`, `cec` and `caliper` are left out, because another session worked
  on them at the same time.
- **Tests.** The second test of each of the 31 protocols, and the first test of
  `sda2506`, `qi` and `rc_encode`. The other 28 first tests have their own fixed
  seeds or fixed data, and `BLIND_SEED` does not change them. They were left out.
- **Order.** A round is all 34 modules with one seed. The next round starts
  when no module of the last one is waiting.

To run it: `python3 scripts/mutate_firmware.py seeds 101 110 --jobs 3`.

## Results

| Test module | Runs | Tests in a run | Failures |
|---|---|---|---|
| [test_cross_am230x_chip](../test/test_cross_am230x_chip.py) | 12 | 4 | 0 |
| [test_cross_aud_chip](../test/test_cross_aud_chip.py) | 12 | 5 | 0 |
| [test_cross_avr_pdi_chip](../test/test_cross_avr_pdi_chip.py) | 12 | 2 | 0 |
| [test_cross_cjtag_chip](../test/test_cross_cjtag_chip.py) | 13 | 3 | 0 |
| [test_cross_dali_chip](../test/test_cross_dali_chip.py) | 12 | 4 | 0 |
| [test_cross_dcf77_chip](../test/test_cross_dcf77_chip.py) | 12 | 2 | 0 |
| [test_cross_dmx512_chip](../test/test_cross_dmx512_chip.py) | 13 | 7 | 0 |
| [test_cross_em4100_chip](../test/test_cross_em4100_chip.py) | 12 | 3 | 0 |
| [test_cross_em4305_chip](../test/test_cross_em4305_chip.py) | 13 | 5 | 0 |
| [test_cross_i2s_chip](../test/test_cross_i2s_chip.py) | 13 | 3 | 0 |
| [test_cross_ir_nec_chip](../test/test_cross_ir_nec_chip.py) | 13 | 3 | 0 |
| [test_cross_ir_rc5_chip](../test/test_cross_ir_rc5_chip.py) | 13 | 3 | 0 |
| [test_cross_ir_rc6_chip](../test/test_cross_ir_rc6_chip.py) | 12 | 3 | 0 |
| [test_cross_ir_sirc_chip](../test/test_cross_ir_sirc_chip.py) | 12 | 2 | 0 |
| [test_cross_lin_chip](../test/test_cross_lin_chip.py) | 13 | 5 | 0 |
| [test_cross_mdio_chip](../test/test_cross_mdio_chip.py) | 13 | 4 | 0 |
| [test_cross_microwire_chip](../test/test_cross_microwire_chip.py) | 13 | 3 | 0 |
| [test_cross_modbus_chip](../test/test_cross_modbus_chip.py) | 13 | 6 | 0 |
| [test_cross_morse_chip](../test/test_cross_morse_chip.py) | 13 | 5 | 0 |
| [test_cross_pjdl_chip](../test/test_cross_pjdl_chip.py) | 12 | 9 | 0 |
| [test_cross_qi_chip](../test/test_cross_qi_chip.py) | 13 | 4 | 0 |
| [test_cross_rc_encode_chip](../test/test_cross_rc_encode_chip.py) | 13 | 3 | 0 |
| [test_cross_sae_j1850_vpw_chip](../test/test_cross_sae_j1850_vpw_chip.py) | 12 | 4 | 0 |
| [test_cross_sda2506_chip](../test/test_cross_sda2506_chip.py) | 13 | 3 | 0 |
| [test_cross_sdq_chip](../test/test_cross_sdq_chip.py) | 13 | 5 | 0 |
| [test_cross_sle44xx_chip](../test/test_cross_sle44xx_chip.py) | 12 | 2 | 0 |
| [test_cross_swim_chip](../test/test_cross_swim_chip.py) | 12 | 4 | 0 |
| [test_cross_t55xx_chip](../test/test_cross_t55xx_chip.py) | 12 | 6 | 0 |
| [test_cross_tlc5620_chip](../test/test_cross_tlc5620_chip.py) | 13 | 4 | 2 |
| [test_cross_usb_pd_chip](../test/test_cross_usb_pd_chip.py) | 12 | 6 | 0 |
| [test_cross_wiegand_chip](../test/test_cross_wiegand_chip.py) | 12 | 6 | 0 |
| [test_qi_chip](../test/test_qi_chip.py) | 13 | 3 | 0 |
| [test_rc_encode_chip](../test/test_rc_encode_chip.py) | 13 | 3 | 0 |
| [test_sda2506_chip](../test/test_sda2506_chip.py) | 13 | 2 | 0 |

## The failures

All failures are one fault, **FV-54**: `cross_tlc5620_dac_ldac_near_clk` with the
seeds 103 and 107. It is a fault of the program, not of the test. The test moves
LDAC at a random bit of each frame. When LDAC fell up to 170 ns before the
last clock edge, `tlc5620_dac` handled LDAC first and looked at LOAD again only
about 1 us after CLK fell. A LOAD pulse of 250 ns, the shortest of the data sheet, was
over by then, and the host never heard of the frame. The default seed does not
draw this case. The drawn times of the seeds 101 to 113 were listed: only the two
seeds that fail have a fall of LDAC that close to the last edge.

[test_cross_tlc5620_load_chip.py](../test/test_cross_tlc5620_load_chip.py) shows
it with fixed times and in a sweep. The program is fixed now. The runs on this page
used the version before
([firmware-verification.md](firmware-verification.md)).

## What it does not show

- Not every test in these modules draws random data. A test with fixed data ran
  the same way in each round.
- Random data finds faults that depend on the data. Where a test has fixed
  times, these runs say nothing about other times.
- The rounds show that the tests are not tuned to one seed. They do not make up
  for a case that no test has.
