# What Is Left

Written 2026-12-28, updated 2027-01-01. The write-up is approved. Seventeen decisions are provisional in the decision log: D-92 to D-94 about the board kit, and D-96 to D-109 of 2027-01-01, about late hosts, the author of a byte and the new demos, in [PLAN.md](PLAN.md#14-decision-log): say no if you disagree. Everything else is done or runs by itself. This list has only what the owner has to do, in this order. The deadline is 2027-01-18, 11:59 pm AoE, and the plan is to submit by 2027-01-16.

| # | What | Time |
|---|---|---|
| 0 | **Say yes or no to D-97:** the faults that a late host shows stay as they are (D-96). [formal/ontime](../formal/ontime/README.md#what-it-found) lists 26 places. They are in 21 program folders, 11 of these are of the sealed list, and a repair voids their score until `blind` has run again. Since 2027-01-01 the README of each program says what the host has to do and by when. One more fault, in `maple_rx`, needed no late host and is repaired (FV-91). So the default is to leave it at that. The other choice is to repair some of the 26 | 15 min |
| 1 | **Record the voice** for the video, eight files, `demos/video/voice/1.wav` to `8.wav`, from the [script](../demos/video/SCRIPT.md). It changed on 2026-12-30: files 3, 5 and 8 are new, with the real boards, the real cable and the bugs that others made (D-88). On 2026-12-31 files 2, 6 and 8 changed: two sentences each in 2 and 6, one in 8, and one in 5, about the bugs of others on a board. File 7 says more than eighty million clocks. **On 2027-01-01** files 5 and 8 changed again, and 7 had a wrong number: eighty-three faults are fixed. Then `python scripts/video/assemble.py` | 45 min |
| 2 | **Watch the video, upload it**, and add the link to the YouTube button at the top of the README, the write-up and its [full version](writeup-full.md) (a comment marks the place in each) and to the comments of the [form](submission-form.md) | 30 min |
| 3 | **Send the seven sigrok reports**, or some of them, or decide not to. They are on your computer in `.bench/sigrok/`, with a page that gives the steps. [decoder-faults.md](decoder-faults.md) must say what was sent | 2 h |
| 4 | **Rebuild the blog post.** It was rebuilt on 2026-12-30 from the write-up of D-87, and the write-up has changed since. The command is in `.bench/blog/README.md`, or ask a session | 10 min |
| 5 | **Publish the submitted version at [Zenodo](https://zenodo.org/records/25703353)** (D-81). Version 1.0 is out since 2026-12-29 (local time), and the badges carry the DOI of all versions, 10.5281/zenodo.25703352. After step 6, press "New version" on the record, not "Edit". Upload the source archive of the final tag, the GDS from the `gds` run of that tag, the PDF and the checksums, set the version and the date, and publish before step 7. The badges then lead to it by themselves, so nothing changes in the repository. `scripts/release.sh TAG VERSION` makes the files. Ask a session for the text | 30 min |
| 6 | **Tag the final commit** with a name that starts with `harden-`. That starts the `gds` workflow. Wait until `gds`, `precheck` and `gl_test` are green | 10 min, then about 4 h of waiting |
| 7 | **Fill in the form** from [submission-form.md](submission-form.md): email, country, terms, and the tag and the run from step 6. Save the confirmation | 30 min |

## Before Step 6

A session can do this part. Ask for it.

- `test`, `check`, `proofs`, `demos`, `real bugs`, `playground` and `testbench` are green on the commit.
- `python3 scripts/evidence.py --fetch` (the cloud session of 2027-01-01 could not reach the files of the runs, so the links are older), and the numbers of the write-up, the README and the form agree with [evidence.md](evidence.md).
- `git diff rtl-freeze-2 -- hw src` prints nothing.
- The Tiny Tapeout action tag `ttihp27a` still brings LibreLane 3.1.0. If it moved, section 7 of the write-up (cells) and the table in section 8 of its full version need the numbers of the last run.
- One more search for another entry that goes from a byte on a wire to a line of code. The last one was on 2026-12-29, at 10:20 UTC, and found none.
- Section 17 of [PLAN.md](PLAN.md).
