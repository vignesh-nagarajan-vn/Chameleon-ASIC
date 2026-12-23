# 19. The Chip in a Web Page

**What it is.** The [playground](https://vigneshnagarajan.me/Chameleon-ASIC/)
runs the chip itself, not an imitation of it. The Hardcaml source that makes
the Verilog for the layout also makes a JavaScript file. The page runs that
file, clock by clock.

**Why a new backend.** Hardcaml comes with a simulator, Cyclesim, and an OCaml
program can be compiled to JavaScript. That worked, at 1,000 to 2,500 clocks
per second. Loading the breakpoint program takes about 75,000 clocks, so a
visitor would have waited for more than half a minute. Now a small OCaml
program (`playground/js_backend.ml`, 400 lines) walks the circuit and writes
plain JavaScript for it: one line of integer arithmetic per gate or adder. The
browser turns that into fast machine code. The same work takes about a second.

**How one clock works.** First every wire gets its value from the inputs and
the registers. Then every register and memory computes its next value. Then
all of them change at once, as on a real clock edge.

**Why anybody should trust it.** A simulator with a mistake would show a chip
that does not exist. So it is compared with Cyclesim in two ways. One test
runs the whole chip with random programs in both and compares the output pins
on every clock. The other makes 500 random circuits and compares every signal.

**The lesson worth knowing.** The first test alone looked good and was not. I
broke rules of the backend on purpose, 13 at first, and the pins of the chip
showed only 8 of them. A wrong value deep inside often never reaches a pin.
The random circuits have short paths and unusual widths, and they caught all
15 rules that I broke for them. They also found one real mistake, in a form
that the chip does not use.

**What Stop it yourself shows, and what not.** The chip and its program are
the real ones. The bus controller and the sensor are models in the page. There
is no Linux and no GDB in it; those are in
[demos/breakpoints](../../demos/breakpoints/README.md). The same goes for the
serial line further down: the two UARTs are models, and the Linux machines are
in [demos/serial-break](../../demos/serial-break/README.md).

**Words to use.** "The page runs the chip's own source, compiled to
JavaScript." Not "the chip runs in real time": it is several hundred times
slower than 60 MHz.

Files: [playground](../../playground/README.md).
