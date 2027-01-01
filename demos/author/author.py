"""`monitor author` of demos/wire-to-code: the chain behind the byte where GDB stands, as text."""

import rewind

KEPT = {}       # the last second run: (program, its time, the bytes): the run


def answer(program, events, right=None, register=False):
    """events: [(device, read, register, index, value)] from the start of the program to this byte."""
    if not program:
        return 'I do not know which program this is: start the bench with PROGRAM=the ELF file.\n'
    if events is None:
        return 'I do not know: the recording has a gap, or its begin is gone.\n'
    if not events or events[-1][1] and not register:
        return 'The device sent this byte. Nobody in the program computed it.\n' if events else 'No byte has passed.\n'
    key = program, tuple(events)
    try:
        if key not in KEPT:
            KEPT.clear()
            KEPT[key] = rewind.Rewind(program, events)
        again = KEPT[key]
        k = again.bus.numbers[-1]
        steps = again.chain(again.pointer(k) if register else k, right)
    except rewind.Unknown as reason:
        return 'I do not know: %s.\n' % reason
    except IndexError:
        return 'I do not know: %s.\n' % (again.problem or 'the second run has no such byte')
    return ''.join('%s%s\n' % (step, '   (on the call stack)' if step.stacked else '') for step in steps)
