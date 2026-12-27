"""Runs inside GDB. `report` prints the byte on the wire and the call stack behind it
as one line of JSON, for judge.py. `$written()` is for the breakpoint: run.py uses
awatch, because GDB's watch does not stop when a register gets its old value again,
and awatch also sees reads."""
import json
import re

import gdb


def shown(value):
    try:
        if value.type.strip_typedefs().code in (gdb.TYPE_CODE_STRUCT, gdb.TYPE_CODE_UNION, gdb.TYPE_CODE_ARRAY):
            return None
        return value.format_string(symbols=False)
    except gdb.error:
        return None


def variables(frame):
    """Arguments and locals of one frame, as GDB prints them."""
    out = {}
    try:
        block = frame.block()
    except RuntimeError:
        return out
    while block and not block.is_global and not block.is_static:
        for symbol in block:
            if (symbol.is_variable or symbol.is_argument) and symbol.name not in out:
                out[symbol.name] = shown(symbol.value(frame))
        if block.function:
            break
        block = block.superblock
    return {name: text for name, text in out.items() if text and 'optimized out' not in text}


class Report(gdb.Command):
    """report: the byte and the call stack as JSON"""

    def __init__(self):
        super().__init__('report', gdb.COMMAND_USER)

    def invoke(self, argument, from_tty):
        said = gdb.execute('monitor here', to_string=True)
        byte = re.search(r'byte (\d+)(?: of \d+)?: (read|write) 0x(\w+), (\d+)', said)
        stack, frame = [], gdb.newest_frame()
        while frame:
            at = frame.find_sal()
            stack.append([frame.name(), at.symtab.filename if at.symtab else '?', at.line, variables(frame)])
            frame = frame.older()
        print('@@' + json.dumps(dict(
            byte=byte and int(byte[1]), kind=byte and byte[2], address=byte and int(byte[3], 16),
            value=byte and int(byte[4]), stack=stack)), flush=True)


class Finish(gdb.Command):
    """finish-run: let the program go to its end, unless it is there"""

    def __init__(self):
        super().__init__('finish-run', gdb.COMMAND_USER)

    def invoke(self, argument, from_tty):
        gdb.execute('delete')
        if gdb.newest_frame().name() != 'finished':
            gdb.execute('tbreak finished')
            gdb.execute('continue')


class Written(gdb.Function):
    """$written(): whether the byte that the chip holds now is on its way to a device"""

    def __init__(self):
        super().__init__('written')

    def invoke(self):
        return ': write ' in gdb.execute('monitor here', to_string=True)


Report()
Finish()
Written()
