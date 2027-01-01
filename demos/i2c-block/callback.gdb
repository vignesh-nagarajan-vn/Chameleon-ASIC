# A transfer that nobody waits for. Three stops at its bytes, and who is named?
set pagination off
set confirm off
set remotetimeout 120
set trust-readonly-sections on
set $pc = __start
monitor record all
watch *(unsigned char *) 0xc0510022
continue
python
import json
gdb.execute('maintenance flush register-cache', to_string=True)
stack, frame = [], gdb.newest_frame()
while frame:
    stack.append('%s:%d' % (frame.name(), frame.find_sal().line))
    frame = frame.older()
print('@@' + json.dumps(dict(what='stop', stack=stack, here=gdb.execute('monitor here', to_string=True).strip(),
                            who=gdb.execute('monitor who', to_string=True).strip())), flush=True)
end
backtrace
