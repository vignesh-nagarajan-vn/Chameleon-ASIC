# 24. Random Protocols

**The doubt.** 37 protocols in a sealed list and more in a public draw are still
protocols that somebody had already written down, and an agent wrote each program by
hand. Is the chip flexible, or was the programmer patient?

**The idea.** Let a random number invent the protocol, and let a compiler write the
program. Nobody can prepare for a protocol that has never existed. The number comes
from a public beacon and did not exist when the compiler was frozen.

**What gets invented.** Everything that a one-wire format is made of: how a bit
looks on the wire, how a frame starts, which fields it has, in which bit order, how
long bits are kept from running together, which checksum with which polynomial, and
how fast. The result is a data sheet of about ten lines.

**What the compiler does with it.** It writes two programs. The sender makes the
whole frame in the chip's memory first and then plays it, so slow arithmetic does
not matter. The receiver has to keep up with the line. The lane (the helper block)
finds the head and recovers the clock. The engine looks up each symbol in a table in
its program memory: the state and the chips are the address, the bits and the next
state are the word. This is where the shared memory from ISA v1.4 pays off. Any line
code that fits a table works, also one that nobody has a name for.

**Why some are refused.** The compiler adds up the slowest path through the receiver,
instruction by instruction, and compares it with the time the bits take to arrive.
The lane holds 32 chips, so a short delay is fine and a steady one is not. If it does
not fit, the compiler says so before anything runs. Of 110 refused in a
trial of 2,000, the slowest had 1.3 million chips a second, and 99 were above 2 million.

**The result.** 927 of the 1,000 run and none fails. The compiler refused the other 73,
all for speed ([all numbers](../random-protocols/README.md)).

**Who judges.** A second sender and receiver in plain Python, written from the data
sheet and not from the compiler. Every edge on the wire is compared. But one author
wrote both sides, so they could share a mistake. That is why ten real protocols, such
as the remote control of a television and the bus of a car's window lift, go through
the same compiler and sigrok reads them. This caught two mistakes on the first day:
a data sheet with twice the real speed, and values in the wrong order when one comes
after the payload.

**The translator.** The chip can hear one of these protocols and say its bits in another.
Two halves come from the same compiler: the receiver of the first and the sender of the
second. A third engine sits between them. It takes the bits out of the received values,
one at a time, and packs them into values of the size that the other side wants. The
halves never wait for each other in the middle of a frame, because each engine has its
own time slots and they meet only in memory. 471 of 500 random pairs work, none fails. The
idea is an old wish at a workbench: two devices, two protocols, and one cable that makes
them talk ([rules and results](../translator/README.md)).

**What can be said against it.** The kinds of protocols are ours, even if the dice
pick among them. There is no second wire, no answer inside a frame and no collision.
Those need a person, or an agent, and the library has them. And it runs on a
simulation of the hardware description, as everything here does.

**Try it.** The [playground](https://vigneshnagarajan.me/Chameleon-ASIC/#invent) makes
a protocol out of any words. The same compiler, in JavaScript, writes the same
program, word for word.
