# Fresh Check of README.md

Followed and read on 2026-12-24 by an agent that had not seen the project before. Commit `2d6cf98` (`main` at 06:28 UTC).

## Summary

1. The quickstart and the whole first "Run It" block work as printed, on Ubuntu 24.04 and on a clean Ubuntu 26.04 root.
2. The second apt line works as one line on 24.04. All its names exist on 26.04 (simulated install).
3. `SCENE=sensor` fails on 24.04 after 8 s, before QEMU starts. This is not the known hang. A kernel module is missing.
4. The Linux demos were therefore not seen to pass. The serial demo was not tried.
5. Job 2: in progress.

## Job 1: Following the Page

Machine: Ubuntu 24.04.5, 4 cores, 15 GB, no `/dev/kvm`, root, HTTPS through a proxy. `python3` is 3.13. git, make, g++, iverilog, verilator, gdb, bc, QEMU, busybox, zstd and cpio were already installed, so the apt times are not a stranger's.
Because the README asks for 26.04, I also made a clean 26.04 root (debootstrap and chroot) and ran the quickstart and the first block there. It has Python 3.14, Verilator 5.032 and GDB 17.1.

| # | Command | Result | Seconds | Notes |
|---|---|---|---|---|
| 1a | `git clone ...` | worked | 1 | |
| 1b | `python3 scripts/quickstart.py` | worked | 0.3; under 1 on 26.04 | UART and Ethernet, "All checks passed" |
| 2a | `sudo apt install git make g++ ...` | worked | 3; 38 on 26.04 (145 packages) | Run with `-y` |
| 2b | `python3 -m venv` and `activate` | worked | 3; 3 | |
| 2c | `pip install -r test/requirements.txt hypothesis` | worked | 3; 8 | Also with Python 3.14 |
| 2d | `python3 scripts/check_jobs.py --no-ocaml --only ps2` | worked | 156; 126 | 4 of 4 chip tests. Nothing is printed for the first 40 to 60 s, and the README gives no time |
| 2e | `timeout 180 bash demos/breakpoints/play.sh < /dev/null` | worked | 11, build included | Prints a recipe and reaches `(gdb)`. The empty input then ends GDB, exit code 0 |
| 2f | `play.sh -batch -x FILE` with your five commands | worked | 1; 10 with the build on 26.04 | Stops with `Value = 21`, takes 91, `stepi` goes to `0x00480001`, detaches |
| 2g | `play.sh` with the recipe that it prints (`0x500020`) | worked | 2 | `reverse-continue` finds the bad write, as printed |
| 3 | `sudo apt install bc qemu-system-x86 ...` | worked | 9 | On 26.04 only `apt-get -s`: no error, 350 packages with their dependencies |
| 4 | `python3 scripts/bench.py` | worked | 0.1 | Lists 10 setups |
| 5a | `SCENE=sensor bash demos/breakpoints/run.sh` | **failed** on 24.04 | 8 | Error below |
| 5b | `bash demos/serial-break/run.sh` | not run | | Skipped after one try of 5a, as the task says for 24.04 |

Error text of 5a, its last line:

```text
cp: cannot stat '/root/.cache/chameleon/h1/kernel/lib/modules/6.8.0-163-generic/kernel/drivers/i2c/busses/i2c-virtio.ko': No such file or directory
```

What a stranger would have needed:

- **5a:** a check at the start that says "this needs Ubuntu 26.04". `setup.sh` downloads `linux-image` and `linux-modules` (54 MB here, not 190). `i2c-virtio` is not in them on 24.04. It is probably in `linux-modules-extra-6.8.0-163-generic`, which I did not unpack. The script ends without a `run.sh: FAIL` line. As root there is also a harmless `W: Download is performed unsandboxed` just before the error, which looks like the cause.
- **2d:** the words "about 3 minutes".
- **2e:** nothing. The recipe on the screen is enough. But it is the EEPROM story at `0x500020`, not the 21 to 91 of the README. `0x480000` works too. A newcomer sees only "device 0x48" and would find that address in `docs/writeup.md` or `demos/breakpoints/README.md`, not in the README and not on the screen.
- **Run It:** "On Ubuntu 26.04" is stricter than needed for the first block. It also works on 24.04. Only the Linux demos need 26.04.
