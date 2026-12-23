# Handoff

For an agent session that starts with no memory of this project. Written 2026-12-22 by the coordinator session. Read this page, then `CLAUDE.md`, then [PLAN.md](PLAN.md) sections 14 and 16. If this page and PLAN disagree, PLAN is right.

## Where It Stands

**The sealed list is built and scored: 37 of 37 pass** at RTL and gate level ([prereg.md](prereg.md) section 6). None failed, none is unfinished. The parallel workers have stopped.

**Look at this first.** At 22:32 UTC the full check (`check.yaml`: formal, lockstep and all tests in one job) was still running on the scored commit ([51175648487](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51175648487)) and on the next one, which adds the cross tests ([51180539889](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51180539889)). Every RTL and gate-level chip test had already passed in the other two workflows. If a check is red, fix that before anything else. If the second one hits its limit of 120 minutes, split the job as in `test.yaml`.

- **Hardware: finished and frozen.** Tag `rtl-freeze-2` on `4f2eff7`. `git diff rtl-freeze-2 -- hw src` must stay empty. Layout, timing, precheck, gate level, equivalence and IR drop are done ([evidence.md](evidence.md)).
- **Firmware, model, proofs, demos, write-up, README, playground: done**, apart from what is listed below.
- **Deadline.** Submission-ready by Dec 31. Submit when Jane Street posts the form, by 2027-01-16. The hard deadline is 2027-01-18 AoE.

## Rules That Are Easy to Break

1. **No session changes `hw/` or `src/` now.** The list is public, so every new session can have seen it. A real hardware bug is logged as B-xx in [ai-log.md](ai-log.md) and goes to the owner.
2. **Commits** are authored as `Vignesh Nagarajan <nrvignesh08@gmail.com>` with no AI trailer (D-11), even if a tool asks for one. A fresh cloud container has another default identity, so pass `git -c user.name=... -c user.email=...` every time.
3. **Nobody types a sealed-list result.** `scripts/blind_score.py` writes prereg.md section 6 from CI runs on `main`. A change to a program, its first test, `test/test.py`, `test/tb.v`, `test/blind_bench.py` or four files in `tools/chameleon/` voids the saved result until both workflows have run again.
4. **Nothing leaves the list.** "Failed" needs a reason: a chip limit, or a decoder bug shown against the standard. Lack of time is "unfinished".
5. **`docs/evidence.md` and the tables** in `lane-matrix.md`, `rates.md` and prereg.md section 6 are written by scripts. Do not edit them by hand.
6. **Prose:** short sentences, no em dashes, no marketing words, every number with a source.
7. Do not name other competition entries in public files (rule 14 in PLAN section 13).

## Work Left, in Order

### 1. Score the fixed sealed-list programs again

The ten faults found after the scoring (FV-12 to FV-21 in [firmware-verification.md](firmware-verification.md)) are fixed. Eight programs changed: `tdm_audio`, `t55xx`, `wiegand`, `dmx512`, `tlc5620`, `lin`, `modbus` and `em4305`. If [prereg.md](prereg.md) section 6 shows any of them as unfinished, the steps below are still open. The same steps hold for any later change.

**A change to a program folder or to its test voids that protocol's pass**, a README change included. So collect the fixes in one push, then run both levels again and score:

```bash
gh api -X POST repos/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/blind.yaml/dispatches -f ref=main -f 'inputs[modules]=test_tdm_audio_chip,test_t55xx_chip,test_wiegand_chip,test_dmx512_chip,test_tlc5620_chip,test_lin_chip,test_modbus_chip,test_em4305_chip'
```

```bash
python3 scripts/blind_score.py --fetch
```

The RTL level needs nothing: `test.yaml` runs on every push to `main`. The example names the eight modules of this change; list every one you changed. A gate-level job takes 5 to 20 minutes. Before the push, run `python3 scripts/blind_score.py` and `python3 scripts/evidence.py`: they mark the changed protocols unfinished until the new runs are in. Without that the `check` workflow is red, because the pages are stale. Run `scripts/check.sh` before the push.

### 2. Test the rest a second time

Nine sealed programs have no second test: 1 `sda2506`, 3 `qi`, 12 `mdio`, 20 `sdq`, 24 `swim`, 28 `pjdl`, 32 `dali`, 34 `usb_power_delivery` and 36 `aud`. The brief is [cross-test-brief.md](prereg/cross-test-brief.md). The session that tests a program must not have opened its `.cham` file or its first test. Use more than one `BLIND_SEED`.

Where a standard can be had, compare it with the programs that were written from general knowledge (the "Source" line in each README). 21 of 37 are in that group. Start with `dali`, `lin`, `usb_power_delivery` and `mdio`, whose READMEs name timing limits that were not checked.

### 3. After program changes

- Update the counts in `README.md`, `docs/writeup.md` (summary, section on the sealed list, protocol table, section on limits), `CLAUDE.md` and `AGENTS.md` (the two mirror each other), `demos/video/SCRIPT.md` section 6 and PLAN section 16.
- `python3 scripts/evidence.py --fetch`, then `--check`.
- `python3 scripts/figures/history.py` for the timeline and the picture of the sealed list. Run it after `blind_score.py`.
- Rebuild the post on the owner's site. It is made from `docs/writeup.md` by `scripts/build_blog.py` in the owner's site repository, which has its own rules.

### 4. The owner's part

- Read the write-up.
- Accept or change the provisional decisions D-37, D-38 and D-40 to D-43 (PLAN section 14).
- Record the voice for the video ([SCRIPT.md](../demos/video/SCRIPT.md)). Section 6 has the count.
- Decide on `claude/h1-usb-bridge`, an older version of the Linux USB demo. `main` has the newer one. Recommendation: delete it.
- Delete the merged branches (below).
- Submit through the form when it is posted.

### 5. Before submitting

Work through PLAN section 17. On the final commit: `test`, `check` and the `gds` workflow green, and the precheck passed. The `gds` workflow runs on manual dispatch and takes hours. Check the Tiny Tapeout action tag again, because the shuttle can move it.

### 6. Nice to have

- A second, independent test of the USB demo firmware (`demos/usb/firmware/`). It is the only firmware from before the opening without one.
- FV-03 and FV-11 in [firmware-verification.md](firmware-verification.md) are known limits, not work items.

## Branches

| Branch | State |
|---|---|
| `main` | Everything |
| `ws-sealed-1` to `ws-sealed-8`, `ws-sealed-docs` | Sealed-list workers. All programs and cross tests are on `main`, taken as files, so git may call the tips unmerged. Safe to delete |
| `ws-firmware-verif`, `ws-eth-rx`, `ws-board`, `ws-coverage`, `verif-xbar-spi` | Content is on `main`. Safe to delete. Never merge the tip of `ws-coverage`: it has a commit with the wrong author |
| `claude/epic-ramanujan-i0uvej`, `claude/gallant-bell-f74qaw` | Layout experiments. The result is in D-38. Safe to delete |
| `claude/distracted-nobel-4fdec7` | One line in PLAN about an older layout run. Safe to delete |
| `claude/h1-usb-bridge` | Not merged. The owner decides |

Cloud sessions cannot push tags or delete branches here. Those are the owner's steps.

## Practical Notes

- A full `scripts/check.sh` took over 23 minutes on 4 cores before the 28 cross-test modules were added. Expect longer now. Run one at a time on a machine. `scripts/check_jobs.py --only REGEX` runs a part.
- The `test` workflow uses four runners at once. `blind.yaml` uses one per protocol. About 20 jobs run at the same time.
- In a cloud container, `gh` works only as `gh api` (REST).
- Session history and who did what: [ai-log.md](ai-log.md).
