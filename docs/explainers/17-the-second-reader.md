# 17. The Second Reader

**What it is.** A second AI session tested the protocol programs again. It
got the protocol standards and the README of each program. It did not open the
programs, the hardware or the first tests. Then it wrote its own model of the
device at the other end and its own tests.

**Why it was needed.** The session that wrote a program also wrote the test
for it, and the model of the device in that test. If it read a standard
wrongly, the program and the test were wrong in the same way, and the test
passed. The outside judges help, but each one looks at some things only.
sigrok reads bits. It does not say that a frame started too early. Linux
accepts an answer that is good enough for Linux.

**What it found.** 11 faults, all in firmware, none in the hardware. The full
list is in [firmware-verification.md](../firmware-verification.md). Three
worth knowing:

- **ARP (FV-05).** The chip sent its answer to the Ethernet address that the
  request came from. The standard says to use the sender address written inside
  the request. On a normal host both are the same, so Linux pinged the chip
  without trouble. Behind some proxies they differ.
- **CAN (FV-01, FV-02).** After an error, all nodes must wait 11 quiet bits.
  The chip sometimes waited about 3. The first tests sent error flags of 6
  bits, and only to the receiver. The fault was in the sender, and it needed 9.
- **USB (FV-10).** A packet that broke off in the middle was never given up,
  and the next good packet was lost in it.

**What was done.** Nine are fixed. The first session changed the programs, and
the second session's tests decided whether each fix was right. Two stay as
limits in the program READMEs: a short glitch right before a CAN frame can cost
that frame (FV-03), and the last word of a received USB packet can look like
data (FV-11).

**What the fixing taught.** The first fix for FV-02 passed the short test and
failed at the next random seed. The waiting time depended on the length of the
frame, and the short test had not tried the shortest path. The shortest path is
now a fixed case in the test. The first fix for FV-10 worked but made the
receiver slower, from 3.53 to 3.00 Mbit/s. The rate table showed it, and moving
the check out of the fast loop brought the speed back.

**Questions a judge may ask.**

- *Is the second session really independent?* It did not see the code, and its
  log lists every file that it read. But it is the same kind of model, so both
  can still misread a standard in the same way. That nearly happened with ARP:
  its first test took the address from the wrong place too, and it found the
  fault when it checked its own test against the standard.
- *Why did it find no hardware bugs?* The hardware has other checks: the
  lockstep comparison on every clock and the proofs. Those have found hardware
  bugs. Firmware had only its own tests.
- *What did these bugs cost?* Nothing in silicon. The fixes are a few
  instructions each, and the frozen hardware did not change. On a chip with
  fixed protocol blocks, the same faults would have been in the metal.
