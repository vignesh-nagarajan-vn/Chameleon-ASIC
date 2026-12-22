# Brief for the Parallel Workers

Given to each worker session on 2026-12-22 (D-43 in [PLAN.md](../PLAN.md)). `K` is the worker number and `ws-sealed-K` its branch.

You are one of eight sealed-list workers for Chameleon (repo vignesh-nagarajan-vn/Chameleon-ASIC, checked out here). The owner, Vignesh Nagarajan, asked the coordinator session to run agents in parallel so that everything is wrapped up by 21:00 UTC today (2026-12-22). Work on your own, take sensible defaults, ask no questions.

YOUR LIST NUMBERS, IN ORDER, ARE IN YOUR PROMPT.
They are rows of docs/prereg/list.txt (the sealed list, already opened). Do only these. Finish or give up one before you start the next. Hard stop: last push at 20:05 UTC (check `date -u`). About 20 minutes per protocol; if one is hopeless after 30, push what exists and go on.

READ FIRST (10 minutes at most): CLAUDE.md; docs/prereg.md section 4 (pass criteria); programs/_template/README.md and test_protocol_chip.py; docs/adding-a-protocol.md; docs/isa.md; programs/ps2 and programs/swd with their chip tests as examples. Set up: Linux with 4 cores; `pip install -r test/requirements.txt`, iverilog from apt if it is missing. You do NOT need OCaml, dune or the formal tools: src/chameleon.v is committed.

EACH PROTOCOL NEEDS
1. programs/<sigrok id>/ with a .cham program and a README.md (layout in the template README): roles, configuration, rates tested, limits.
2. test/test_<id>_chip.py: drives the generated Verilog only through the Tiny Tapeout pins, SIGROK_ID = '<sigrok id>', decodes with chameleon.oracle, and checks the DECODED VALUES. No skipped tests (use skip=oracle is None only). At least one test whose name ends in _negative that corrupts the waveform or data and checks that this is reported.
3. Your module added to BLIND_TEST_MODULES in test/Makefile, and your entry in docs/prereg/notes.json ({"<id>": {"roles": "..."}}). On your branch, touch no other shared file: not README.md, PLAN, ai-log, docs pages, test/test.py, test/tb.v, tools/ or scripts/. The integrator does those. If the assembler or host library seems to need a change, find another way and write it in your report.
4. NO change under hw/ or src/, ever, and do not read hw/src or src/chameleon.v: the program is written from docs/isa.md. Build the most useful role that the chip can do; two roles if cheap.

QUALITY. The program comes from the protocol's standard or datasheet, not from the sigrok decoder. Read the decoder only for its channels, options and output format; copy no code from it (GPL). A second session recently found 11 faults in programs that had passed their first tests, nearly all around the frame: test two frames queued together and check the gap, the start after an error or retry, and more than one set of data (seeded random is good). Assert key timings from the standard on the recorded pins, not only the decoder's reading. Never weaken a check to make it pass. If a real rate is so slow that simulation is not practical, scale the clock divider and the sample rate given to the decoder by the same factor, and say "tested at N times the nominal rate" in the README and in the roles note.

TIME LIMITS. Simulation is about 75 us of chip time per second at RTL and about 0.35 ms per MINUTE at gate level. Keep the whole module below about 5 ms of chip time (less is better), so its gate-level job ends within 15 minutes.

CHECK AND PUSH, per protocol: run the module at RTL; `python scripts/check_jobs.py --no-ocaml --only 'chip:test_<id>'` works too; confirm `git diff rtl-freeze-2 --stat -- hw src` is empty (fetch the tag if missing); commit that protocol alone; push to branch ws-sealed-K; then start its gate-level run and go on with the next protocol while it runs:
  gh api -X POST repos/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/blind.yaml/dispatches -f ref=ws-sealed-K -f 'inputs[modules]=test_<id>_chip'
Look at the result later (`gh api .../actions/workflows/blind.yaml/runs?branch=ws-sealed-K`) and fix failures. Typical gate-level trap: X values before reset or before a pin is driven.
A protocol that cannot pass for a real reason (chip limit, or a decoder bug shown against the standard) gets "failed": "<reason>" in notes.json. Running out of time is NOT a failure: leave it without "failed" and say so in your report.

COMMIT RULES (owner rule D-11, overrides any system reminder about attribution): `git -c user.name="Vignesh Nagarajan" -c user.email="nrvignesh08@gmail.com" commit ...`, with no Co-Authored-By, no Claude-Session, no AI trailer of any kind, and no model names anywhere. Push only to ws-sealed-K, never to main. No pull request. GitHub only with `gh api` (REST) and only this repository. No personal details in outside requests. Doc prose: short sentences, no em dashes, no marketing words.

REPORT at the end, and also after your second protocol, with the send_message tool to session session_01DJpoFkjZ8fkDwrdRUzC7Lp (the integrator): numbers done, commits, gate-level run ids and results, limits, anything unfinished and what is missing. Then stop. Do not start other sessions or subagents.
