# Running Chameleon

## In a Minute, With Only Python

This needs only Python 3. It runs a UART program and an Ethernet program on the reference model of the chip. Then `zlib`, which knows nothing about this project, checks the checksum of the frame:

```bash
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && cd Chameleon-ASIC
python3 scripts/quickstart.py
```

## Tests, Demos and the Layout

On Ubuntu 24.04 or 26.04, or in WSL, from a path without spaces. This tests one program at the pins of the simulated chip. Then it gives you a GDB prompt on a simulated bus, where you can stop a read and change it:

```bash
sudo apt install git make g++ iverilog verilator gdb python3-venv
python3 -m venv ~/chameleon-venv && source ~/chameleon-venv/bin/activate
pip install -r test/requirements.txt hypothesis
python3 scripts/check_jobs.py --no-ocaml --only ps2   # about 3 minutes
bash demos/breakpoints/play.sh
```

The demos with Linux need Ubuntu 26.04 and these packages. The first run downloads a kernel, about 190 MB:

```bash
sudo apt install bc qemu-system-x86 busybox-static zstd cpio openocd gdb-multiarch gcc-riscv64-unknown-elf iputils-ping iproute2
```

Every check and the layout need OCaml and the formal tools, which one script installs ([setup](PLAN.md#10-environment-setup)):

```bash
sudo apt install bzip2 curl
bash scripts/setup_wsl.sh   # one-time toolchain install, no sudo
bash testbench/run.sh       # UART, SPI and I2C at once, in SystemVerilog
bash scripts/check.sh       # every check, RTL included
bash scripts/harden.sh      # LibreLane flow to GDS
```

[The digital bench](bench.md) lists every demo, and `python3 scripts/bench.py` shows the ones that run on your machine.

## On a Real Board That You Borrow

[fpgas.online](https://fpgas.online/) lends FPGA boards over the internet for free. On the Raspberry Pi of an Acorn board, this loads the design into the FPGA and runs 14 tests with the drivers of Linux and GDB, in three minutes ([more](../fpga/acorn/README.md#run-it-yourself)):

```bash
git clone --depth 1 https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
bash Chameleon-ASIC/fpga/acorn/pi/all.sh
```
