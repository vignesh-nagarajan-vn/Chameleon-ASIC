# The Linux Demos on Ubuntu 26.04

Run on 2026-12-24 by the agent of `report.md` (branch `fresh-check`), from a fresh clone at commit `2d6cf98`. First version, after three of eight demos.

Place: a clean Ubuntu 26.04 root (debootstrap, entered with chroot) on a cloud container with 4 cores and 15 GB. No `/dev/kvm`, so QEMU emulates the processor. Everything ran as root. QEMU 10.2.1, GDB 17.1, Verilator 5.032, Python 3.14.

| Demo | Result | Seconds | Last line |
|---|---|---|---|
| `SCENE=sensor bash demos/breakpoints/run.sh` | worked, first try | 106, of them 85 for the kernel download (186 MB) | `run.sh: PASS` |
| `SCENE=reverse bash demos/breakpoints/run.sh` | worked, first try | 11 | `run.sh: PASS` |
| `SCENE=monitor bash demos/breakpoints/run.sh` | worked, first try | 29 | `run.sh: PASS` |
