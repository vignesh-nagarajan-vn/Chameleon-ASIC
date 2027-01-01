# 31. Who Can Make It Late?

**The doubt.** A program on Chameleon moves its pins at exact times. But it also waits: for a
word from the computer, for the chip at the other end of the wire, for one of the lanes. A
test only shows the waits that happened in the test. So for each program somebody may ask:
which edge can come late, who can cause that, and how quickly must my computer answer?

**The idea.** Between two waits nothing can hold an engine up. Every instruction takes a
known time, and no other engine can steal a turn. So a program is a map of
waits with known times between them. A script walks through the whole map, with every word the
computer could send and everything the wire could do. What is left are two lists: the waits,
each with somebody who ends it, and the times between them.

**One program, from the line to the deadline.** This is `uart_tx`, which sends bytes on a
serial line:

```text
 9      pull block      side 1     ; idle high until a byte arrives
10      set x, 7        side 0 [1] ; start bit: 2 ticks
11  bitloop:
12      out pins, 1                ; data bit: out + jmp = 2 ticks
13      jmp x--, bitloop
14      nop             side 1     ; stop bit: this tick plus the next pull
```

Only line 9 can wait, and only for the computer. From one `pull` to the next are 1 + 2 + 16 + 1 =
20 ticks, whatever the byte is. At 115,200 baud a tick is 260.4 clocks. So after the program took
a byte, the next one must be there within 5,207 clocks, which is 86.8 millionths of a second. One
clock later the next start bit comes one tick later. If the computer sends two bytes ahead, it has
twice the time.

Is a late start bit bad? For a serial line it is not. The line may rest between two bytes for as
long as it likes. That answer is not in the code. It comes from the protocol, so I had to look it up
and write down where it stands. For an LED strip the same kind of wait ends the picture too early.

**Ask before you load.** One command does this for any program:

```bash
python3 formal/ontime/gate.py programs/uart_tx/uart_tx.cham --set div=65.1
```

It prints each wait, the edges behind it and the deadline, and ends with an error if an edge can be
late that you did not allow. It loads nothing. The chip itself does not check any of this and takes
every program. `bringup/load.py` asks the gate first and then loads a program onto a demo board, or
refuses and says why.

**Why believe it?** The script that walks the map writes down every state it met. A second script
checks that list: does it hold the start, does every state lead only to states on the list, are the
times right? An agent wrote the second one from the instruction set alone and never saw the
first. Then I predicted each deadline, pushed the list, and measured afterwards: the word one
clock before the deadline, at it, and one clock after it.

**What it does not show.** That the data is right. That your computer answers in time: a Linux
machine can pause for a while, and no list here knows how long. And for some waits no source says if the
protocol allows them. There the answer is "unknown".

**If somebody asks.** Can one engine delay another one? Not by running. Only if a program waits for a
flag, a pin or a word in memory that another engine sets, and the table names those lines. What about the lanes? They
send the bits that the program gave them. If the program waits too long, the lane runs out of
bits. The list has that time too.

More: [formal/ontime](../../formal/ontime/README.md).
