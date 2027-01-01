# A live stop that somebody looks at for longer than LiteI2C waits. Does the debugger say so, before and after,
# and does the bus work again?
set pagination off
set confirm off
set remotetimeout 120
set trust-readonly-sections on
set $pc = __start
monitor patience 24000
watch *(unsigned char *) 0xc0500020
continue
python
import json

def look(what):
    gdb.execute('maintenance flush register-cache', to_string=True)
    stack, frame = [], gdb.newest_frame()
    while frame:
        stack.append('%s:%d' % (frame.name(), frame.find_sal().line))
        frame = frame.older()
    print('@@' + json.dumps(dict(what=what, stack=stack, here=gdb.execute('monitor here', to_string=True).strip(),
                                who=gdb.execute('monitor who', to_string=True).strip(),
                                patience=gdb.execute('monitor patience', to_string=True).strip())), flush=True)

look('first')
for _ in range(50):
    gdb.execute('maintenance flush register-cache', to_string=True)
    gdb.execute('monitor who', to_string=True)
    gdb.execute('backtrace', to_string=True)
    words = gdb.execute('monitor patience', to_string=True).strip()
    if 'too long' in words:
        break
print('@@' + json.dumps(dict(what='too long', patience=words)), flush=True)
gdb.execute('continue')
look('second')
end
