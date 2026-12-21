"""ISA v1.4 LD and ST (docs/isa.md section 4.7), one test per rule.

Expected values are worked out by hand from isa.md 4.7 and architecture.md
section 2, not from the model's code. Engine e started with
`Model.start_before` first issues at clock e + 4; with DIV 1.0 it ticks
every 4 clocks. An LD or ST issued in slot clock s accesses memory in clock
s + 2 and completes at its next tick.
"""

from chameleon import asm, isa, model


def make(src, engine=0, base=0, m=None, **cfg):
    m = m or model.Model()
    p = asm.assemble_one('.program t\n' + src, base)
    m.load_program(engine, p, start=True, **cfg)
    return m, m.engines[engine]


def run_to(m, clock):
    """Step until `cycle == clock` (clock `clock` not yet executed)."""
    while m.cycle < clock:
        m.step()


def issue_clocks(m, eng, clocks):
    out = []
    for _ in range(clocks):
        before = eng.issues
        c = m.cycle
        m.step()
        if eng.issues != before:
            out.append(c)
    return out


# ---------------------------------------------------------- addressing

def test_address_modes_abs_x_y():
    src = ('set x, 1000\nset y, 3\n'
           'ld x, [x + 30]\n'          # (1000 + 30) mod 1024 = 6
           'ld y, [y + d]\n'           # 3 + d
           'halt\nd: .word 7\n.word 8\n.word 9\n.word 0x1234\n')
    m, eng = make(src)
    m.mem[6] = 0xABCD0042
    m.run(80)
    assert eng.x == 0x0042            # X = w[15:0]
    assert eng.y == 0x1234            # word at d + 3
    m, eng = make('ld x, [0x3F0]\nhalt\n')
    m.mem[0x3F0] = 0x55
    m.run(40)
    assert eng.x == 0x55


def test_inc_on_completion_and_wraps():
    m, eng = make('set x, 0xFFFF\nld y, [x++ + 11]\nhalt\n')
    m.mem[10] = 0x77                  # (0xFFFF + 11) mod 1024 = 10
    m.run(60)
    assert eng.y == 0x77 and eng.x == 0   # 0xFFFF + 1 wraps to 0


def test_inc_ignored_with_abs():
    # Loads x, so an increment of either index register would show.
    w = isa.encode('ld', {'reg': 0, 'base': 0, 'inc': 1, 'off': 9})
    m, eng = make('set y, 5\n.word 0x%08x\nhalt\n' % w)
    m.mem[9] = 0x31
    m.run(60)
    assert eng.x == 0x31 and eng.y == 5


def test_loaded_value_wins_over_inc():
    m, eng = make('set x, 10\nld x, [x++]\nset y, 20\nld xy, [y++]\nhalt\n')
    m.mem[10] = 0x1234
    m.mem[20] = 0x0BCD_0EF0
    m.run(100)
    assert eng.x == 0x0EF0 and eng.y == 0x0BCD


# ---------------------------------------------------------- LD registers

def test_ld_registers():
    m, eng = make('ld osr, [9]\nld isr, [9]\nld xy, [9]\nhalt\n')
    m.mem[9] = 0x89AB_CDEF
    m.run(100)
    assert (eng.osr, eng.osr_bits) == (0x89ABCDEF, 32)
    assert (eng.isr, eng.isr_bits) == (0x89ABCDEF, 32)
    assert (eng.x, eng.y) == (0xCDEF, 0x89AB)


def test_ld_pc_jump_table():
    src = ('set x, 1\nld pc, [x + jumps]\nhalt\n'
           'a: set y, 1\nhalt\nb: set y, 2\nhalt\n'
           'jumps: .word a\n.word b\n')
    m, eng = make(src)
    m.run(60)
    assert eng.y == 2 and eng.status == model.HALTED
    # The loaded PC is taken as is: no "PC advances" wrap (isa.md 4.1).
    m, eng = make('ld pc, [5]\nhalt\nhalt\nset y, 3\nhalt\n.word 0x403\n',
                  wrap_top=1, wrap_bottom=0)
    m.run(60)
    assert eng.y == 3


# ---------------------------------------------------------- ST registers

def test_st_registers():
    src = ('set x, 0x1111\nset y, 0x2222\n'
           'st x, [40]\nst y, [41]\nst xy, [42]\n'
           'mov osr, ~null\nst osr, [43]\n'
           'in x, 4\nst isr, [44]\nhalt\n')
    m, eng = make(src, in_right=0)
    m.run(200)
    assert m.mem[40:45] == [0x1111, 0x2222, 0x2222_1111, 0xFFFFFFFF, 0x1]
    assert eng.osr == 0xFFFFFFFF and eng.osr_bits == 32   # unchanged
    assert eng.isr == 0x1 and eng.isr_bits == 4           # unchanged


def test_st_cycles_is_the_issue_tick():
    m, eng = make('nop\nst cycles, [40]\nhalt\n')
    m.run(40)
    assert m.mem[40] == 8          # st issues in clock 8 (CYCLES reads c)


def test_st_pins_rotated_and_sampled_at_issue():
    # st issues in clock 4 and samples pad(1); its completion tick in clock
    # 8 samples pad(5). The pads change between the two.
    m, eng = make('st pins, [40]\nhalt\n', in_base=4)
    for c in range(40):
        m.pad_in[0] = 0x1E if c <= 3 else 0xE1
        m.step()
    assert m.mem[40] == 0xE1        # 0x1E rotated right by 4


# ---------------------------------------------------------- timing

def test_two_ticks_then_delay():
    m, eng = make('ld x, [9]\nnop\nst x, [9] [2]\nnop\nhalt\n')
    # ld 4 (completes 8), nop 12, st 16 (completes 20, delay 24, 28), nop 32
    assert issue_clocks(m, eng, 50) == [4, 12, 16, 32, 36]


def test_two_ticks_with_divider():
    m, eng = make('ld x, [9]\nnop\nhalt\n', div=0x300)
    # Ticks every 3 slots: 4, 16, 28.
    assert issue_clocks(m, eng, 60) == [4, 28, 40]


def test_old_values_until_completion_and_stalled_status():
    m, eng = make('set x, 10\nld x, [x++]\nhalt\n')
    m.mem[10] = 0x5A
    run_to(m, 9)                    # ld issued in clock 8
    assert eng.x == 10              # neither the load nor the increment yet
    assert (eng.debug_read(5) >> 3) & 1 == 1   # stalled between the ticks
    run_to(m, 13)                   # completion tick in clock 12
    assert eng.x == 0x5A
    assert (eng.debug_read(5) >> 3) & 1 == 0


def test_trace_issue_then_retire():
    m, eng = make('ld x, [9]\nhalt\n')
    trace = {}
    for c in range(12):
        m.step()
        if m.trace['engine'] == 0 and m.trace['tick']:
            trace[c] = (m.trace['issue'], m.trace['retire'], m.trace['pc'])
    assert trace[4] == (1, 0, 0)
    assert trace[8] == (0, 1, 0)


def test_side_set_at_issue_tick():
    m, eng = make('.side_set 1\nld x, [9] side 1\nhalt\n')
    run_to(m, 5)
    assert eng.out & 1


# ---------------------------------------------------------- memory clock

ENGINE0_ST = 'set x, 7\nst x, [100]\nhalt\n'   # st issues in clock 8


def test_st_writes_at_end_of_clock_s_plus_2():
    m, eng = make(ENGINE0_ST)
    run_to(m, 10)
    assert m.mem[100] == 0
    m.step()                         # clock 10 = s + 2
    assert m.mem[100] == 7


def test_ld_reads_in_clock_s_plus_2():
    # Engine 3 issues its ld in clock 7 (access in 9): the old word.
    # Engine 1 issues its ld in clock 9 (access in 11): the new word.
    m, _ = make(ENGINE0_ST)
    m, e3 = make('ld y, [100]\nhalt\n', engine=3, base=200, m=m)
    m, e1 = make('nop\nld y, [100]\nhalt\n', engine=1, base=300, m=m)
    m.run(60)
    assert e3.y == 0 and e1.y == 7


def test_ld_word_is_read_in_s_plus_2_not_at_completion():
    # Engine 1 ticks every 3 slots: its ld issues in clock 5 and reads in
    # clock 7, before engine 0's st writes at the end of clock 10; it
    # completes in clock 17, after the write.
    m, _ = make(ENGINE0_ST)
    m, e1 = make('ld y, [100]\nhalt\n', engine=1, base=300, m=m, div=0x300)
    m.run(60)
    assert e1.y == 0


CODE_WRITER = 'ld osr, [w]\nst osr, [%d]\nhalt\nw: .word 0x%08x\n'
SET_Y_2 = isa.encode('set', {'dst': 3, 'imm': 2})


def test_fetch_before_the_write_sees_the_old_word():
    # st issues in clock 12 and writes at the end of 14. Engine 3 runs the
    # word at 401 in slot 15, fetched in clock 13: the old word.
    m, _ = make(CODE_WRITER % (401, SET_Y_2))
    m, e3 = make('nop [1]\nset y, 1\nhalt\n', engine=3, base=400, m=m)
    m.run(60)
    assert e3.y == 1


def test_fetch_after_the_write_sees_the_new_word():
    # Engine 1 runs the word at 501 in slot 17, fetched in clock 15.
    m, _ = make(CODE_WRITER % (501, SET_Y_2))
    m, e1 = make('nop [2]\nset y, 1\nhalt\n', engine=1, base=500, m=m)
    m.run(60)
    assert e1.y == 2


def test_self_modifying_next_instruction():
    m, eng = make('ld osr, [w]\nst osr, [n]\nn: nop\nhalt\nw: .word 0x%08x\n'
                  % SET_Y_2)
    m.run(60)
    assert eng.y == 2 and eng.status == model.HALTED


# ---------------------------------------------------------- commands

LD_HELD = 'ld x, [w]\nhalt\nw: .word 0x1234\n'


def test_stop_between_ticks_freezes_and_resume_uses_the_held_word():
    m, eng = make(LD_HELD)           # issue 4, read in 6, completion was 8
    run_to(m, 5)
    m.stop(0)                        # takes effect at slot 8
    run_to(m, 20)
    assert eng.status == model.STOPPED and eng.stalled and eng.x == 0
    m.mem[2] = 0x9999                # the word changes during the stop
    m.resume(0)                      # slot 24 resumes, completion at 28
    run_to(m, 29)
    assert eng.x == 0x1234 and eng.pc == 1


def test_start_abandons_the_completion():
    m, eng = make(LD_HELD)
    run_to(m, 5)
    m.stop(0)
    run_to(m, 13)
    m.start(0)                       # slot 16: reset state, first issue 20
    run_to(m, 21)
    # The tick in clock 20 issues the ld at ENTRY again instead of
    # completing the abandoned one.
    assert eng.x == 0 and eng.issues == 2


def test_st_write_is_never_undone():
    for cmd in ('stop', 'start'):
        m, eng = make(ENGINE0_ST)    # st issues in clock 8
        run_to(m, 9)
        m.command(0, cmd)            # acts at slot 12, after the write in 10
        m.run(30)
        assert m.mem[100] == 7, cmd


# ---------------------------------------------------------- faults

def test_reserved_register_or_base_is_illegal_without_effect():
    words = [isa.encode('ld', {'reg': 0}) | (6 << 15),
             isa.encode('st', {'reg': 0}) | (7 << 15),
             isa.encode('st', {'reg': 0, 'base': 0, 'off': 5}) | (3 << 13)]
    for w in words:
        w |= (1 << 21) | (1 << 18)              # with side-set 1
        m, eng = make('.side_set 1\nset x, 9\n.word 0x%08x\nhalt\n' % w)
        before = list(m.mem)
        m.run(40)
        assert eng.status == model.ILLEGAL and eng.pc == 1
        assert eng.out == 0 and eng.x == 9
        assert m.mem == before


# ---------------------------------------------------------- V-44

def _over_stalled(new):
    """Engine 1 stalls on WAIT at 100; engine 0 writes `new` over it."""
    neww = asm.assemble_one('.program q\n' + new + '\n').words[0]
    m = model.Model()
    p0 = asm.assemble_one('.program p0\n    ld isr, [w]\n    st isr, [100]\n'
                          '    halt\nw: .word 0x%08x\n' % neww, 0)
    p1 = asm.assemble_one('.program p1\n    wait 1 flag 0\n    halt\n', 100)
    m.load_program(0, p0, start=True)
    m.load_program(1, p1, start=True)
    m.mem[1001] = 0x1234
    m.run(120)
    return m, m.engines[1]


def test_stalled_instruction_is_refetched():
    # V-44 (RTL): the stalled WAIT is re-fetched, so the word written over
    # it runs at the next tick, without a new issue.
    m, e1 = _over_stalled('set y, 0x77')
    assert e1.y == 0x77 and e1.status == model.HALTED
    assert e1.issues == 2                 # the WAIT and the HALT
    m, e1 = _over_stalled('st cycles, [1000]')
    assert m.mem[1000] != 0 and e1.status == model.HALTED
    m, e1 = _over_stalled('ld y, [1001]')
    assert e1.y == 0x1234 and e1.status == model.HALTED


def test_completion_keeps_the_ld_written_over():
    # V-44: the completion tick of an LD keeps the LD even if its word
    # changed while the engine was stopped between the ticks.
    neww = asm.assemble_one('.program q\n    set x, 0x17\n').words[0]
    m, eng = make(LD_HELD)           # issue 4, completion was 8
    run_to(m, 5)
    m.stop(0)
    run_to(m, 20)
    m.mem[0] = neww                  # the LD's own address
    m.resume(0)
    m.run(40)
    assert eng.x == 0x1234 and eng.status == model.HALTED
