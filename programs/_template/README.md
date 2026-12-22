# Template for sealed-list protocols

Part 3 of blind challenge v2 (D-31, [docs/prereg.md](../../docs/prereg.md)).
This folder is not a protocol. Copy it for each protocol on the list.

## Steps, once tag `rtl-freeze-2` exists

1. Open the list, once: `python scripts/prereg.py open <sealed folder>`.
   It refuses before the tag, copies `list.txt` and `make_list.py` into
   `docs/prereg/` byte for byte, checks the hash in `docs/prereg.md`,
   re-derives the order from the salt and checks catalogue coverage.
   Commit those two files alone ("Open the sealed protocol list").
2. Take the protocols in list order. For each one:
   - copy this folder to `programs/<sigrok id>/` and rename
     `protocol.cham`;
   - copy [test_protocol_chip.py](test_protocol_chip.py) to
     `test/test_<sigrok id>_chip.py` (any character of the id that is not a
     letter, digit or `_` becomes `_`) and add it to `BLIND_TEST_MODULES` in
     `test/Makefile`;
   - meet the five pass criteria of prereg.md section 4: program and README,
     chip test through the pins, the listed sigrok decoder checking decoded
     values, a negative control (a test whose name ends in `_negative`), and
     no change under `hw/` or `src/`;
   - write the roles built in `docs/prereg/notes.json`:
     `{"<sigrok id>": {"roles": "controller"}}`;
   - run `scripts/check.sh`, then commit the protocol on its own;
   - start its gate-level run: the `blind gate level` workflow with
     `modules` set to the new test module. Keep each test short. A gate-level
     job covers about 0.35 ms of line time per minute, and has 350 minutes.
3. A protocol that cannot pass gets its reason in `notes.json`
   (`"failed": "<reason>"`) and the next one starts. Nothing leaves the list.
4. `python scripts/blind_score.py --fetch` reads the CI results, applies the
   criteria and writes prereg.md section 6.

## README for a protocol (replace this file)

```markdown
# <sigrok id>

<Protocol>, <roles built>. Sealed list #<n>; decoder `<sigrok id>`.

Pins and configuration: <engine pins, crossbar routes, DIV, config bits>.

Host words: <TX and RX word layouts, with an example>.

Tested: <rates, the sigrok checks, the negative control>, in
[test_<sigrok id>_chip.py](../../test/test_<sigrok id>_chip.py).

ISA features used: <for example pattern waits, LD tables, CRC preset B>.

Limits: <what the program does not do, what is not characterized>.
```
