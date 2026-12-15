"""Golden model tests. Expected values are worked out by hand from
docs/isa.md and docs/architecture.md, not from the model's own code."""

from hypothesis import given, settings, strategies as st

from chameleon import asm, isa, model


def make(src, engine=0, start=True, **cfg):
    m = model.Model()
    p = asm.assemble_one('.program t\n' + src)
    m.load_program(engine, p, start=start, **cfg)
    return m, m.engines[engine]


def issue_clocks(m, eng, clocks):
    """Clocks in which the engine issued a new instruction."""
    out = []
    for _ in range(clocks):
        before = eng.issues
        c = m.cycle
        m.step()
        if eng.issues != before:
            out.append(c)
    return out


def tick_clocks(m, eng, clocks):
    out = []
    for _ in range(clocks):
        before = eng.ticks
        c = m.cycle
        m.step()
        if eng.ticks != before:
            out.append(c)
    return out


# ------------------------------------------------------------ time slicing

def test_slots_round_robin():
    for e in range(4):
        m, eng = make('loop: jmp loop\n', engine=e)
        assert tick_clocks(m, eng, 20) == [e, e + 4, e + 8, e + 12, e + 16]


def test_divider_one_and_a_half():
    # isa.md section 2: DIV = 1.5 ticks in slots 0, 1, 3, 4, 6, 7.
    m, eng = make('loop: jmp loop\n', div=0x180)
    slots = [c // 4 for c in tick_clocks(m, eng, 4 * 9)]
    assert slots == [0, 1, 3, 4, 6, 7]


@given(st.integers(0x100, 0x1000))
def test_divider_average_period(div):
    m, eng = make('loop: jmp loop\n', div=div)
    n_slots = 512
    ticks = len(tick_clocks(m, eng, 4 * n_slots))
    # Exactly floor-ish: n_slots / DIV ticks, within one.
    assert abs(ticks - n_slots * 256.0 / div) <= 1


def test_timing_contract_delay():
    m, eng = make('nop [2]\nnop\nnop [5]\nhalt\n', engine=1)
    assert issue_clocks(m, eng, 60) == [1 + 4 * t for t in (0, 3, 4, 10)]
    assert eng.status == model.HALTED


def test_timing_contract_with_divider():
    m, eng = make('nop [1]\nnop\nhalt\n', div=0x300)  # tick every 3 slots
    assert issue_clocks(m, eng, 100) == [0, 24, 36]


# ------------------------------------------------------------ pins

def test_output_latency_two_clocks():
    m, eng = make('set pins, 0x01, 0x01\nhalt\n')
    seen = []
    for _ in range(4):
        seen.append(m.pad_out(0)[0])
        m.step()
    assert seen == [0, 0, 1, 1]   # written in clock 0, at the pad in clock 2


def _input_wait_clock(first_high):
    m, eng = make('wait 1 pin 0\nhalt\n')
    for c in range(40):
        m.pad_in[0] = 1 if c >= first_high else 0
        before = eng.status
        m.step()
        if before == model.RUNNING and eng.status == model.HALTED:
            return c
    return None


def test_input_latency_three_clocks():
    # HALT issues one tick after the wait completes. A pad high from clock 5
    # is seen at clock 8 (c - 3), so the wait completes at 8, halt at 12.
    assert _input_wait_clock(5) == 12
    assert _input_wait_clock(6) == 16


def test_side_set_priority_over_instruction():
    m, eng = make('.side_set 1\nset pins, 0x01, 0x00 side 1\nhalt\n')
    m.run(8)
    assert eng.out & 1 == 1
    m, eng = make('.side_set 2\nmov pins, ~null side 0\nhalt\n',
                  side_base=6)
    m.run(8)
    assert eng.out == 0x3F


def test_side_set_applies_at_issue_when_stalled():
    m, eng = make('.side_set 1\npull block side 1\nhalt\n')
    m.run(16)
    assert eng.stalled and eng.out == 1 and eng.status == model.RUNNING


def test_side_set_bits_above_count_ignored():
    m, eng = make('.side_set 3\nnop side 7\nhalt\n')
    eng.cfg.update(side_count=1)
    m.run(8)
    assert eng.out == 1


def test_pin_arithmetic_wraps():
    # isa.md section 1: OUT_BASE = 6 with OUT pins, 4 drives 6, 7, 0, 1.
    m, eng = make('set x, 0xF\nmov osr, x\nout pins, 4\nhalt\n',
                  out_base=6)
    m.run(32)
    assert eng.out == 0b11000011


def test_in_pins_rotates_to_in_base():
    # `in` issues at clock 8 and sees the pad from clock 5.
    m, eng = make('nop [1]\nin pins, 8\nhalt\n', in_base=6, in_right=0)
    m.pad_in[0] = 0b01000000
    m.run(12)
    assert eng.isr == 0b00000001


# ------------------------------------------------------------ flow

def test_jmp_x_decrement_always():
    m, eng = make('set x, 0\njmp x--, 0\nhalt\n')
    m.run(12)
    assert eng.status == model.HALTED and eng.x == 0xFFFF


def test_bitloop_count():
    m, eng = make('set x, 7\nset y, 0\nl: add y, 1\njmp x--, l\nhalt\n')
    m.run(200)
    assert eng.y == 8


def test_wrap():
    m, eng = make('set y, 0\n.wrap_target\nadd y, 1\n.wrap\nhalt\n')
    m.run(4 * 11)
    assert eng.y == 10 and eng.status == model.RUNNING


def test_jump_to_wrap_top_does_not_wrap_on_taken():
    # Taken jumps never wrap; only "PC advances" wraps.
    m, eng = make('.wrap_target\nnop\njmp 2\n.wrap\nhalt\n')
    m.run(40)
    assert eng.status == model.HALTED


def test_call_ret_and_stack_overflow():
    m, eng = make('call f\nset x, 5\nhalt\nf: ret\n')
    m.run(40)
    assert eng.status == model.HALTED and eng.x == 5
    m, eng = make('a: call a\n')
    m.run(40)
    assert eng.status == model.STACK and len(eng.stack) == 2
    m, eng = make('ret\n')
    m.run(8)
    assert eng.status == model.STACK


def test_reserved_encoding_halts_without_state_change():
    m, eng = make('.side_set 1\nset x, 9 side 1\nset pins, 0xFF, 0x00\n'
                  '.word 0x68ff0000\n')  # op 13, ss_en set, ss = 7
    m.run(40)
    assert eng.status == model.ILLEGAL
    assert eng.out == 0 and eng.x == 9 and eng.pc == 2


@settings(max_examples=200)
@given(st.integers(0, 0xFFFFFFFF))
def test_any_illegal_word_changes_nothing(w):
    if isa.decode(w)['illegal'] is None:
        return
    m, eng = make('set x, 3\nset y, 4\nnop\n')
    m.load([w], 2)
    m.run(8)
    before = eng.arch_state()
    flags = m.flags
    m.run(16)
    after = eng.arch_state()
    assert after.pop('status') == model.ILLEGAL
    before.pop('status')
    assert before == after and m.flags == flags


# ------------------------------------------------------------ waits

def test_wait_timeout_sets_t():
    m, eng = make('set x, 3\nmov tmo, x\nwait 1 pin 0 timeout\nhalt\n')
    assert issue_clocks(m, eng, 60) == [0, 4, 8, 24]
    assert eng.t == 1


def test_wait_tmo_zero_checks_once():
    m, eng = make('wait 1 pin 0 timeout\njmp t, 3\nhalt\nset x, 1\nhalt\n')
    m.run(40)
    assert eng.t == 1 and eng.x == 1


def test_timed_wait_success_clears_t():
    m, eng = make('wait 1 pin 0 timeout\nwait 0 pin 0 timeout\nhalt\n')
    m.run(40)
    assert eng.t == 0


def test_wait_ticks():
    m, eng = make('set x, 3\nwait ticks\nhalt\n')
    assert issue_clocks(m, eng, 40) == [0, 4, 20]
    m, eng = make('set x, 0\nwait ticks\nhalt\n')
    assert issue_clocks(m, eng, 40) == [0, 4, 8]


def test_wait_edge_uses_previous_tick_sample():
    m, eng = make('wait 1 edge 0\nhalt\n')
    for c in range(60):
        m.pad_in[0] = 1 if c >= 20 else 0
        m.step()
    assert eng.status == model.HALTED
    # A level that is already high is not a rising edge.
    m, eng = make('nop [3]\nwait 1 edge 0\nhalt\n')
    m.pad_in[0] = 1
    m.run(60)
    assert eng.status == model.RUNNING and eng.stalled


def test_wait_pattern():
    m, eng = make('set x, 0x0302\nwait 1 pattern\nhalt\n')
    m.pad_in[0] = 0b110
    m.run(40)
    assert eng.status == model.HALTED
    m, eng = make('set x, 0x0303\nwait 1 pattern\nhalt\n')
    m.pad_in[0] = 0b110
    m.run(40)
    assert eng.status == model.RUNNING


def test_flags_between_engines_with_consume():
    m = model.Model()
    a = asm.assemble_one('.program a\nnop [3]\nevt sig 0x04\nhalt\n', 0)
    b = asm.assemble_one('.program b\nwait 1 flag 2 consume\nset x, 1\n'
                         'halt\n', 8)
    m.load_program(0, a, start=True)
    m.load_program(1, b, start=True)
    m.run(60)
    assert m.engines[1].x == 1 and m.flags == 0
    m = model.Model()
    m.load_program(0, asm.assemble_one('.program c\nevt sig 0xff\n'
                                       'evt clr 0x0f\nhalt\n'), start=True)
    m.run(20)
    assert m.flags == 0xF0


def test_evt_irq():
    m, eng = make('evt irq 0x2a\nhalt\n')
    m.run(8)
    assert eng.irq_code == 0x2A and m.irqs == [(0, 0, 0x2A)]


# ------------------------------------------------------------ FIFOs, shifts

def test_pull_out_right_and_left():
    m, eng = make('pull block\nout x, 4\nout y, 4\nhalt\n', pull_bits=8)
    m.host_push(0, 0xA5)
    m.run(40)
    assert (eng.x, eng.y, eng.osr_bits) == (0x5, 0xA, 0)
    m, eng = make('pull block\nout x, 4\nout y, 4\nhalt\n', pull_bits=8,
                  out_right=0)
    m.host_push(0, 0xA5)
    m.run(40)
    assert (eng.x, eng.y) == (0xA, 0x5)


def test_pull_noblock_empty_clears_osr_bits():
    m, eng = make('set x, 0x55\nmov osr, x\npull noblock\nhalt\n')
    m.run(40)
    assert eng.osr == 0x55 and eng.osr_bits == 0


def test_autopull_stalls_then_refills():
    m, eng = make('l: out x, 8\njmp l\n', autopull=1, pull_bits=16)
    m.host_push(0, 0x1234)
    m.run(100)
    assert eng.x == 0x12 and eng.stalled
    m.host_push(0, 0xAB00)
    m.run(40)
    assert eng.x == 0xAB and eng.stalled


def test_autopush():
    m, eng = make('set x, 0xF\nin x, 4\nin x, 4\nset x, 0\nin x, 4\nhalt\n',
                  autopush=1, push_bits=8, in_right=0)
    m.run(60)
    assert m.host_pop(0) == 0xFF
    assert eng.isr_bits == 4 and eng.isr == 0


def test_in_right_alignment():
    m, eng = make('set x, 0xF\nin x, 4\nin null, 4\nhalt\n', in_right=1)
    m.run(40)
    assert eng.isr == 0x0F000000 and eng.isr_bits == 8


def test_autopush_stall_commits_nothing():
    m, eng = make('set x, 1\nl: in x, 8\njmp l\n', autopush=1, push_bits=8)
    m.run(400)
    assert len(eng.rx) == 4 and eng.stalled and eng.isr_bits == 0
    m.host_pop(0)
    m.run(8)
    assert len(eng.rx) == 4


def test_push_noblock_overflow():
    m, eng = make('l: push noblock\njmp l\n')
    m.run(200)
    assert len(eng.rx) == 4 and eng.rx_overflow


def test_fifo_depth_and_txe_rxf():
    m, eng = make('jmp txe, 2\nhalt\nset x, 1\nhalt\n')
    assert all(m.host_push(0, i) for i in range(4))
    assert not m.host_push(0, 99)
    m.run(20)
    assert eng.x == 0   # FIFO not empty: no jump


def test_out_isr_and_pc():
    m, eng = make('set x, 0x4\nmov osr, x\nout pc, 10\nhalt\nset y, 7\n'
                  'halt\n')
    m.run(40)
    assert eng.y == 7


def test_cycles():
    m, eng = make('in cycles, 32\nmov x, cycles\nhalt\n', engine=1)
    m.run(40)
    assert eng.isr == 1 and eng.x == 5


def test_mov_ops_and_status():
    m, eng = make('set x, 1\nmov y, ::x\nmov pins, ~x\nmov isr, status\n'
                  'halt\n')
    m.run(40)
    assert eng.y == 0x8000 and eng.out == 0xFE
    # status: OSRE (bit 3) and TX FIFO empty (bit 4).
    assert eng.isr == 0x18


# ------------------------------------------------------------ ALU

def _ref_alu(name, a, b, c_in):
    """Reference written bit by bit, separately from model._alu."""
    if name == 'add':
        r = a + b
        return r % 65536, 1 if r >= 65536 else 0
    if name in ('sub', 'cmp'):
        return (a - b) % 65536, 0 if b > a else 1
    if name == 'and':
        return a & b, c_in
    if name == 'or':
        return a | b, c_in
    if name == 'xor':
        return a ^ b, c_in
    sh = b % 32
    r, c = a, c_in
    for _ in range(sh):
        if name == 'shl':
            c = (r >> 15) & 1
            r = (r * 2) % 65536
        else:
            c = r & 1
            r = r // 2
    return r, c


@settings(max_examples=400)
@given(st.sampled_from(isa.ALU_OPS), st.integers(0, 0xFFFF),
       st.integers(0, 0xFFFF), st.booleans(), st.integers(0, 1))
def test_alu(name, a, b, use_reg, c_in):
    src = 'y' if use_reg else str(b)
    pre = 'set x, 1\nset y, 1\nadd x, 0xFFFF\n' if c_in else ''
    m, eng = make(pre + 'set x, %d\nset y, %d\n%s x, %s\nhalt\n'
                  % (a, b, name, src))
    m.run(80)
    r, c = _ref_alu(name, a, b, c_in)
    assert eng.c == c
    assert eng.z == (1 if r == 0 else 0)
    assert eng.x == (a if name == 'cmp' else r)


# ------------------------------------------------------------ lanes (stub)

def test_lane_out_in_and_status():
    m, eng = make('set x, 0xA5\nmov osr, x\nout lane, 8\nin lane, 8\nhalt\n',
                  in_right=0)
    lane = m.lanes[0]
    m.run(40)
    assert lane.drain_tx() == [1, 0, 1, 0, 0, 1, 0, 1]
    assert eng.stalled
    lane.feed_rx([1, 1, 0, 0, 0, 0, 0, 0])
    m.run(8)
    assert eng.isr == 0x03 and eng.status == model.HALTED


def test_lane_select_and_jmp_lane():
    m, eng = make('lane sel 1\njmp lane 0, 3\nhalt\nset x, 1\nhalt\n')
    m.run(40)
    assert eng.lsel == 1 and eng.x == 1   # lane 1 TX_IDLE is set
