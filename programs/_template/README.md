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
     `test/test_<sigrok id>_chip.py` and add it to `COCOTB_TEST_MODULES` in
     `test/Makefile`;
   - meet the five pass criteria of prereg.md section 4: program and README,
     chip test through the pins, the listed sigrok decoder checking decoded
     values, a negative control, and no change under `hw/` or `src/`;
   - run `scripts/check.sh`, then commit the protocol on its own;
   - add its row to prereg.md section 6, pass or fail with the reason.
3. A protocol that cannot pass is recorded as failed and the next one
   starts. Nothing leaves the list.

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
