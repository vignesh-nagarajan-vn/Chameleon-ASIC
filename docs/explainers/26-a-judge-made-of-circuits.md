# 26. A Judge Made of Circuits

**The doubt.** A random number invented 1,000 protocols, and the chip runs 927 of them
([explainer 24](24-random-protocols.md)). But who says that they run? The judge, a
program in Python, came from the same session as the compiler. If that session
misread its own data sheets, both sides would agree and both would be wrong.

**The idea.** Give the data sheets to somebody who has seen neither program. And let
them build something of another kind: not software that reads a wire, but the hardware
that a factory would make if it needed only this one protocol.

**How it was done.** A second AI session got the text that explains a data sheet, and
the data sheets. It wrote down every question that the text leaves open, eight of
them, with an answer to each. For example: if a frame ends just when a stuffed bit is
due, is the bit still sent? Then it wrote a generator in Hardcaml. Out comes a pair of
circuits for each data sheet, one that sends and one that listens. All this was pushed
to a branch before the session opened the compiler or the first judge, so the dates
show the order.

**What happens in a test.** The chip gets its program and sends frames to the listening
circuit. The sending circuit sends frames to the chip, some of them damaged. Each side
has a clock of its own that is a little wrong. The circuit says what it heard, and the
values have to be the ones that were sent.

**The result.** All 927 pass in both directions. The two judges read 52,238 frames and
differ on one, where the data sheet does not say what is right. As a control, each
circuit was also built from a sheet with one wrong detail. All 927 were noticed.

**A second number.** The first 1,000 were known when the circuits were built. So a new
public random number invented 1,000 more. The rules were pushed 47 minutes before the
number existed. 938 run, none fails, and 62 are refused as too fast. The two
counts stand side by side and are never added.

**What it found.** When noise turns a stuffed bit over, both judges throw the frame
away. The chip sometimes keeps it. The lane notices and raises a flag, but the
compiler's receiver never looks at that flag. That is a gap in the programs, and not
in the chip. It is written down and not repaired, because this version of the compiler
is part of a published result.

**A number that comes for free.** With a circuit for each protocol, their size can be
counted. A pair takes 14,368 µm² in the middle. The whole chip, with its memory, is as
large as 41 average pairs. So for one protocol a circuit of its own is far smaller, and
for more than 41 the chip is. The comparison is not quite fair to either side:
the circuits have no host port and no buffer, and the chip can do things that none of
them can, such as holding a wire.

**What can be said against it.** Both judges read the same sheets, and both sessions
are the same AI model. A sentence that both misread in the same way stays hidden. That
is why ten protocols that exist run through the same circuits, with sigrok as a third
reader: 10 of 10 agree ([all numbers](../../judge/README.md)).
