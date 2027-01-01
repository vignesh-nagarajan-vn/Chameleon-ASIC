# From a wrong value on the wire to the thread and the line of C that wrote it.
set pagination off
set confirm off
set remotetimeout 120
set trust-readonly-sections on
set $pc = __start
monitor record all
break limit_is_wrong
break all_is_well
continue
python
import json
import re

def say(what, **more):
    print('@@' + json.dumps(dict(more, what=what)), flush=True)

def look(what):
    gdb.execute('maintenance flush register-cache', to_string=True)
    stack, frame = [], gdb.newest_frame()
    while frame:
        stack.append('%s:%d' % (frame.name(), frame.find_sal().line))
        frame = frame.older()
    say(what, stack=stack, here=gdb.execute('monitor here', to_string=True).strip(),
        who=gdb.execute('monitor who', to_string=True).strip())

end = gdb.newest_frame().name()
say('end', function=end, limit=int(gdb.parse_and_eval('limit')))
if end == 'limit_is_wrong':
    # Who wrote the limit last? Back to that byte.
    gdb.execute('delete')
    gdb.execute('watch *(unsigned char *) 0xc0500020')
    gdb.execute('reverse-continue')
    look('back')
    gdb.execute('backtrace')
end
