# The Linux Demos on Ubuntu 26.04

Run on 2026-12-24 by the agent of `report.md` (branch `fresh-check`), from a fresh clone at commit `2d6cf98`.

## Summary

1. All eight demos passed on the first try. No second run was needed. Together they took 6.5 minutes.
2. The two apt lines and the Python environment of "Run It" were enough for all of them. The one extra package was `sudo`, which a normal Ubuntu has.
3. The results match the README's demo table. Two small notes are below.
4. This closes the gap in `report.md` for 26.04. The failure of `SCENE=sensor` on 24.04 stands.

## Place

A clean Ubuntu 26.04 root (debootstrap, entered with chroot) on a cloud container with 4 cores and 15 GB. Everything ran as root. QEMU 10.2.1, GDB 17.1, OpenOCD 0.12.0, Verilator 5.032, Python 3.14.
Installed for real: first apt line 38 s (in the earlier check), second 73 s, venv 4 s, pip 6 s.
The demos ran one at a time, each with a limit of 15 minutes and no keyboard input.

## Results

| Demo | Result | Seconds | Last line |
|---|---|---|---|
| `SCENE=sensor bash demos/breakpoints/run.sh` | worked, 7 of 7 checks | 106, of them 85 for the kernel (186 MB) | `run.sh: PASS` |
| `SCENE=reverse bash demos/breakpoints/run.sh` | worked, 8 of 8 | 11 | `run.sh: PASS` |
| `SCENE=monitor bash demos/breakpoints/run.sh` | worked, 8 of 8 | 29 | `run.sh: PASS` |
| `bash demos/serial-break/run.sh` | worked, 12 of 12 | 59 | `run.sh: PASS` |
| `bash demos/usb-break/run.sh` | worked, 13 of 13 | 35 | `run.sh: PASS` |
| `bash demos/usb/qemu/run.sh` | worked, exit code 0 | 21 | `H1: RESULT typed 'chameleon typed this'` |
| `bash demos/jtag-gdb/run.sh` | worked | 109, of them 96 for the session | `run.sh: PASS` |
| `bash demos/ping/run.sh` | worked | 23 | `run.sh: PASS` |

The times include building the simulator where a demo needs its own. There is no error text to quote, because nothing failed.

## Against the README's Demo Table

| README says | Seen here |
|---|---|
| 21 becomes 91, and no error | Linux read 21, 91, 21. 0 errors in dmesg. The stop lasted 1.2 ms of bus time |
| QEMU's monitor gives its name as `GDB was here` | Linux read `QEMU Monitor`, `GDB was here`, `QEMU Monitor` (note 1) |
| `reverse-continue` finds the write | Went from byte 52 back to byte 44, the write of `2`. sigrok agrees |
| Three letters, and the server runs `ls -rl /data` | Yes. Without GDB the files were gone, with GDB they stayed |
| Enter becomes Ctrl+C, and the files survive | The screen shows `rm -rf /data^C`. Without GDB the files were gone |
| Linux binds `usbhid` and reads the line | Yes, `driver usbhid`, "chameleon typed this" |
| About 577,000 JTAG clocks; loads, breaks, single-steps | 576,704 clocks. `load`, `break`, `next` and `stepi` all seen |
| 508 of 508 pings, 500 in a flood | 5 + 3 + 500 answered. 0 of 2 for another address |

1. The monitor itself always says `QEMU Monitor`: sigrok read that on its side all three times. GDB changes the name on the way. The README sentence can be read as if the monitor said it. Clearer: "Linux reads the monitor's name as `GDB was here`".
2. The USB keyboard demo is the only one that does not end with `run.sh: PASS`. A stranger who waits for PASS or FAIL has to trust the RESULT line. Its output is also about 600 lines, nearly all from the compiler.

## What a Stranger Would Have Needed

- **Times.** The README gives none. "The first run downloads 190 MB; after that each demo takes 10 seconds to 2 minutes" would do. That is from this machine, without KVM.
- **One more download.** The JTAG demo clones the Hazard3 core from GitHub at a fixed commit (7.8 MB). "Run It" does not say so. Offline it would fail.
- **Nothing else.** No step needed a look into the scripts.

## Container or Project

- **Container:** no KVM, so the guests were emulated. It did not cause a failure, not even in `monitor`, where Linux waits only one second.
- **Container:** as root, apt prints `W: Download is performed unsandboxed as root`. Harmless.
- **Container:** the root had only the release packages, so the guest kernel was 7.0.0-14 and not the 7.0.0-56 of `docs/evidence.md`. The ping demo used this container's own kernel, 6.18.44, not Ubuntu's.
- **Project:** the two notes above and the missing times.
- **Cannot tell:** whether `ping` asks a normal user for a password. The script tries a private network namespace first and falls back to `sudo`. As root I could not see which way a desktop goes.

## Not Checked

A normal user account, a real 26.04 install, WSL, a machine with KVM, `SCENE=patience`, and repeat runs. Each result is one run.

FINISHED 2026-12-24 07:19 UTC
