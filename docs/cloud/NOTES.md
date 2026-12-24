# Notes of the cloud session

Branch `cloud/firmware-checks`, started 2026-12-24 17:13 UTC. New files only.
All results are simulations.

## Done

- C: `programs/pocsag`, `programs/ook_sensor` and `programs/ax25` with chip
  tests. Judges multimon-ng and rtl_433.
- B: judges in `test/judges/` for infrared, Modbus, RC codes, Morse and DALI,
  and [second-judges.md](../second-judges.md).
- D: `test/realrate/run.py`, 11 slow protocols at their real rate,
  [real-rate.md](../real-rate.md).
- CF-1: `modbus` can answer a request too early at the real rate.
  `test/test_cross_modbus_reply_chip.py`.
- CF-2: `dali_controller` can miss that two gears answered.
  `test/test_cross_dali_overlap_chip.py`.
- A: baseline, control and sample of `scripts/mutate_firmware.py`.

## Next

- A: the run over the 330 changes, a verdict for each survivor, tests for the
  holes, `docs/mutation-firmware.md`.
- E: more seeds, `docs/seed-runs.md`.
- [MERGE.md](MERGE.md): fill in the numbers. Then the last checks.
