# Linux enumerates Chameleon as a USB keyboard

Linux finds a new USB keyboard, loads its own driver for it, and a login console
reads the line that it types: `chameleon typed this`. The keyboard is the simulated
chip. In the run below, Ubuntu's kernel 7.0.0-14 ran in QEMU 10.2.1, with the chip
at commit `609ec97`. The [guest and bridge log](qemu/linux-run.txt) records 13 control
transfers after attachment, no stalls and 42 interrupt reports. These
include a press and release for Enter.

```text
H1: device 1209:0001 speed 1.5 Mb/s
H1: driver usbhid
H1: dmesg [    8.208672] usb 1-1: new low-speed USB device number 2 using uhci_hcd
H1: dmesg [   11.971284] usb 1-1: New USB device found, idVendor=1209, idProduct=0001, bcdDevice= 1.00
H1: dmesg [   11.971473] usb 1-1: Product: Chameleon HID keyboard
H1: dmesg [   12.387891] hid-generic 0003:1209:0001.0001: input,hidraw0: USB HID v1.11 Keyboard [Chameleon Chameleon HID keyboard] on usb-0000:00:03.0-1/input0
H1: RESULT typed 'chameleon typed this'
```

The `demos` workflow repeats this run [on GitHub](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) and keeps the logs.

## What ran

| Component | Role in the recorded RTL run |
| --- | --- |
| Linux guest | The kernel runs UHCI, USB core and HID drivers. The guest opens the virtual console and reads one line. |
| QEMU and Python host | QEMU emulates the controller. The usbredir peer converts guest transfers into tokens, data and handshakes. It polls endpoint 1 while QEMU requests interrupt input. |
| Verilator | C++ clocks the generated chip top at 40 clocks per low-speed bit. It resolves the shared pair on each clock using output enables and a D- pull-up. The SRAM macro uses a behavioral model. |
| Chameleon lanes | Lane 1 receives on D- and D+ (`uio[0]` and `uio[1]`). Preset B checks token CRC5. Preset A checks data CRC16. Lane 0 sends replies. The lanes handle NRZI and stuffing. |
| [Chip firmware](firmware/usb_dev.cham) | Engine 0 checks the address and endpoint, dispatches SETUP, reads descriptor tables with LD and advances IN toggles on ACK. Engine 1 detects reset. Code, descriptor words and state share SRAM. |
| [SPI host](sim/usb_init.py) | Loads firmware and configures pins, lanes and engines. After boot it writes one eight-byte key report and signals its availability. It waits for the previous report to be accepted before loading another. |
| Reference keyboard | Used in model tests and with `MODEL=1` only. The RTL run uses its text-to-keycode helper. No Python keyboard instance answers guest requests. |

usbredir needs identity and endpoint metadata before attachment. The
bridge resets and addresses the chip and reads its device and configuration
descriptors for that purpose. QEMU handles the guest address locally.
The bridge restores wire address 1 after each port reset. Linux chooses
the control requests after attachment. Its descriptor reads go back to
the chip. The guest signals readiness over serial after opening `tty1`
and finding the input device. Only then does a configured interrupt poll
start the keystrokes.

The clock runs during transactions and explicit waits. Wall time between
polls does not advance the chip. This is a functional demo. It does not
test analog behavior, suspend, remote wakeup or USB compliance. The
firmware accepts LED writes but discards the value. GET_REPORT returns
zeros. The key endpoint can be halted and cleared. A long SE0 trips the reset detector after about 12 bit times.

## Reproduce from the repository root

This demo requires the v1.4 RTL, assembler and host helpers from main.
Use the project Python and Verilator environment. The guest also needs
QEMU for x86, static BusyBox, zstd and an Ubuntu apt index. The launcher
looks up the current generic image and downloads the matching kernel and
modules without installing them. Alternatively set `KERNEL` and `MODULES`
to the image and its module directory. The local WSL wrapper
`qemu/run-local.sh` uses the unpacked G5 packages.

```bash
source ~/asic/env.sh
export PYTHONPATH="$PWD/tools:$PWD/demos/usb"
make -C demos/usb/sim fast
python -m sim.fast
python -m sim.chip_checks
bash demos/usb/qemu/run.sh
```

Set `TYPE='hello world'` to change the line. The launcher appends Enter
and checks the exact result. Logs go to `demos/usb/qemu/out/`.
For a separate model-only diagnostic use `MODEL=1 bash demos/usb/qemu/run.sh`.

```bash
python -m pytest -q demos/usb/tests
make -C demos/usb/sim WAVES=0
```

The first command checks the host and packet models, including sigrok
when installed. The second runs the slower Icarus and cocotb pin tests.
Both pin harnesses use [the same device checks](sim/chip_checks.py).
They cover enumeration, bad CRC5 and CRC16, a missing ACK, wrong
addresses, reset and unknown IN and OUT endpoints.

A session that had not read the firmware tested it again with a host of its
own, in [test_cross_usb_keyboard_chip.py](../../test/test_cross_usb_keyboard_chip.py).
It found five faults that Linux never meets, FV-27 to FV-31 in the
[findings](../../docs/firmware-verification.md). They are fixed. Later the same
file got tests with D- and D+ up to 205 ns apart, as on a real cable. They found
FV-44 and FV-45, also fixed. The recorded runs on this page used the firmware
from before all these fixes.

## Speed and gate-level evidence

On the WSL machine, ten consecutive 18-byte GET_DESCRIPTOR transfers
took 0.598 s for 276,297 clocks. That is 0.462 MHz, or 129.8 ms per
simulated ms at 60 MHz. This misses the 50 ms target. Linux still
completed the RTL run without pausing guest time.

The [gate run](qemu/gates-run.txt) also returned
`H1: RESULT typed 'chameleon typed this'`. It used the
[CI submission at 7fd8742](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50773160388)
and the same firmware. This CI artifact predates B-02. The submitted Verilog netlist is unchanged.
Verilator uses the PDK combinational cells and functional replacements
for the two dfrbpq drive strengths. Their sequential UDP and specify
delays do not compile together in this simulator. This checks logic at
zero delay with behavioral SRAM. It gives no timing evidence.

In the first gate run Linux repeated held keys while it waited for the
slow simulation to return release reports. For the recorded gate run
the bridge stopped guest time with QMP during transfers. Both recorded
runs use 600,000 clocks of SE0 per reset and no injected guest text.

```bash
gh run download 50773160388 -n tt_submission -D runs/usb-v14
bash demos/usb/sim/build-gates.sh
H1_SIM="$PWD/runs/usb-gates/Vchip" PAUSE_GUEST=1 QEMU_TIMEOUT=600 \
  bash demos/usb/qemu/run.sh
```
