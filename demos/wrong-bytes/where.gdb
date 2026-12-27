# Which line of the driver asked for each byte. The chip holds the bus at every
# byte while the program's registers and stack are read. Then GDB goes back
# through all of them. where.py has connected GDB, and prints the lines of JSON.
set pagination off
set confirm off
set remotetimeout 120
set trust-readonly-sections on
load
monitor record all
break finished
continue
delete
python
import json
import re

def here():
    number, kind, address, value = re.search(
        r'byte (\d+)(?: of \d+)?: (read|write) 0x(\w+), (\d+)',
        gdb.execute('monitor here', to_string=True)).groups()
    stack, frame = [], gdb.newest_frame()
    while frame:
        at = frame.find_sal()
        if at.symtab:
            stack.append('%s %s:%d' % (frame.name(), at.symtab.filename, at.line))
        frame = frame.older()
    return dict(byte=int(number), kind=kind, address=int(address, 16), value=int(value), stack=stack)

while True:
    gdb.execute('reverse-stepi', to_string=True)
    byte = here()
    print('@@' + json.dumps(byte), flush=True)
    if byte['byte'] == 1:
        break
end
