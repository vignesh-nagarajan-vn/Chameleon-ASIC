# What Is Left

Written 2026-12-28. Everything else is done or runs by itself. This list has only what the owner has to do, in this order. The deadline is 2027-01-18, 11:59 pm AoE, and the plan is to submit by 2027-01-16.

| # | What | Time |
|---|---|---|
| 1 | **Read the [write-up](writeup.md)** and change what does not sound like you. After a change: the last line of a paragraph should fill two thirds of the width, and the limit is 2,900 words (D-80). It was rebuilt on 2026-12-29 and opens with flexibility now (D-79), and the long one is behind it as the [full version](writeup-full.md). It says in the first person what went wrong and what you learned from it: check that you would say it so | 25 min |
| 2 | **Record the voice** for the video, eight files, `demos/video/voice/1.wav` to `8.wav`, from the [script](../demos/video/SCRIPT.md). It changed on 2026-12-28: files 3 and 8 now speak of the FPGA boards. On 2026-12-29 file 7 got a smaller number of random clocks, more than seventy million, in the film too. Then `python scripts/video/assemble.py` | 45 min |
| 3 | **Watch the video, upload it**, and add the link to the YouTube button at the top of the README, the write-up and its [full version](writeup-full.md) (a comment marks the place in each) and to the comments of the [form](submission-form.md) | 30 min |
| 4 | **Send the seven sigrok reports**, or some of them, or decide not to. They are on your computer in `.bench/sigrok/`, with a page that gives the steps. [decoder-faults.md](decoder-faults.md) must say what was sent | 2 h |
| 5 | **Rule on the provisional decisions** in [PLAN.md](PLAN.md) section 14: D-57, D-58, D-60 to D-62 and D-69 to D-71. The last three are bugs of Zephyr as the answer key, the film without sound, and the strict score of 6 of 18 on the first page | 20 min |
| 6 | **Rebuild the blog post, only if the write-up changes again.** It was rebuilt on 2026-12-29 from the short write-up. The command is in `.bench/blog/README.md`, or ask a session | 10 min |
| 7 | **Publish at [Zenodo](https://zenodo.org), in two versions** (D-81). *On 2026-12-29:* open the draft with the DOI 10.5281/zenodo.25703353 and publish version 1.0, with the files of the tag `zenodo-v1`. If you delete the draft, the DOI is lost. Then give a session the DOI for all versions, which Zenodo shows on the page of the record. It goes into the badges and into [CITATION.cff](../CITATION.cff). *After step 8:* open the record and press "New version". Upload the source archive of the final tag, the GDS from the `gds` run of that tag, the PDF and the checksums, set the version and the date, and publish before step 9. The badges then lead to it by themselves, so nothing changes in the repository. Ask a session for the files and the text | 30 min, twice |
| 8 | **Tag the final commit** with a name that starts with `harden-`. That starts the `gds` workflow. Wait until `gds`, `precheck` and `gl_test` are green | 10 min, then about 4 h of waiting |
| 9 | **Fill in the form** from [submission-form.md](submission-form.md): email, country, terms, and the tag and the run from step 8. Save the confirmation | 30 min |

## Before Step 8

A session can do this part. Ask for it.

- `test`, `check`, `proofs`, `demos`, `real bugs`, `playground` and `testbench` are green on the commit.
- `python3 scripts/evidence.py --fetch`, and the numbers of the write-up, the README and the form agree with [evidence.md](evidence.md).
- `git diff rtl-freeze-2 -- hw src` prints nothing.
- The Tiny Tapeout action tag `ttihp27a` still brings LibreLane 3.1.0. If it moved, section 6 of the write-up and the table in section 8 of its full version need the numbers of the last run.
- One more search for another entry that goes from a byte on a wire to a line of code. The last one was on 2026-12-29, at 10:20 UTC, and found none.
- Section 17 of [PLAN.md](PLAN.md).
