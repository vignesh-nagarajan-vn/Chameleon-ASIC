# Handoff

For an agent session that starts with no memory of this project. Written 2026-12-22 by the coordinator session. Read this page, then `CLAUDE.md`, then [PLAN.md](PLAN.md) sections 14 and 16. If this page and PLAN disagree, PLAN is right.

## Where It Stands

<!-- status: begin -->
**In progress at 18:30 UTC.** The sealed list is open and its 37 protocols are being written by nine sessions on the branches `ws-sealed-1` to `ws-sealed-8` and `main` (D-43). The result is in [prereg.md](prereg.md) section 6 once the runs on `main` are read.
<!-- status: end -->

- **Hardware: finished and frozen.** Tag `rtl-freeze-2` on `4f2eff7`. `git diff rtl-freeze-2 -- hw src` must stay empty. Layout, timing, precheck, gate level, equivalence and IR drop are done ([evidence.md](evidence.md)).
- **Firmware, model, proofs, demos, write-up, README, playground: done**, apart from what is listed below.
- **Deadline.** Submission-ready by Dec 31. Submit when Jane Street posts the form, by 2027-01-16. The hard deadline is 2027-01-18 AoE.

## Rules That Are Easy to Break

1. **No session changes `hw/` or `src/` now.** The list is public, so every new session can have seen it. A real hardware bug is logged as B-xx in [ai-log.md](ai-log.md) and goes to the owner.
2. **Commits** are authored as `Vignesh Nagarajan <nrvignesh08@gmail.com>` with no AI trailer (D-11), even if a tool asks for one. A fresh cloud container has another default identity, so pass `git -c user.name=... -c user.email=...` every time.
3. **Nobody types a sealed-list result.** `scripts/blind_score.py` writes prereg.md section 6 from CI runs on `main`. A change to a program, its test, `test/test.py`, `test/tb.v` or four files in `tools/chameleon/` voids the saved result until both workflows have run again.
4. **Nothing leaves the list.** "Failed" needs a reason: a chip limit, or a decoder bug shown against the standard. Lack of time is "unfinished".
5. **`docs/evidence.md` and the tables** in `lane-matrix.md`, `rates.md` and prereg.md section 6 are written by scripts. Do not edit them by hand.
6. **Prose:** short sentences, no em dashes, no marketing words, every number with a source.
7. Do not name other competition entries in public files (rule 14 in PLAN section 13).

## Work Left, in Order

### 1. Sealed-list protocols that have not passed

<!-- open: begin -->
See prereg.md section 6. This list is filled in when the parallel run ends.
<!-- open: end -->

For each one, in list order:

- Follow [worker-brief.md](prereg/worker-brief.md) and [programs/_template](../programs/_template). It has the pass criteria, the time limits and the traps.
- Test around the frame, not only in it ([adding-a-protocol.md](adding-a-protocol.md) step 4).
- Run `scripts/check.sh`, push to `main`, then run both levels in CI and score:

```bash
gh api -X POST repos/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/blind.yaml/dispatches -f ref=main -f 'inputs[modules]='
```

```bash
python3 scripts/blind_score.py --fetch
```

The RTL level needs nothing: `test.yaml` runs on every push to `main`. The main attempt ends on Dec 29; protocols may be added until Jan 16.

### 2. After the last protocol

- Update the counts in `README.md`, `docs/writeup.md` (summary, section on the sealed list, protocol table, section on limits), `CLAUDE.md` and `AGENTS.md` (the two mirror each other), `demos/video/SCRIPT.md` section 6 and PLAN section 16.
- `python3 scripts/evidence.py --fetch`, then `--check`.
- `python3 scripts/figures/writeup.py` for the program sizes and the timeline.
- Rebuild the post on the owner's site. It is made from `docs/writeup.md` by `scripts/build_blog.py` in the owner's site repository, which has its own rules.

### 3. The owner's part

- Read the write-up.
- Accept or change the provisional decisions D-37, D-38 and D-40 to D-43 (PLAN section 14).
- Record the voice for the video ([SCRIPT.md](../demos/video/SCRIPT.md)). Section 6 needs the final count.
- Decide on `claude/h1-usb-bridge`, an older version of the Linux USB demo. `main` has the newer one. Recommendation: delete it.
- Delete the merged branches (below).
- Submit through the form when it is posted.

### 4. Before submitting

Work through PLAN section 17. On the final commit: `test`, `check` and the `gds` workflow green, and the precheck passed. The `gds` workflow runs on manual dispatch and takes hours. Check the Tiny Tapeout action tag again, because the shuttle can move it.

### 5. Nice to have

- Figure F13, capture and replay as a waveform. It is the only planned figure that does not exist.
- A second, independent test of the USB demo firmware (`demos/usb/firmware/`). It is the only firmware from before the opening without one. The sealed-list programs have none either.
- FV-03 and FV-11 in [firmware-verification.md](firmware-verification.md) are known limits, not work items.

## Branches

| Branch | State |
|---|---|
| `main` | Everything |
| `ws-sealed-1` to `ws-sealed-8` | Sealed-list workers. Delete once merged; check first that nothing unmerged is on them |
| `ws-firmware-verif`, `ws-eth-rx`, `ws-board`, `ws-coverage`, `verif-xbar-spi` | Content is on `main`. Safe to delete. Never merge the tip of `ws-coverage`: it has a commit with the wrong author |
| `claude/epic-ramanujan-i0uvej`, `claude/gallant-bell-f74qaw` | Layout experiments. The result is in D-38. Safe to delete |
| `claude/distracted-nobel-4fdec7` | One line in PLAN about an older layout run. Safe to delete |
| `claude/h1-usb-bridge` | Not merged. The owner decides |

Cloud sessions cannot push tags or delete branches here. Those are the owner's steps.

## Practical Notes

- A full `scripts/check.sh` takes over 23 minutes on 4 cores. Run one at a time on a machine. `scripts/check_jobs.py --only REGEX` runs a part.
- The `test` workflow uses four runners at once. `blind.yaml` uses one per protocol. About 20 jobs run at the same time.
- In a cloud container, `gh` works only as `gh api` (REST).
- Session history and who did what: [ai-log.md](ai-log.md).
