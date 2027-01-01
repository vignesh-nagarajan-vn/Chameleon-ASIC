# Three random programs in three threads (lines.py). It runs to the end with every byte recorded, and
# goes back through all of them. It prints lines of JSON. $back is an address on the bus.
set pagination off
set confirm off
set remotetimeout 120
set trust-readonly-sections on
set $pc = __start
monitor record all
python
import json
import os
import re

def here():
    """The byte GDB stands on, and the call stack behind it, outermost first."""
    number, kind, address, value = re.search(
        r'byte (\d+)(?: of \d+)?: (read|write) 0x(\w+), (\d+)',
        gdb.execute('monitor here', to_string=True)).groups()
    gdb.execute('maintenance flush register-cache', to_string=True)
    stack, frame, broken = [], None, None
    try:
        frame = gdb.newest_frame()
        while frame:
            at = frame.find_sal()
            file = at.symtab.filename if at.symtab else '?'
            stack.insert(0, '%s:%s:%d' % (frame.name(), os.path.basename(file), at.line))
            frame = frame.older()
    except gdb.error as error:
        broken = str(error)
    calls = {}
    for name in 'calls_a', 'calls_b', 'calls_c':
        try:
            calls[name] = int(gdb.parse_and_eval(name))
        except gdb.error:
            calls[name] = None
    return dict(byte=int(number), kind=kind[0], address=int(address, 16), value=int(value), calls=calls,
                stack=stack, broken=broken, who=gdb.execute('monitor who', to_string=True).strip())

def say(what, **more):
    print('@@' + json.dumps(dict(more, what=what)), flush=True)

gdb.execute('break all_finished')
gdb.execute('continue')
say('end', function=gdb.newest_frame().name())
gdb.execute('delete 1')
gdb.execute('awatch *(unsigned char *) $back')
gdb.execute('reverse-continue')
say('back', **here())
gdb.execute('delete 2')
# From the last byte to the first
gdb.execute('continue')
while True:
    gdb.execute('reverse-stepi', to_string=True)
    byte = here()
    say('byte', **byte)
    if byte['byte'] == 1:
        break
end
