# One random program (lines.py). It stops at one byte on the live bus, runs to the
# end, and goes back through all of them. It prints lines of JSON. $live and $back
# are two addresses on the bus. lines.py has connected GDB.
set pagination off
set confirm off
set remotetimeout 120
set trust-readonly-sections on
load
monitor record all
python
import json
import os
import re

FOLDER = os.getcwd() + '/'

def here():
    """The byte GDB stands on, and the call stack behind it, outermost first."""
    number, kind, address, value = re.search(
        r'byte (\d+)(?: of \d+)?: (read|write) 0x(\w+), (\d+)',
        gdb.execute('monitor here', to_string=True)).groups()
    stack, frame = [], gdb.newest_frame()
    while frame:
        at = frame.find_sal()
        file = at.symtab.filename if at.symtab else '?'
        stack.insert(0, '%s:%s:%d' % (frame.name(), os.path.relpath(file) if FOLDER in file else file, at.line))
        frame = frame.older()
    return dict(byte=int(number), kind=kind[0], address=int(address, 16), value=int(value),
                calls=int(gdb.parse_and_eval('calls')), stack=stack)

def say(what, **more):
    print('@@' + json.dumps(dict(more, what=what)), flush=True)

gdb.execute('break finished')
gdb.execute('awatch *(unsigned char *) $live')
gdb.execute('continue')
say('live', **here())
gdb.execute('delete 2')
gdb.execute('continue')
say('end', function=gdb.newest_frame().name())
gdb.execute('delete 1')
gdb.execute('awatch *(unsigned char *) $back')
gdb.execute('reverse-continue')
say('back', **here())
gdb.execute('delete 3')
# From the last byte to the first
gdb.execute('continue')
while True:
    gdb.execute('reverse-stepi', to_string=True)
    byte = here()
    say('byte', **byte)
    if byte['byte'] == 1:
        break
end
