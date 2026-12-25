# H1 USB on the gate netlists

The B-01 build passes all eight short tests on RTL and zero-delay gates.
The tag passes the same four on RTL, zero-delay gates and slow-corner gates.
No failure is unique to the gates.

The USB tests come from commit [`f1a5305`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/f1a5305) of a branch that was not merged.
The [wrapper](../scripts/gl_usb.sh) runs the original cocotb tests through the pins.
The host tests use the two programs in `programs/usb_ls`.
The device tests use `demos/usb/firmware/usb_dev.cham`.
These are packet and device checks. They do not boot Linux.

## Chip revisions

Two different ISA v1.3 builds exist. The branch needs the RX FIFO fix.
The only change to `hw/` or `src/` between these revisions is
[`d70635d`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d70635d8a514a56c89a5ec27543283bc1463b768) (B-01).

* `rtl-freeze` points to `a690066ad607c8ac69ffcc8ba19299d99a861d6f`.
  [GDS run 50706643253](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50706643253)
  supplied the submission and the slow SDF. Its RTL matches the tag byte for byte.
  The submission netlist matches the final netlist from `GDS_logs`.
* The local harden records `0b70c0ac4f93044eea19aa7bb7b8dbff3bc92cdc`.
  Its input RTL matches the USB branch byte for byte. It includes B-01.
  The local netlist comes from `~/build/chameleon/runs/wokwi/final/nl/`.

| Input | SHA-256 |
| --- | --- |
| Tag RTL | `14035ae0e5d1831179b7b13dd45b6cabed49e632e5fde07c6bb7d3a89d766e15` |
| Tag netlist | `fbcf565660add6748a09e0c0b01b9698fb0c90c8dde04d5d11c8eb0befa57286` |
| Tag SDF | `2a37e24411bb17c58665e66a2af4ef1f1416b12465bea074b2fcce77d31430bf` |
| B-01 RTL | `0c13f13cc03a0cc172416c5727a6c00e891c904ebd720568414961a0eda39dd3` |
| B-01 netlist | `f5855241b4a03d0a07c7f6a3161769ab886759d20f61cb8f67a85f04262d51cd` |
| B-01 SDF | `390e90890463dc4cc89cbc75e924f8722c042d3f7d2dbc7688b2278f33382d3f` |

## Running the tests

Run from the repo root with Icarus 13.0, cocotb 2.1.0 and the IHP
SG13CMOS5L models. The clock period in `test/test.py` is 16,666 ps.
The wrapper copies the USB simulation files into a fresh directory in
`runs/gl-usb/`. It overrides the sources and the test filter in Make.
Each run records input hashes, a log and cocotb XML.
A failing test returns a nonzero status.

```sh
source ~/asic/env.sh
gh run download 50706643253 -n tt_submission -D runs/usb-freeze
gh run download 50706643253 -n GDS_logs -D runs/usb-gds-logs

bash scripts/gl_usb.sh rtl short
bash scripts/gl_usb.sh gl host
bash scripts/gl_usb.sh gl nak
bash scripts/gl_usb.sh gl crc

USB_REVISION=branch bash scripts/gl_usb.sh rtl short
USB_REVISION=branch bash scripts/gl_usb.sh gl host
USB_REVISION=branch bash scripts/gl_usb.sh gl nak
USB_REVISION=branch bash scripts/gl_usb.sh gl crc
```

The SDF helpers are in [`codex-s2`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/05c8ae106d5559dd607650278fc4ef1b8e3d924d/scripts).
If they are already in `scripts/`, only the last command is needed.

```sh
git fetch origin codex-s2
mkdir -p runs/usb-sdf
git archive 05c8ae1 scripts/sdf_prepare.py scripts/sdf_run.py | tar -xf - -C runs/usb-sdf
export USB_SDF_TOOLS="$PWD/runs/usb-sdf/scripts"
USB_JOBS=2 bash scripts/gl_usb.sh sdf short
```

For a Windows Git worktree, use `git.exe` in the two Git commands.
To repeat only the B-01 retry test, run
`USB_REVISION=branch bash scripts/gl_usb.sh sdf crc`.

The default group `short` runs eight tests. The group `enum` selects only
`chip_enumerates_as_keyboard`. A single host test name also works.
The default is one simulator. Set `USB_JOBS` above one for separate
processes that share the compiled design.

## Slow-corner checks

Both sets use `nom_slow_1p08V_125C`. To repeat the local timing run, use
`USB_REVISION=branch USB_JOBS=2 bash scripts/gl_usb.sh sdf short`.
The helpers apply the maximum rise and fall delay for each path.
They merge conditional variants by edge. They insert delayed connections
for wire endpoints and the SRAM outputs. The wrapper checks delay
histograms in the compiled Icarus image before starting the tests.
A histogram cannot detect two paths with swapped delays.

| Netlist | Cell paths | Interconnects | SRAM outputs | Unchecked TIMINGCHECK blocks |
| --- | ---: | ---: | ---: | ---: |
| Tag | 75,392 | 79,751 | 32 | 3,935 |
| B-01 | 74,975 | 79,305 | 32 | 3,938 |

Icarus applies propagation delays here. It cannot enforce the timing
checks in the last column. Separately, each harden's `final/metrics.json`
reports zero setup and zero hold violations at this corner.

## Measurements

The tables give wall seconds from each cocotb XML test case.
They exclude compilation and startup. The ratio for each gate run
divides that time by the matching RTL time before rounding.
The RTL baseline ran all eight tests together. Zero-delay gates ran
the six host cases together and each device case separately.
The SDF tests ran separately on one compiled image per revision.
Workers overlapped. Host load varied during the runs.

### Tag before B-01

| Test | RTL (s) | Gates (s) | Ratio | SDF (s) | Ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| `chip_receives_host_setup` | Fail 10.356 | Fail 564.700 | 54.5x | Fail 2659.206 | 256.8x |
| `chip_rejects_bad_host_crc` | Fail 10.735 | Fail 956.315 | 89.1x | Fail 2583.511 | 240.7x |
| `host_receives_chip_data` | Pass 2.254 | Pass 245.389 | 108.9x | Pass 491.950 | 218.3x |
| `shared_pair_both_ways` | Fail 11.387 | Fail 955.271 | 83.9x | Fail 2410.598 | 211.7x |
| `host_rejects_glitched_chip_packet` | Pass 2.242 | Pass 158.642 | 70.8x | Pass 526.353 | 234.8x |
| `host_times_out_on_a_silent_bus` | Pass 0.110 | Pass 7.626 | 69.3x | Pass 24.097 | 219.1x |
| `chip_refuses_bad_crc_and_repeats_a_lost_reply` | Fail 19.021 | Fail 914.683 | 48.1x | Fail 3241.133 | 170.4x |
| `chip_naks_and_stalls` | Pass 20.482 | Pass 622.749 | 30.4x | Pass 2783.298 | 135.9x |

Summing all eight test times gives 76.59 s on RTL and 4,425.38 s
on zero-delay gates. The slow corner took 14,720.15 s.
The aggregate slowdowns were 57.78x and 192.20x.
All three runs fail at the same assertion in each failing case.
Per-test durations can differ by one clock when run separately.

### USB branch with B-01

| Test | RTL (s) | Gates (s) | Ratio | SDF (s) | Ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| `chip_receives_host_setup` | Pass 5.688 | Pass 196.239 | 34.5x | Pass 994.406 | 174.8x |
| `chip_rejects_bad_host_crc` | Pass 5.947 | Pass 245.683 | 41.3x | Pass 708.432 | 119.1x |
| `host_receives_chip_data` | Pass 3.661 | Pass 207.040 | 56.6x | Pass 443.278 | 121.1x |
| `shared_pair_both_ways` | Pass 9.510 | Pass 502.776 | 52.9x | Pass 1512.608 | 159.1x |
| `host_rejects_glitched_chip_packet` | Pass 3.124 | Pass 287.056 | 91.9x | Pass 453.669 | 145.2x |
| `host_times_out_on_a_silent_bus` | Pass 0.136 | Pass 10.640 | 78.2x | Pass 27.486 | 202.1x |
| `chip_refuses_bad_crc_and_repeats_a_lost_reply` | Pass 24.848 | Pass 1462.825 | 58.9x | Pending (47 min) |   |
| `chip_naks_and_stalls` | Pass 14.458 | Pass 823.971 | 57.0x | Pass 2546.977 | 176.2x |

The tag completed 8 of 8 SDF cases. Of these, 4 passed and 4 failed.
B-01 completed 7 of 8 SDF cases. Of these, 7 passed and 0 failed.
Each completed SDF case agrees with the corresponding RTL result.
No completed SDF run logged a timing diagnostic.
Pending means no final result was available at 09:10 UTC on 2026-12-21.
The time in parentheses is a lower bound on elapsed wall time.
Pending cases do not count as passes.

## First difference

At 957,195.04 ns the tagged RTL, zero-delay gates and timed gates all fail
[the first SETUP byte comparison](../demos/usb/sim/test_usb_host_chip.py#L109).
The first nine bytes agree. The tenth byte is `ab` instead of `dd`.

```text
expected  c38006000100004000dd94
received  c38006000100004000ab0b
```

The shared-pair test prints the same suffix as the lane status word,
`0xab0b`. The bad-CRC case also fails the byte comparison before checking
the CRC flag. The device retry case reaches line 119 after 1,856,592.40 ns with
`AssertionError: []`. It never sees the expected `('no ack', 'SETUP')`
event. See the [failure logs](../bringup/usb-logs/). Local path prefixes
are shortened there.

This is consistent with B-01. The old SPI interface pops the next FIFO
word on prefetch, even if the frame ends before the host samples it.
The fix waits for the first sampling edge of that word.
All four failing cases pass on the fixed RTL and zero-delay netlist.
The USB tests and firmware are unchanged.

## Keyboard enumeration

Skipped `chip_enumerates_as_keyboard` on gates.
The eight B-01 cases took 67.37 s of RTL test time and 3,736.23 s of
zero-delay gate test time in total. This sums the per-test times across
workers. The gate simulation averaged 1,577 simulated ns/s, or about
95 chip clocks/s. The device cases alone slowed down by 57.0x and 58.9x.
Using the full set's 55.46x slowdown and the supplied four-minute RTL
estimate gives about 222 minutes on gates. Load affects the estimate.
The short tests do not establish that enumeration passes.

## Run notes

One early wrapper revision changed while Bash was waiting on Make.
It printed `unexpected EOF while looking for matching "`
after the tagged zero-delay jobs finished. All eight tests had written
their final XML and logs. The results above use those files.
The wrapper also lost a quote on the first SDF test filter.
I removed the trailing dollar sign and checked the exact test names in XML.
All timing results use the verified binary after correcting the filter.
The final wrapper passed Bash syntax checks and a fresh zero-delay
silent-bus test on the tag. Both RTL execution modes passed on B-01.
The full repository check ended with `check.sh: all passed`.
