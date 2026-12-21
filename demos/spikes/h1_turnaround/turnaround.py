"""G5 spike: USB low-speed turnaround of a Chameleon device, on the golden model.

The engine half runs on the golden model (tools/chameleon/model.py, v1.3,
unmodified). The lane is a timing shim written here from architecture.md
section 4.5 and section 5, because the model's lanes are still stubs:

- RX: a host packet is driven at the pads, one bit per 40 clocks (1.5 Mbit/s
  at 60 MHz). Each bit is sampled mid-bit by the DPLL, reaches the lane 3
  clocks after the pad (synchronizer and input register) and is visible to
  engines one clock later (lane status is registered). SE0 status follows
  the pads with the same 3 + 1 clocks.
- TX: a bit queued by an engine in slot clock c is in the queue from c + 1.
  The TX bit clock is free running with an unknown phase. A boundary in
  clock b sends the head bit; the lane output changes at b + 1 and the
  crossbar register puts it on the pad at b + 2.

The device program (DEVICE below) receives an IN token for its address and
endpoint, checks the CRC5 with preset B, waits for the end of the EOP, and
queues SYNC and the DATA PID. The script sweeps the engine slot phase (4)
and the TX bit clock phase (40) and reports the turnaround: the time from
the SE0-to-J transition of the token's EOP to the first K of the reply's
SYNC, both at the chip pads.

Run from the repo root: python3 demos/spikes/h1_turnaround/turnaround.py
"""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import asm, model  # noqa: E402

BIT = 40                 # clocks per low-speed bit
IN_LAT = 3               # pad to lane input (architecture.md 5)
STATUS_LAT = 1           # lane status is a register (architecture.md 4.5)
OUT_LAT = 2              # boundary in b: lane output at b + 1, pad at b + 2
SPEC_MIN = 2.0           # USB 2.0 7.1.18: at least 2 bit times between packets
SPEC_DEVICE = 6.5        # USB 2.0 7.1.19.1 / TRSPIPD1: device responds within 6.5 bits
GATE = 7.5               # PLAN 9.5 gate G5 wording

PID_IN, PID_DATA1 = 0x69, 0x4B
MY_ADDR, MY_EP = 0, 0

# Device side of one IN transaction. v1.3 syntax; `crc5:` is patched to
# `lane crc reset rx preset b` (isa.md 4.5, v1.4 bit 2) after assembly,
# since the v1.3 assembler does not know the preset keyword yet.
# D is the hold after the end of EOP that keeps the reply >= 2 bit times.
DEVICE = '''
.program usb_dev_in
    lane sel 0
    lane mode 0x1BF          ; tx_en rx_en crc_tx crc_rx stuff NRZI diff sync
    set y, {key}             ; expected ADDR | ENDP << 7
    set x, {sync_pid}        ; SYNC 0x80 | DATA1 PID << 8, staged in OSR
    mov osr, x
idle:
    lane rx arm
    in lane, 8               ; PID
crc5:
    lane crc reset rx        ; CRC5 (preset B) from the next bit on
    mov x, isr
    and x, 0xF
    cmp x, {pid_type}        ; IN token?
    jmp !z, idle
    in lane, 11              ; ADDR and ENDP
    mov x, isr
    and x, 0x7FF
    cmp x, y
    jmp !z, idle             ; not for us
    in lane, 5               ; CRC5
    jmp !lane 7, idle        ; CRC_OK
    wait 1 lane 4            ; SE0 of the EOP
    wait 0 lane 4 [{hold}]   ; J: end of EOP, then hold
reply:
    out lane, 16             ; SYNC and DATA1 PID: the reply starts here
    lane crc reset tx        ; data bytes follow (LD from memory, not timed here)
done:
    jmp done
'''


def crc5_bits(bits):
    """USB CRC5 over `bits` (line order), returned in line order (MSB first)."""
    reg = 0x1F
    for b in bits:
        fb = ((reg >> 4) & 1) ^ b
        reg = ((reg << 1) & 0x1F) ^ (0x05 if fb else 0)
    reg ^= 0x1F
    return [(reg >> (4 - i)) & 1 for i in range(5)]


def token_bits(pid, addr, ep):
    """Data bits after SYNC: PID, ADDR, ENDP, CRC5, before stuffing."""
    pid_bits = [(pid >> i) & 1 for i in range(8)]
    ae = [(addr >> i) & 1 for i in range(7)] + [(ep >> i) & 1 for i in range(4)]
    return pid_bits, ae + crc5_bits(ae)


def stuff(bits, run0=1):
    """Insert a 0 after six 1s. The SYNC's last bit starts the run."""
    out, run = [], run0
    for b in bits:
        out.append(b)
        run = run + 1 if b else 0
        if run == 6:
            out.append(0)
            run = 0
    return out


class TimedLane(model.LaneStub):
    """Lane 0 with the RX and TX timing described in the module docstring."""

    def __init__(self, m, tx_phase):
        super().__init__()
        self.m = m
        self.tx_phase = tx_phase
        self.events = []          # (visible clock, kind, value)
        self.tx_log = []          # (pad clock, bit)
        self.tq = []              # (enqueue clock, bit)
        self.crc_reset_clocks = []
        self.se0 = 0

    def push_tx(self, value, n):
        for i in range(n):
            self.tq.append((self.m.cycle, (value >> i) & 1))

    def tx_room(self, n):
        return len(self.tq) + n <= self.TX_CAP

    def crc_reset(self, which):
        super().crc_reset(which)
        self.crc_reset_clocks.append((self.m.cycle, which))

    def status(self):
        s = super().status()
        s &= ~(1 << model.SE0) & ~(1 << model.TX_IDLE)
        s |= self.se0 << model.SE0
        if not self.tq:
            s |= 1 << model.TX_IDLE
        return s

    def before_clock(self, c):
        """Apply everything visible in clock c, then a TX boundary if due."""
        for ev in [e for e in self.events if e[0] == c]:
            _, kind, v = ev
            if kind == 'bit':
                self.feed_rx([v])
            elif kind == 'se0':
                self.se0 = v
            elif kind == 'crc_ok':
                self.flags |= 1 << model.CRC_OK
            elif kind == 'sync':
                self.flags |= 1 << model.SYNC
        if c % BIT == self.tx_phase and self.tq and self.tq[0][0] < c:
            self.tx_log.append((c + OUT_LAT, self.tq.pop(0)[1]))


def run_once(slot_phase, tx_phase, hold):
    m = model.Model()
    lane = TimedLane(m, tx_phase)
    m.lanes[0] = lane
    pid_bits, rest = token_bits(PID_IN, MY_ADDR, MY_EP)
    src = DEVICE.format(key=MY_ADDR | MY_EP << 7, sync_pid=0x80 | PID_DATA1 << 8,
                        pid_type=PID_IN & 0xF, hold=hold)
    prog = asm.assemble_one(src)
    prog.words[prog.labels['crc5']] |= 1 << 2      # preset B
    m.load_program(0, prog, start=True, in_right=0, out_right=1)

    # Host token at the pads: SYNC starts at t_sync.
    t_sync = 400 + slot_phase
    line_bits = stuff(pid_bits + rest)
    data_start = t_sync + 8 * BIT
    lane.events.append((data_start - BIT + BIT // 2 + IN_LAT + STATUS_LAT, 'sync', 1))
    # Map line bits back to data bits (skip stuff bits) for the RX buffer.
    pos, run = 0, 1
    data_vis = []
    for b in line_bits:
        vis = data_start + pos * BIT + BIT // 2 + IN_LAT + STATUS_LAT
        pos += 1
        if run == 6:       # this is a stuff bit: dropped by the destuffer
            run = 0
            continue
        run = run + 1 if b else 0
        data_vis.append(vis)
        lane.events.append((vis, 'bit', b))
    lane.events.append((data_vis[-1], 'crc_ok', 1))
    se0_start = data_start + pos * BIT
    t0 = se0_start + 2 * BIT                       # SE0-to-J at the pad
    lane.events.append((se0_start + IN_LAT + STATUS_LAT, 'se0', 1))
    lane.events.append((t0 + IN_LAT + STATUS_LAT, 'se0', 0))

    for c in range(t0 + 20 * BIT):
        lane.before_clock(c)
        m.step()
        if lane.tx_log:
            break
    e = m.engines[0]
    assert e.status == model.RUNNING, e.status
    assert lane.tx_log, 'no reply queued'
    # The CRC5 reset must act before the first ADDR bit is fed.
    reset_clock = [c for c, w in lane.crc_reset_clocks if w & 2][0]
    assert reset_clock < data_vis[8], (reset_clock, data_vis[8])
    first_k = lane.tx_log[0][0]
    return {
        'turnaround': first_k - t0,
        'crc5_margin': data_vis[8] - reset_clock,
        'last_bit_vis': data_vis[-1] - t0,
        'queued': lane.tq[0][0] - t0 if lane.tq else None,
    }


def sweep(hold):
    res = [run_once(sp, tp, hold) for sp in range(4) for tp in range(BIT)]
    ta = [r['turnaround'] for r in res]
    return min(ta), max(ta), min(r['crc5_margin'] for r in res), res[0]['last_bit_vis']


def main():
    print(f'1 bit = {BIT} clocks = {BIT // 4} engine slots (DIV = 1.0)')
    print(f'Window: {SPEC_MIN} to {SPEC_DEVICE} bit times ({SPEC_DEVICE * BIT:.0f} clocks); '
          f'gate wording {GATE} bits\n')
    print('hold  turnaround min..max (clocks)   in bit times    inside [2, 6.5]?')
    best = None
    for hold in (0, 10, 17, 18, 19, 24, 31):
        lo, hi, crcm, lastv = sweep(hold)
        ok = lo >= SPEC_MIN * BIT and hi <= SPEC_DEVICE * BIT
        print(f'{hold:4d}  {lo:4d} .. {hi:4d}                  {lo / BIT:4.2f} .. {hi / BIT:4.2f}     '
              f'{"yes" if ok else "no"}')
        if ok and best is None:
            best = (hold, lo, hi)
    print(f'\nCRC5 preset reset acts {crcm} clocks before the first ADDR bit is fed (needs > 0).')
    print(f'Last token bit is visible to the engine {-lastv} clocks before the end of EOP.')
    hold, lo, hi = best
    print(f'Chosen hold {hold}: reply SYNC starts {lo / BIT:.2f} to {hi / BIT:.2f} bit times after EOP; '
          f'margin to 6.5 bits: {SPEC_DEVICE * BIT - hi} clocks = {(SPEC_DEVICE * BIT - hi) // 4} slots.')
    # Slot budget: latest slot clock to queue the first SYNC bit so that the
    # worst TX phase still meets 6.5 bits, counted from the last token bit.
    latest_push = SPEC_DEVICE * BIT - OUT_LAT - (BIT - 1) - 1
    budget = latest_push + (-lastv)
    print(f'Budget from last token bit to the latest `out lane` issue: {budget:.0f} clocks = '
          f'{budget // 4:.0f} slots (7.5-bit wording: {(budget + BIT) // 4:.0f} slots).')


if __name__ == '__main__':
    main()
