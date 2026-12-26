# The run for the website: where the program was at every byte. It prints lines
# of JSON, and export.py puts them together. run.sh has connected GDB.
set pagination off
set confirm off
set remotetimeout 120
# Code comes from the ELF file. Over JTAG it would take most of the time
set trust-readonly-sections on
load
monitor record all
# The first time that the program reads the limit back
rwatch *(unsigned char *) 0xc0500018
continue
delete
python
import json
import re

MAIN_FILE = 'thermostat.c'

def shown(value):
    text = value.format_string(format='d')
    return None if 'optimized out' in text else text

def here():
    """The byte GDB stands on, the call stack behind it, and the variables of the
    program: the locals of its innermost function, and its globals."""
    said = gdb.execute('monitor here', to_string=True)
    number, kind, address, value = re.search(
        r'byte (\d+)(?: of \d+)?: (read|write) 0x(\w+), (\d+)', said).groups()
    stack, variables, found, frame = [], {}, False, gdb.newest_frame()
    while frame:
        at = frame.find_sal()
        stack.append([frame.name(), at.symtab.filename, at.line])
        if at.symtab.filename == MAIN_FILE and not found:
            found, block = True, frame.block()
            while True:
                for symbol in block:
                    if symbol.is_variable or symbol.is_argument:
                        variables[symbol.name] = shown(symbol.value(frame))
                if block.function:
                    break
                block = block.superblock
        frame = frame.older()
    for name in 'alarm_at', 'rounds':
        variables[name] = shown(gdb.parse_and_eval(name))
    return dict(byte=int(number), kind=kind, address=int(address, 16), value=int(value),
                stack=stack, variables=variables)

def say(**what):
    print('@@' + json.dumps(what))

byte = here()
last = byte['byte']
say(at=byte)
while byte['byte'] > 1:
    gdb.execute('reverse-stepi', to_string=True)
    byte = here()
    say(at=byte)
gdb.execute('continue', to_string=True)
assert here()['byte'] == last
gdb.execute('watch *(unsigned char *) 0xc0500018', to_string=True)
print(gdb.execute('reverse-continue', to_string=True))
say(who=here()['byte'])
end
