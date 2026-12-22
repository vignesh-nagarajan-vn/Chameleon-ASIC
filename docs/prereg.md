# Preregistered protocols (blind challenge v2)

**Status: sealed on 2026-12-20. Not opened.** Decision D-31 in [PLAN.md](PLAN.md) section 14. The hardware was frozen on 2026-12-22 (tag `rtl-freeze-2`).

Chameleon's first judging criterion is flexibility: protocols the chip was not designed for. Protocols added after a freeze show this only if nobody picked them because the chip already handled them. This page fixes the method before the list is known to the RTL. A list of protocols was drawn by a written rule, sealed with a hash committed here, and will be opened only after the hardware is frozen again. Every protocol on it is then attempted in order and reported, passed or failed.

## 1. Timeline

| Step | Date | Evidence |
|---|---|---|
| List drawn and sealed | 2026-12-20 | The SHA-256 in section 5, in the commit that adds this file |
| Hardware window for ISA v1.4 (D-28) | Dec 21 to 24 | Commits to `hw/` and `src/` |
| Hardware frozen | Gate G6, planned Dec 24 | Tag `rtl-freeze-2`. If G6 falls back, the fallback commit on top of tag `rtl-freeze` |
| List opened | After the freeze tag exists | A commit that adds `list.txt` byte for byte, plus the script that drew it |
| Protocols attempted | From the opening to G8 (Dec 29), then to Jan 16 | One commit series per protocol |

The plaintext list stays outside the repository until the opening. No session that works on `hw/` or `src/` is given it.

## 2. Counting rule

- **One protocol per specification.** A specification is the standard or datasheet that defines the pin-level signalling. Two decoders for one specification count once.
- **Roles.** A protocol counts once however many roles it has. Two roles (for example controller and target) count as two only if both are built and both pass.
- **Pin level only.** A message format carried unchanged on UART, SPI or I2C bytes (a sensor's register map, MIDI messages) is not a new protocol. It counts only if its specification adds pin-level framing of its own, such as a break field or a timed gap.
- **Not already built.** Protocols with a program in `programs/` at the time of sealing do not count. They were UART, SPI, I2C, USB low speed, CAN, WS2812, JTAG, SWD and PS/2.

## 3. How the list was drawn

The source is the decoder catalogue that the repository's sigrok oracle uses: every entry point in the group `pysigrok.decoders` of `pysigrok-libsigrokdecode` 0.0.2 (130 decoders). Using this catalogue means every listed protocol has an outside decoder that runs in our tests.

Each decoder was given one class, in this order of exclusion:

| Code | Excluded when |
|---|---|
| `X-DONE` | The protocol already has a program in `programs/` |
| `X-NOPROTO` | The decoder's subject is a measurement, a modulation or line code by itself, or the state of parallel lines, not messages framed in time |
| `X-UMBRELLA` | One decoder covers many unrelated protocols, so it has no single specification |
| `X-SAMEBITS` | The bit-level framing equals an implemented protocol, with only sideband lines added |
| `X-PINS` | One role needs more than 8 lines (one engine has 8 pins) |
| `X-RATE` | The specification allows no rate at or below 1.5 Mbit/s (or a 1.5 MHz clock). 1.5 Mbit/s is the fastest rate a Chameleon program had passed a chip test at when the list was sealed (USB low speed) |
| `X-STACK` | The decoder is stacked on another decoder and its specification adds no pin-level framing (section 2) |

Every decoder not excluded is on the list. The sealed file records the class of all 130 decoders, so a reader can check each one against this table. The list has 37 protocols.

**Order.** A random 32-byte salt was drawn with Python's `secrets.token_hex(32)` and written into the file. Protocols are sorted by the SHA-256 of the UTF-8 string `salt + sigrok_id`, in ascending hex order. That order is the implementation order. It was fixed before anyone saw which protocols would come first, so the easy ones cannot be picked first.

## 4. Pass criteria

A protocol passes when all of these are in the repository, on top of the frozen hardware:

1. **Program.** A `.cham` program in `programs/<sigrok id>/` with a README that states the roles built, the configuration, the rates tested and the limits.
2. **Chip test.** A cocotb test in `test/` that drives the generated Verilog only through the Tiny Tapeout pins, with the SRAM model, the way the demo board will. It passes at RTL and at gate level on the frozen netlist (the CI `gds` workflow).
3. **Outside decoder.** The sigrok decoder named in the list decodes the chip's pin waveform through `chameleon.oracle`, and the test checks the decoded values, not only that decoding ran.
4. **Negative control.** The same test corrupts the waveform or the data on purpose (a flipped bit, a bad checksum, a timing violation) and checks that the decoder or the test's own check reports it. A check that cannot fail does not count.
5. **No hardware change.** `git diff rtl-freeze-2 -- hw src` is empty except for logged bug fixes (B-xx in `docs/ai-log.md`) that do not exist for this protocol's sake.

**Clarified on 2026-12-22, before the opening (D-40).** Nothing above is relaxed.

- The gate-level runs of these protocols use the [blind workflow](../.github/workflows/blind.yaml), one job per protocol, on the netlist that the `gds` workflow made from the tagged commit. The `gds` job itself runs its tests one after the other and stops at six hours, which 37 more protocols would pass.
- [blind_score.py](../scripts/blind_score.py) applies the criteria to the CI results and writes section 6. Nobody types a result. No test may be skipped at either level.

Protocols are attempted in list order. A protocol that cannot pass is recorded as failed with the reason (for example, a decoder bug confirmed against the specification, or a chip limit) and the next one is started. Nothing is removed from the list. The result table goes in section 6 and in the write-up, with the count of passes out of 37.

## 5. The seal

The plaintext list is at `chameleon-sealed\list.txt` on the owner's machine, outside the repository, marked read-only. Its hash:

```
SHA-256 844c2ce928b46794e49ad742387073615232759b8f2a940df2541c7d6e111343
```

To check it after the opening, from the repository root:

```bash
sha256sum docs/prereg/list.txt
```

```powershell
Get-FileHash docs\prereg\list.txt -Algorithm SHA256
```

Both must print the hash above. The file uses LF line endings and no byte-order mark; `.gitattributes` keeps LF. The opening commit also adds `make_list.py`, the script that drew the list, and a check that re-derives the order from the salt and confirms that the classes cover the whole catalogue.

## 6. Results

<!-- blind_score.py: begin -->
Empty until the opening.
<!-- blind_score.py: end -->
