# Handover: Learning a Protocol From the Wire

**Taken over on 2026-12-28:** both versions of the write-up, the plan, the log, the limits and the evidence page have it, and the owner decided D-72. What follows is the handover as it was written.

## The Sentence

> A public random number invented 1,000 protocols. The chip heard each one on the wire, without its data sheet. For 875 of them it then sent new messages that the inventor's receiver accepted, and refused damaged ones.

Always next to it: it is a simulation, the learner is software on the host, and it knows the family of protocols. Of the other 125, the learner gave up on 64, 7 are wrong, and the compiler refuses 54 even with the inventor's data sheet. In 70 of the 875 no check covers the damage: there the inventor accepts the damaged frames too, and the chip does the same.

## Links

- [The page](learning/README.md), with the rules, the results and what they do not show
- [The figure](learning/figure.svg)
- [Every protocol with its learned data sheet](learning/results.json)
- [How good the learned sheets are beyond the exam](learning/README.md#9-the-misses): 873 of 875 read 200 more frames each like the inventor
- [Protocols that exist](learning/README.md#10-protocols-that-exist-after-the-run): 7 of 10 learned, with sigrok as the judge. From a public recording of a real remote control the chip learned to send key codes that nobody had pressed, and sigrok reads them. These add nothing to the 1,000
- [The run that counts](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52216741353)
- Branch `learn-first` (`1b8601d`): rules and learner as they were before the number. **It must stay as it is.** GitHub's log of the run says at 03:25:38 UTC that the round does not exist yet, and round 35208672 was due at 03:43:00 UTC on 2026-12-28
- Code: `tools/chameleon/learn/`. Tests: `tools/tests/test_learn.py`, `tools/tests/test_learn_chip.py`

## What It Does Not Show

- No hardware: the frozen Verilog in Verilator, with clean edges.
- The chip records and speaks. The learning is Python on the host.
- The learner was written for the family that the number draws from, by the same author.
- Protocols whose messages follow a rule of their own are not learned: NEC, LIN.
- A second real remote control, from Philips: the learner wrote a sheet that is wrong.
- One wire, one direction. Nothing about what a message means.

## For `docs/PLAN.md`, Section 14

| D-72 | **The chip learns a protocol from the wire, with the learner on the host**, and the result is a page of its own ([learning](learning/README.md)) | Provisional | 2026-12-28 | An agent on its own, by the owner's brief. Rules and learner were pushed as `learn-first` before the random number existed. 875 of 1,000 learned, 64 gave up, 7 wrong, 54 refused. Sheets are never compared, only the wire is judged, because several sheets describe the same wire. Rejected: a learner on the chip, because the hardware is frozen and the search needs far more than 1,024 words, and codes with 16 words, because 24 frames do not say which word means what |

## For `docs/PLAN.md`, Section 16

**Learning a protocol from the wire, 2026-12-28 (D-72).** No change to `hw/` or `src/`, and no hardware bug was found. The chip records the edges of an unknown line, software on the host writes a data sheet, and the chip speaks the protocol. 875 of 1,000 random protocols pass, by rules that were pushed before the number ([learning/README.md](learning/README.md)).

## For `docs/ai-log.md`

- Learning from the wire (2026-12-28): one session of Claude Code wrote the learner, the recorder program, the exam, the rules and the page, alone and in one night. It had read the draw, the compiler and the judge of the random protocols, so the learner knows what kinds of parts exist. The learner's code imports the format of the data sheets and the judge's receiver, to test its answer on the recording, and never gets the inventor's sheet. A rehearsal with another key gave 879 of 1,000 before the last repairs. The number that counts was drawn after the push of `learn-first`.

## For `docs/limitations.md`, The Counts of Protocols

| **Learned from the wire**, 875 of 1,000 | The learner runs on the host and knows the kinds of parts that the draw uses. A quarter of the frames it hears carry only zeros or ones, and the line rests after every second frame. It keeps to lengths that it has heard. Codes with 16 words are not learned ([learning/README.md](learning/README.md#12-what-this-does-not-show)) |

## For `scripts/evidence.py`

| The chip speaks protocols that it was never told about | 875 of 1,000 random protocols: 24 frames recorded, a data sheet written by software, 4 new messages accepted by the inventor's receiver, 8 fresh frames judged the same. The learner gave up on 64, 7 are wrong, 54 are refused | [learning/README.md](learning/README.md), written by `round.py` from CI | The learner is not on the chip and knows the family. Simulation, one wire, one direction |

A check for `scripts/check.sh` or CI, if wanted: `python3 docs/learning/round.py --check` and `python3 docs/learning/figure.py --check`. The workflow `learning` runs both tests for its own files.
