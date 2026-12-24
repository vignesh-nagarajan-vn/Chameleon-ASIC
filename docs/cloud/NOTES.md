# Notes of the cloud session

Branch `cloud/firmware-checks`, started 2026-12-24 17:13 UTC. New files only.
All results are simulations.

## Done

- C: `programs/pocsag` and `programs/ook_sensor` with chip tests. Judges
  multimon-ng and rtl_433.
- B: judges in `test/judges/` for infrared, Modbus, RC codes, Morse and DALI.
- D: `test/realrate/run.py`, 11 slow protocols at their real rate.
- CF-1: `modbus` can answer a request too early at the real rate.
  `test/test_cross_modbus_reply_chip.py`.

## Next

- A: baseline, control, sample, run of `scripts/mutate_firmware.py`, then the
  survivors and `docs/mutation-firmware.md`.
- B: `docs/second-judges.md`.
- E: more seeds, `docs/seed-runs.md`.
- `docs/cloud/MERGE.md` and the last checks.
