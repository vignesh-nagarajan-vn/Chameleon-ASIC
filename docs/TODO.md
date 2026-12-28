# What Is Left

Written 2026-12-27. Everything else is done or runs by itself. This list has only what the owner has to do, in this order. The deadline is 2027-01-18, 11:59 pm AoE, and the plan is to submit by 2027-01-16.

| # | What | Time |
|---|---|---|
| 1 | **Read the [write-up](writeup.md)** and change what does not sound like you. After a change: the last line of a paragraph should fill two thirds of the width, and the limit is 4,900 words. It now says in five places what went wrong and what you learned from it: check that you would say it so | 45 min |
| 2 | **Record the voice** for the video, eight files, `demos/video/voice/1.wav` to `8.wav`, from the [script](../demos/video/SCRIPT.md). Then `python scripts/video/assemble.py` | 45 min |
| 3 | **Watch the video, upload it**, and add the link to the README, to the badge at the top of the write-up (a comment marks the place) and to the comments of the [form](submission-form.md) | 30 min |
| 4 | **Send the seven sigrok reports**, or some of them, or decide not to. They are on your computer in `.bench/sigrok/`, with a page that gives the steps. [decoder-faults.md](decoder-faults.md) must say what was sent | 2 h |
| 5 | **Rule on the provisional decisions** in [PLAN.md](PLAN.md) section 14: D-57, D-58, D-60 to D-62 and D-69 to D-71. The last three are new: bugs of Zephyr as the answer key, the film without sound, and the strict score of 6 of 18 on the first page | 20 min |
| 6 | **Rebuild the blog post** from the final write-up, in the repository of your website. A small patch and the three commands are ready in `.bench/blog/README.md` | 15 min |
| 7 | **Reserve a DOI at [Zenodo](https://zenodo.org).** Log in, start a new upload and choose ["Get a DOI now"](https://help.zenodo.org/docs/deposit/describe-records/reserve-doi/), but do not publish yet. Do not delete the draft, or the DOI is lost. Then a session puts the badge at the top of the README and the write-up, where a comment marks the place, so it is in the commit that the judges see. After step 8, upload the archive of the tag and the GDS, and publish before step 9: until then the badge leads nowhere. What is published stays public for good. Ask a session for the description and the list of files | 30 min |
| 8 | **Tag the final commit** with a name that starts with `harden-`. That starts the `gds` workflow. Wait until `gds`, `precheck` and `gl_test` are green | 10 min, then about 4 h of waiting |
| 9 | **Fill in the form** from [submission-form.md](submission-form.md): email, country, terms, and the tag and the run from step 8. Save the confirmation | 30 min |

## Before Step 8

A session can do this part. Ask for it.

- `test`, `check`, `proofs`, `demos`, `real bugs`, `playground` and `testbench` are green on the commit.
- `python3 scripts/evidence.py --fetch`, and the numbers of the write-up, the README and the form agree with [evidence.md](evidence.md).
- `git diff rtl-freeze-2 -- hw src` prints nothing.
- The Tiny Tapeout action tag `ttihp27a` still brings LibreLane 3.1.0. If it moved, the table in section 7 of the write-up needs the numbers of the last run.
- One more search for another entry that goes from a byte on a wire to a line of code. The last one was on 2026-12-27, at 18:00 UTC.
- Section 17 of [PLAN.md](PLAN.md).
