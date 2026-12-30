# Linux pings the chip

`ping` on Linux sends to 192.168.0.2, and Chameleon answers from its
10BASE-T pins. The answers are made on the chip by
[programs/ping](../../programs/ping/README.md). The host loads the programs
over SPI and then lets go of the bus.

```
ping -> Linux network stack -> TAP device -> harness.cpp
     --(Manchester edges, ui_in[0])--> Chameleon --(uo_out[1:0])--> back
```

Run it:

```bash
bash demos/ping/run.sh
```

It needs Verilator, a C++ compiler, Python 3, `ping` and `ip`. The network
device lives in a private namespace, so nothing on your network changes. The
script asks for `sudo` only where a user may not create such a namespace.
It ends with `run.sh: PASS` or `FAIL`. The `demos` workflow repeats the run
[on GitHub](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml)
and keeps the transcript and a capture for Wireshark.

A run on Linux 6.18, 2026-12-22, shortened:

```text
$ ping -c 5 192.168.0.2
64 bytes from 192.168.0.2: icmp_seq=1 ttl=64 time=39.2 ms
...
5 packets transmitted, 5 received, 0% packet loss
$ ip neigh
192.168.0.2 dev cham0 lladdr 02:00:00:43:48:4d REACHABLE
$ ping -c 3 -s 1472 -M do 192.168.0.2      # the largest frame
3 packets transmitted, 3 received, 0% packet loss
$ ping -f -c 500 -s 100 192.168.0.2        # one after the other
500 packets transmitted, 500 received, 0% packet loss
$ ping -c 2 192.168.0.3                    # nobody is there
2 packets transmitted, 0 received, 100% packet loss
harness: 511 frames to the chip, 509 to Linux, 0 bad, 1 link pulses, 111.4 ms of chip time
chip: answers 509
```

## Who judges

The Linux kernel. It resolves the address with ARP, checks the IPv4 and ICMP
checksums of each answer and matches it to a request. `ping` compares every
data byte. None of them knows about the chip.

Until 2026-12-30 nobody checked the ICMP checksum here. `ping` of root uses a raw
socket, which skips it, and the demo passed with a planted fault in it. `run.sh`
now makes `ping` take a socket on which the kernel checks it. That fault gets 0 of
5 answers accepted, and the unchanged program still 508 of 508.

The harness is the cable and was written for this demo. It turns frames into
line edges, with a clock 100 ppm off the chip's, and back. It adds and checks
the preamble and FCS, and never looks at anything else in a frame.

## What it does not show

- The chip is RTL in Verilator, about 70 times slower than real time. The
  times `ping` prints are simulation speed: the 111 ms of chip time took 8
  seconds.
- The line is ideal: no jitter, no transformer, no cable. The receiver takes
  8.3 ns of edge jitter and the standard asks for 13.5
  ([margin report](../../docs/eth10-rx-margin.md)).
