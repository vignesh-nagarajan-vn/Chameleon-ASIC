"""Golden model tests. Expected values are worked out by hand from
docs/isa.md and docs/architecture.md, not from the model's own code.

Ruling R11: `make` starts engines with `Model.start_before`, as if the start
pulse came in clock -1. It takes effect at the engine's slot clock e
(divider cleared, no issue), so engine e first issues at clock e + 4."""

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
        assert tick_clocks(m, eng, 20) == [e + 4, e + 8, e + 12, e + 16]


def test_divider_one_and_a_half():
    # isa.md section 2: DIV = 1.5 ticks in divider slots 0, 1, 3, 4, 6, 7,
    # counted from the first slot after the start slot (R11).
    m, eng = make('loop: jmp loop\n', div=0x180)
    slots = [c // 4 - 1 for c in tick_clocks(m, eng, 4 * 9)]
    assert slots == [0, 1, 3, 4, 6, 7]


@given(st.integers(0x100, 0x1000))
def test_divider_average_period(div):
    m, eng = make('loop: jmp loop\n', div=div)
    n_slots = 512
    ticks = len(tick_clocks(m, eng, 4 * n_slots))
    # One slot goes to the start (R11); the rest tick every DIV slots.
    assert abs(ticks - (n_slots - 1) * 256.0 / div) <= 1


def test_timing_contract_delay():
    m, eng = make('nop [2]\nnop\nnop [5]\nhalt\n', engine=1)
    assert issue_clocks(m, eng, 60) == [5 + 4 * t for t in (0, 3, 4, 10)]
    assert eng.status == model.HALTED


def test_timing_contract_with_divider():
    m, eng = make('nop [1]\nnop\nhalt\n', div=0x300)  # tick every 3 slots
    assert issue_clocks(m, eng, 100) == [4, 28, 40]


# ------------------------------------------------------------ pins

def test_output_latency_two_clocks():
    m, eng = make('set pins, 0x01, 0x01\nhalt\n')
    seen = []
    for _ in range(8):
        seen.append(m.pad_out(0)[0])
        m.step()
    assert seen == [0] * 6 + [1, 1]   # written in clock 4, at the pad in 6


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
    # The wait issues at clock 4; HALT issues one tick after it completes.
    # A pad high from clock 5 is seen at clock 8 (c - 3), so the wait
    # completes at 8, halt at 12.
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
    # `in` issues at clock 12 and sees the pad from clock 9.
    m, eng = make('nop [1]\nin pins, 8\nhalt\n', in_base=6, in_right=0)
    m.pad_in[0] = 0b01000000
    m.run(20)
    assert eng.isr == 0b00000001


# ------------------------------------------------------------ flow

def test_jmp_x_decrement_always():
    m, eng = make('set x, 0\njmp x--, 0\nhalt\n')
    m.run(16)
    assert eng.status == model.HALTED and eng.x == 0xFFFF


def test_bitloop_count():
    m, eng = make('set x, 7\nset y, 0\nl: add y, 1\njmp x--, l\nhalt\n')
    m.run(200)
    assert eng.y == 8


def test_wrap():
    m, eng = make('set y, 0\n.wrap_target\nadd y, 1\n.wrap\nhalt\n')
    m.run(4 * 12)     # 11 ticks: one set, ten adds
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
    m.run(16)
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
    assert issue_clocks(m, eng, 60) == [4, 8, 12, 28]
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
    assert issue_clocks(m, eng, 40) == [4, 8, 24]
    m, eng = make('set x, 0\nwait ticks\nhalt\n')
    assert issue_clocks(m, eng, 40) == [4, 8, 12]


def test_wait_ticks_ignores_pol():
    # R13.
    for pol in (0, 1):
        m, eng = make('set x, 2\nwait %d ticks\nhalt\n' % pol)
        assert issue_clocks(m, eng, 40) == [4, 8, 20]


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
    assert eng.irq_code == 0x2A and m.irqs == [(4, 0, 0x2A)]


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
    assert len(eng.rx) == 2 and eng.stalled and eng.isr_bits == 0
    m.host_pop(0)
    m.run(8)
    assert len(eng.rx) == 2


def test_push_noblock_overflow():
    m, eng = make('l: push noblock\njmp l\n')
    m.run(200)
    assert len(eng.rx) == 2 and eng.rx_overflow


def test_txe_false_with_data():
    m, eng = make('jmp txe, 2\nhalt\nset x, 1\nhalt\n')
    assert m.host_push(0, 7)
    m.run(20)
    assert eng.x == 0   # FIFO not empty: no jump


# FIFO depth is 2 (D-20, architecture.md sections 3 and 3.1).

def test_d20_third_host_push_is_ignored():
    m, eng = make('pull block\nout x, 32\npull block\nout y, 32\n'
                  'pull block\nhalt\n')
    assert m.host_push(0, 0x11) and m.host_push(0, 0x22)
    assert not m.host_push(0, 0x33)
    m.step()                               # visible from the next clock
    assert eng.tx == [0x11, 0x22]
    m.run(80)
    assert (eng.x, eng.y) == (0x11, 0x22)
    assert eng.stalled and eng.pc == 4     # the third word never arrived


def test_d20_rxf_and_status_bit5_after_two_pushes():
    m, eng = make('push block\nmov x, status\npush block\nmov y, status\n'
                  'jmp rxf, 6\nhalt\nevt sig 0x01\nhalt\n')
    m.run(80)
    assert (eng.x >> 5) & 1 == 0           # one word: not full
    assert (eng.y >> 5) & 1 == 1           # two words: full
    assert m.flags == 0x01                 # jmp rxf taken
    assert eng.status == model.HALTED


def test_d20_push_block_stalls_on_third_word():
    m, eng = make('l: push block\njmp l\n')
    m.run(200)
    assert len(eng.rx) == 2 and eng.stalled and eng.pc == 0
    assert not eng.rx_overflow
    m.host_pop(0)                          # clock 200, engine 0's slot
    m.run(4)
    assert eng.stalled                     # the engine still saw it full
    m.run(4)                               # tick at 204: the push completes
    assert len(eng.rx) == 2 and not eng.stalled and eng.pc == 1


def test_d20_push_noblock_overflows_on_third_word():
    body = ''.join('set x, %d\nmov isr, x\npush noblock\n' % v
                   for v in (1, 2, 3))
    m, eng = make(body + 'halt\n')
    m.run(4 * 12)
    assert eng.status == model.HALTED
    assert eng.rx == [1, 2] and eng.rx_overflow and eng.isr == 0
    m, eng = make(body.rsplit('set x, 3', 1)[0] + 'halt\n')
    m.run(4 * 9)
    assert eng.rx == [1, 2] and not eng.rx_overflow


def test_out_isr_and_pc():
    m, eng = make('set x, 0x4\nmov osr, x\nout pc, 10\nhalt\nset y, 7\n'
                  'halt\n')
    m.run(40)
    assert eng.y == 7


def test_cycles():
    m, eng = make('in cycles, 32\nmov x, cycles\nhalt\n', engine=1)
    m.run(40)
    assert eng.isr == 5 and eng.x == 9     # R8: CYCLES read in clock c is c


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


# ------------------------------------------------------------ lanes
# Full lane behavior is in test_lane.py.

def test_lane_select_and_jmp_lane():
    m, eng = make('lane sel 1\njmp lane 0, 3\nhalt\nset x, 1\nhalt\n')
    m.run(40)
    assert eng.lsel == 1 and eng.x == 1   # lane 1 TX_IDLE is set


# ------------------------------------------------------------ rulings (D-19)

def test_r1_samples_during_delay_ticks():
    # Ticks at 4 (nop), 8 and 12 (delay), wait at 16. The pad rises at 6:
    # the delay tick at 12 already samples 1 (pad 9), so the wait sees no
    # edge. Sampling only at issue would compare with clock 4 and fire.
    m, eng = make('nop [2]\nwait 1 edge 0\nhalt\n')
    for c in range(60):
        m.pad_in[0] = 1 if c >= 6 else 0
        m.step()
    assert eng.status == model.RUNNING and eng.stalled


def test_r4_stack_fault_has_no_effect():
    m, eng = make('.side_set 1\nset x, 5\ncall a\na: call b\n'
                  'b: call x--, 0 side 1\n')
    m.run(80)
    assert eng.status == model.STACK
    assert eng.x == 5 and eng.out == 0 and eng.pc == 3
    assert eng.stack == [2, 3]
    m, eng = make('.side_set 1\nset y, 2\nret y-- side 1\n')
    m.run(40)
    assert eng.status == model.STACK
    assert eng.y == 2 and eng.out == 0 and eng.pc == 1


def test_r4_halt_applies_side_set_and_keeps_pc():
    m, eng = make('.side_set 1\nnop\nhalt side 1\nnop\n')
    m.run(40)
    assert eng.status == model.HALTED and eng.out == 1 and eng.pc == 1


def test_r10_div_below_one_is_stored_and_acts_as_one():
    for div in (0, 0x80, 0xFF):
        m, eng = make('loop: jmp loop\n', div=div)
        assert eng.cfg.div == div
        assert tick_clocks(m, eng, 20) == [4, 8, 12, 16]
        # Acting as 1.0 leaves no divider debt: raising DIV to 2.0 later
        # gives a tick every second slot at once, not a burst of ticks.
        m.run(400)
        eng.cfg.update(div=0x200)
        ticks = tick_clocks(m, eng, 32)
        assert [b - a for a, b in zip(ticks, ticks[1:])] == [8] * 3


def test_r11_start_takes_effect_at_next_slot():
    m = model.Model()
    m.load(asm.assemble_one('.program t\nl: jmp l\n').words)
    m.run(7)
    m.start(1)    # pulse in clock 7: next slot of engine 1 is 9
    m.start(3)    # pulse in slot clock 7 itself: takes effect at 11
    eng1, eng3 = m.engines[1], m.engines[3]
    seen = {1: [], 3: []}
    for _ in range(12):
        c = m.cycle
        t1, t3 = eng1.ticks, eng3.ticks
        m.step()
        if eng1.ticks != t1:
            seen[1].append(c)
        if eng3.ticks != t3:
            seen[3].append(c)
    assert seen == {1: [13, 17], 3: [15]}


def test_r11_restart_clears_divider_and_pc():
    m, eng = make('nop\nhalt\n', div=0x180)
    m.run(40)
    assert eng.status == model.HALTED and eng.pc == 1
    eng.acc = 0x123          # leftover divider state
    m.start(0)               # pulse in clock 40, a slot clock of engine 0
    c0 = m.cycle             # so it takes effect at 44, first issue at 48
    assert [c - c0 for c in issue_clocks(m, eng, 16)] == [8, 12]
    assert eng.status == model.HALTED


def test_r12_host_flag_write_set_wins():
    # Engine 0 sets flag 0 in clock 4 while the host clears it: set wins.
    m, eng = make('evt sig 0x01\nevt clr 0x02\nhalt\n')
    m.host_write_flags(0x02, 0x02)       # clock 0: host sets flag 1
    m.run(4)
    m.host_write_flags(0x00, 0x01)       # clock 4: host clears flag 0
    m.step()
    assert m.flags == 0x03
    m.run(3)
    m.host_write_flags(0x02, 0x02)       # clock 8: engine clears, host sets
    m.step()
    assert m.flags == 0x03
    m.host_write_flags(0x00, 0x03)       # no engine write: host clear wins
    m.step()
    assert m.flags == 0x00


def test_r13_shift_carry_and_mov_fit():
    m, eng = make('set x, 0xFFFF\nshl x, 17\nset y, 0x8001\nshl y, 16\n'
                  'halt\n')
    m.run(40)
    assert (eng.x, eng.y, eng.c) == (0, 0, 1)    # shl 16 shifts out bit 0
    m, eng = make('set x, 0xFFFF\nshr x, 17\nhalt\n')
    m.run(40)
    assert (eng.x, eng.c) == (0, 0)
    m, eng = make('set x, 0x00F0\nmov pins, ~x\nmov y, ::x\nhalt\n')
    m.run(40)
    assert eng.out == 0x0F and eng.y == 0x0F00


# ------------------------------------------------------------ host commands
# architecture.md 3.1: start, stop and resume are pulses in clock c that take
# effect at the engine's first slot clock s > c; nothing executes in s.

def test_reset_run_state_is_stopped():
    m = model.Model()
    assert all(e.status == model.STOPPED for e in m.engines)
    assert model.STOPPED == 'STOPPED'      # names from architecture.md 3.1
    assert model.RUN_STATE_CODE == {model.STOPPED: 0, model.RUNNING: 1,
                                    model.HALTED: 2, model.ILLEGAL: 3,
                                    model.STACK: 4}
    m.run(40)
    assert all(e.ticks == 0 for e in m.engines)


def test_start_loads_reset_state_but_keeps_config_and_fifos():
    m, eng = make('.side_set 1\nset x, 5\nset y, 6\nmov tmo, x\n'
                  'lane sel 1\nset pins, 0xFF, 0x0F\nset pindirs, 0xFF, 0x03\n'
                  'mov isr, x\nmov osr, y\nwait 1 pin 0 timeout\n'
                  'evt irq 0x2a\npush noblock\npush noblock\npush noblock\n'
                  'call f\nf: halt side 1\n', div=0x180)
    m.run(200)
    assert eng.status == model.HALTED and eng.rx_overflow and eng.irq
    assert eng.x == 5 and eng.t == 1 and eng.stack and eng.lsel == 1
    m.host_push(0, 0x77)         # clock 200
    m.run(4)
    m.start(0)                   # pulse in clock 204, own slot: s = 208
    m.run(5)                     # through slot clock s
    st = eng.arch_state()
    assert st == {'pc': 0, 'x': 0, 'y': 0, 'osr': 0, 'osr_bits': 0,
                  'isr': 0, 'isr_bits': 0, 'z': 0, 'c': 0, 't': 0,
                  'stack': [], 'tmo': 0, 'lsel': 0,
                  'out': 0x0F, 'oe': 0x03,            # R17: start keeps pins
                  'status': model.RUNNING, 'rx_overflow': False,
                  'irq': False}
    assert eng.irq_code == 0 and eng.acc == 0 and not eng.stalled
    assert eng.cfg.div == 0x180 and eng.cfg.side_count == 1
    assert eng.tx == [0x77] and len(eng.rx) == 2     # FIFOs not cleared


def test_command_in_own_slot_waits_four_clocks():
    m, eng = make('l: add x, 1\njmp l\n')
    m.run(40)
    m.stop(0)                    # pulse in clock 40, engine 0's own slot
    ticks = tick_clocks(m, eng, 20)
    assert ticks == [40]         # executes in 40, stops in 44
    assert eng.status == model.STOPPED


def test_stop_pulse_takes_effect_at_next_slot():
    m, eng = make('l: add x, 1\njmp l\n', engine=2)
    m.run(41)
    m.stop(2)                    # pulse in clock 41: s = 42
    assert tick_clocks(m, eng, 20) == []
    assert eng.status == model.STOPPED


def test_stop_keeps_state_and_resume_clears_divider():
    m, eng = make('l: add x, 1\njmp l\n', div=0x180)
    m.run(33)
    m.stop(0)                    # pulse in clock 33: s = 36
    m.run(4)
    before = eng.arch_state()
    m.run(200)
    after = eng.arch_state()
    assert after == before and after['status'] == model.STOPPED
    assert eng.acc == 0x100      # left by slot 8; would skip the next slot
    m.run(1)                     # now at clock 238
    m.resume(0)                  # s = 240, first tick at 244
    seen = tick_clocks(m, eng, 4 * 7)
    # Divider cleared at 240: DIV 1.5 then ticks in slots 0, 1, 3, 4 after.
    assert seen == [244, 248, 256, 260]
    assert eng.status == model.RUNNING


def test_resume_mid_delay_continues_remaining_ticks():
    # V-17. nop issues at 4; delay ticks 8, 12 run before the stop (s = 16).
    m, eng = make('nop [5]\nset x, 1\nhalt\n')
    m.run(13)
    m.stop(0)
    m.run(37)                    # now at clock 50
    m.resume(0)                  # s = 52; delay ticks 56, 60, 64
    assert issue_clocks(m, eng, 40) == [68, 72]
    assert eng.x == 1 and eng.status == model.HALTED


def test_resume_mid_stall_reevaluates():
    m, eng = make('.side_set 1\npull block side 1\nout x, 8\nhalt\n',
                  pull_bits=8)
    m.run(21)
    assert eng.stalled
    m.stop(0)                    # s = 24
    m.run(23)
    m.host_push(0, 0x5A)         # clock 44
    m.run(20)
    assert eng.status == model.STOPPED and eng.x == 0
    m.resume(0)                  # clock 64: s = 68, tick at 72 completes
    assert issue_clocks(m, eng, 20) == [76, 80]
    assert eng.x == 0x5A


def test_pulse_in_the_consuming_slot_stays_pending():
    # V-38 (RTL, lockstep seed 4): a resume pulsed in clock 10 is consumed
    # in slot clock 12; a second resume pulsed in clock 12 itself sets the
    # flag again and acts in slot 16, so the halted engine re-evaluates its
    # HALT at 20, not 16.
    m, eng = make('halt\n')
    m.run(9)
    assert eng.status == model.HALTED
    m.run(1)                     # now at clock 10
    m.resume(0)                  # s = 12
    m.run(2)
    m.resume(0)                  # pulse in slot clock 12: acts at 16
    assert issue_clocks(m, eng, 12) == [20]


def _pending_commands(first, second, gap=1):
    """Pulse two commands into a STOPPED engine 0 before slot clock 4."""
    m = model.Model()
    m.load(asm.assemble_one('.program t\nl: jmp l\n').words)
    m.run(1)
    getattr(m, first)(0)          # clock 1
    m.run(gap)
    getattr(m, second)(0)         # clock 1 + gap, still before slot 4
    return m, m.engines[0]


def test_r15_start_wins_whatever_the_order():
    for order in (('start', 'stop'), ('stop', 'start'),
                  ('resume', 'start'), ('start', 'resume')):
        m, eng = _pending_commands(*order)
        m.run(40)
        assert eng.status == model.RUNNING, order
        assert eng.ticks == 9, order        # ticks 8 .. 40: first at s + 4


def test_r15_stop_wins_over_resume_and_losers_clear():
    for order in (('stop', 'resume'), ('resume', 'stop')):
        m, eng = _pending_commands(*order)
        m.run(40)
        # V-21: the losing resume does not linger to run at the next slot.
        assert eng.status == model.STOPPED and eng.ticks == 0, order


def test_r15_flag_pulsed_in_the_slot_waits():
    # A stop pulsed in clock 1 is due at slot 4; a start pulsed in clock 4
    # itself (R14) waits for slot 8, so the engine stops, then starts.
    m = model.Model()
    m.load(asm.assemble_one('.program t\nl: jmp l\n').words)
    m.start_before(0)
    m.run(1)
    m.stop(0)
    m.run(3)
    m.start(0)                    # clock 4
    m.step()
    assert m.engines[0].status == model.STOPPED
    assert tick_clocks(m, m.engines[0], 20) == [12, 16, 20, 24]


def test_r17_restart_does_not_glitch_pads():
    m, eng = make('set pindirs, 0xFF, 0x81\nset pins, 0xFF, 0x81\nhalt\n')
    m.run(40)
    seen = set()
    m.start(0)
    for _ in range(40):
        seen.add(m.pad_out(0))
        m.step()
    assert seen == {(0x81, 0x81)}
    assert model.Model().engines[0].out == 0     # chip reset clears pins


def test_r16_resume_reevaluates_halt_illegal_and_stack():
    m, eng = make('.side_set 1\nhalt side 1\n')
    m.run(20)
    eng.out = 0                   # pretend the pin was changed
    issues = eng.issues
    m.resume(0)
    m.run(12)
    assert eng.status == model.HALTED and eng.issues == issues + 1
    assert eng.out == 1           # the HALT ran again with its side-set
    m, eng = make('set x, 3\ncall a\na: call b\nb: call x--, 0\n')
    m.run(60)
    assert eng.status == model.STACK and eng.pc == 3
    t = eng.ticks
    m.resume(0)
    m.run(12)
    assert eng.status == model.STACK and eng.ticks == t + 1 and eng.x == 3
    m, eng = make('.word 0x78000000\n')   # opcode 15, reserved
    m.run(20)
    t = eng.ticks
    m.stop(0)
    m.run(8)
    assert eng.status == model.STOPPED
    m.resume(0)
    m.run(12)
    assert eng.status == model.ILLEGAL and eng.ticks == t + 1


def test_r16_stop_freezes_previous_sample():
    # The wait's last sample before the stop is 0; the pin rises while
    # stopped. On resume the first sample is 1 against the frozen 0: edge.
    m, eng = make('wait 1 edge 0\nset x, 1\nhalt\n')
    m.run(9)
    m.stop(0)                     # clock 9: s = 12, last tick at 8
    for c in range(9, 41):
        m.pad_in[0] = 1 if c >= 20 else 0
        m.step()
    m.resume(0)                   # clock 41: s = 44, tick at 48
    m.pad_in[0] = 1
    assert issue_clocks(m, eng, 12) == [52]
    assert eng.x == 1
    # Pin high all along: the frozen previous sample is 1, so no edge.
    m, eng = make('nop [1]\nwait 1 edge 0\nhalt\n')
    m.pad_in[0] = 1
    m.run(13)
    m.stop(0)
    m.run(28)
    m.resume(0)
    m.run(40)
    assert eng.stalled and eng.status == model.RUNNING


def test_r18_host_access_judged_at_start_of_clock():
    m, eng = make('pull block\nhalt\n')
    assert m.host_push(0, 1) and m.host_push(0, 2)
    m.run(4)
    assert not m.host_push(0, 3)  # clock 4: the engine pops, but too late
    m.step()
    assert eng.tx == [2]
    assert m.host_push(0, 3)
    m, eng = make('set x, 7\nmov isr, x\npush block\nhalt\n')
    m.run(12)
    assert m.host_pop(0) is None  # clock 12: the engine pushes, too late
    m.step()
    assert m.host_pop(0) == 7


def test_v54_consume_writes_at_a_timeout():
    # The wait times out while the host clears the flag: the set wins.
    kept = 0
    for clock in range(30):
        m, eng = make('wait 0 flag 0 consume timeout\nhalt\n')
        m.flags = 1
        for _ in range(30):
            if m.cycle == clock:
                m.host_write_flags(0, 1)
            m.step()
        kept += eng.t and m.flags & 1
    assert kept == 1


def test_r19_consume_counts_as_engine_set():
    # `wait 0 flag 0 consume` completes in clock 4 and writes flag 0 to 1;
    # a host clear in the same clock loses.
    m, eng = make('wait 0 flag 0 consume\nhalt\n')
    m.run(4)
    m.host_write_flags(0x00, 0x01)
    m.step()
    assert m.flags == 0x01


def test_host_push_visible_next_clock():
    m, eng = make('l: jmp txe, l\nset x, 1\nhalt\n')
    m.run(8)
    m.host_push(0, 1)            # clock 8: the jmp in clock 8 sees empty
    # jmp at 8 loops, jmp at 12 falls through, set at 16, halt at 20.
    assert issue_clocks(m, eng, 20) == [8, 12, 16, 20]


def test_host_flag_write_visible_next_clock():
    # V-20: a host flag write in clock c is seen by engines from c + 1.
    m, eng = make('l: jmp !flag 0, l\nset x, 1\nhalt\n')
    m.run(8)
    m.host_write_flags(0x01, 0x01)   # clock 8: the jmp in clock 8 sees 0
    # jmp at 8 loops, jmp at 12 falls through, set at 16, halt at 20.
    assert issue_clocks(m, eng, 20) == [8, 12, 16, 20]
