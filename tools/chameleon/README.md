# Tools

The Python side of Chameleon. The assembler, the model and the simulator need only the standard library.

| File | What it does |
|---|---|
| [asm.py](asm.py) | The assembler: `.cham` text to instruction words. From `tools/`: `python3 -m chameleon.asm ../programs/uart_tx/uart_tx.cham` |
| [sim.py](sim.py) | Runs one program on the model and writes a VCD of the pins |
| [model.py](model.py), [lane.py](lane.py) | The golden model of the engines and the lanes. Its author never read the RTL |
| [isa.py](isa.py) | The instruction set as one table, for all of the above |
| [host.py](host.py) | The commands that a host sends over SPI to load and control the chip |
| [wirebreak.py](wirebreak.py), [serialbreak.py](serialbreak.py), [usbbreak.py](usbbreak.py) | The host side of the breakpoints on I2C, on a serial line and on USB |
| [oracle.py](oracle.py) | Gives recorded pins to the decoders of sigrok |
| [protogen/](protogen) | The compiler for the random protocols |
| [speed/](speed/README.md) | Computes the highest bit rate of a program from its instructions |

A first run without any setup is `python3 scripts/quickstart.py`, from the root of the repository. The instruction set is in [docs/isa.md](../../docs/isa.md).
