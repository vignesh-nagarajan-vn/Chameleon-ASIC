# Brief for the Cross Tests

Given to the eight workers on 2026-12-22, after they had finished their own protocols (D-43 in [PLAN.md](../PLAN.md)). Each worker tests programs that another session wrote. The morning's second reading found 11 faults this way ([firmware-verification.md](../firmware-verification.md)).

| Worker | Tests the programs of | List numbers |
|---|---|---|
| 1 | worker 2 | 6, 14, 22, 30 |
| 2 | worker 3 | 7, 15, 23, 31 |
| 3 | worker 4 | 8, 16, 24, 32 |
| 4 | worker 5 | 9, 17, 25, 33 |
| 5 | worker 6, first session | 10, 18, 26, 34, then 1 |
| 6 | worker 7, first session | 11, 19, 27, 35, then 2 |
| 7 | worker 8, first session | 12, 20, 28, 36, then 3 |
| 8 | worker 1, first session | 5, 13, 21, 29, 37, then 4 |

1. **Independence.** Use the standard, the datasheet or another description of the protocol, the program's README, `docs/isa.md`, `docs/host-interface.md` and the bench. Do not open the `.cham` file or `test/test_<id>_chip.py` of the program you test, and not the RTL. If you have seen one of them, skip that protocol and say so.
2. **What to try.** The places that failed before: two frames queued together and the gap between them, the start after an error or a retry, a frame cut off in the middle, values at the limits, addresses that differ, a short glitch, a slow or fast partner, several seeds. Say which rule of which source each check comes from. A README limit is not a finding.
3. **Tests.** One module `test/test_cross_<id>_chip.py` per protocol, a few seconds each at RTL. Not in `BLIND_TEST_MODULES`: these are not part of the scoring.
4. **Findings.** For each one: list number, what happens, what the source says, the test. A test of an open finding has `expect_fail=True` and turns red when the bug is gone.
5. About 8 minutes per protocol. Short and sharp is better than complete.
