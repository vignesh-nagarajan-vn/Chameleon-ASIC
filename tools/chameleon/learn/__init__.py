"""Learns a protocol from the wire: recorded edges in, a data sheet out.

docs/learning/README.md has the rules in words. From tools/:

    python3 -m chameleon.learn KEY INDEX

  hear.py     edges to frames of chips: the rate, the idle level, the gap
  lines.py    chips to bits: which line code, which stuffing
  checks.py   the arithmetic: CRC polynomials, sums, whitening
  fields.py   bits to fields: units, length, payload, check
  learner.py  the search over all of it
  record.py   the chip that listens, with record.cham and bench.cpp
  traffic.py  the inventor: what it sends and what it accepts
  bench.py    the exam, on the chip's Verilog, with its controls
  known.py    ten real protocols, remote.py a real remote control, both read by sigrok

The learner never sees the inventor's sheet. It shares sheet.py, the format of the
answer, and tests an answer on the recording with wire.receive().
"""


class GaveUp(Exception):
    """The learner does not know, and says why."""
