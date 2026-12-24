# Notes of the cloud session

Branch `cloud/firmware-checks`, started 2026-12-24 17:13 UTC. New files only.
All results are simulations. What a merge needs is in [MERGE.md](MERGE.md).

## Done

- A: `scripts/mutate_firmware.py`, 330 changes and a second sample of 132,
  [mutation-firmware.md](../mutation-firmware.md). 16 test modules
  `test/test_cross_*_mutants_chip.py` for the holes.
- B: judges in `test/judges/` for infrared, Modbus, RC codes, Morse and DALI,
  [second-judges.md](../second-judges.md).
- C: `programs/pocsag`, `programs/ook_sensor` and `programs/ax25` with chip
  tests. Judges multimon-ng and rtl_433.
- D: `test/realrate/run.py`, 11 slow protocols at their real rate,
  [real-rate.md](../real-rate.md).
- E: rounds with new seeds, [seed-runs.md](../seed-runs.md).

## Open findings

- CF-1: `modbus` can answer a request too early at the real rate.
  `test/test_cross_modbus_reply_chip.py`.
- CF-2: `dali_controller` can miss that two gears answered.
  `test/test_cross_dali_overlap_chip.py`.
- CF-3: the DAC side of `tlc5620` can miss a frame when LDAC falls next to the
  last clock edge. `test/test_cross_tlc5620_load_chip.py`.

## Not done

- Two changes of the mutation run have no verdict: m217 (`pjdl_send`) and a089
  (`sle44xx_reader`). The page says why.
- `scripts/check.sh`, the gate level and `scripts/blind_score.py` were not run
  for this branch. MERGE.md says what was.
