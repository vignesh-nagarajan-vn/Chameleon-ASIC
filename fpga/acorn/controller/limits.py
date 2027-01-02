"""Where the debugger cannot give the right answer, and what it says then. Three cases, by the rules in more.md:

    relay       a client asks a server, and the server writes. Who wrote is the server, and who wanted it is not known
    stripped    the same server without debug information
    same        two equal calls in two branches, which the compiler makes into one instruction"""

import asyncio
import json
import os
import re
import subprocess
import time

import brief
import others
import pi
import steps
import who

HERE = os.path.dirname(os.path.abspath(__file__))
LOOK = """python
import json, os, re
found, frame = [], gdb.newest_frame()
while frame:
    at = frame.find_sal()
    if at.symtab and at.symtab.fullname().startswith(os.environ['HOME_OF_IT']):
        doubt = []
        if re.search(r' -O[1-9sgz]', gdb.execute('info source', to_string=True) if not frame.select() else ''):
            # The compiler may make one instruction from equal calls. So look for lines of this file with the same text
            text = [row.strip() for row in open(at.symtab.fullname())]
            first = frame.function().line
            last = next((n for n in range(first, len(text)) if open(at.symtab.fullname()).read().splitlines()[n] == '}'), len(text))
            doubt = [n + 1 for n in range(first, last) if text[n] == text[at.line - 1] and n + 1 != at.line]
        found.insert(0, dict(function=frame.name(), line=at.line, or_line=doubt))
    frame = frame.older()
print('@@' + json.dumps(found), flush=True)
end
"""


def look(folder):
    def inside(pid):
        out = subprocess.run(['gdb-multiarch', '-nx', '-q', '-batch', '-p', str(pid), '-x', folder + '/look.gdb'], capture_output=True, text=True,
                             timeout=30, env=dict(os.environ, HOME_OF_IT=folder))
        return json.loads(re.search(r'@@(\[.*\])', out.stdout)[1])
    return inside


def line_of(text, number=0):
    with open(os.path.join(HERE, 'relay.c')) as f:
        return [n for n, row in enumerate(f, 1) if text in row][number]


async def limits(say, rounds):
    folder, rows = os.path.join(pi.BUILD, 'limits'), []
    os.makedirs(folder, exist_ok=True)
    with open(folder + '/look.gdb', 'w') as f:
        f.write(LOOK)
    pi.sh('cp', os.path.join(HERE, 'relay.c'), folder)
    pi.sh('gcc', '-O2', '-g', '-gno-statement-frontiers', '-w', '-o', folder + '/relay', folder + '/relay.c')
    pi.sh('strip', '-o', folder + '/bare', folder + '/relay')
    env = dict(os.environ, BUS=who.DEVICE, AT=folder + '/socket')
    async with brief.Brief() as wire:
        await steps.quiet(wire)
        for k in range(rounds):
            for case in 'relay', 'stripped', 'same 0', 'same 1':
                others.fresh(wire)
                server = None
                if case in ('relay', 'stripped'):
                    server = subprocess.Popen([folder + ('/relay' if case == 'relay' else '/bare'), 'serve'], env=env)
                    await asyncio.sleep(0.3)
                words = ['ask', str(k + 30)] if server else case.split()
                got = await others.stop(wire, [folder + '/relay', *words], 0x500042, 0, look(folder), env=env)
                row = dict(name=case, round=k, said=got)
                stack = got.get('stack')
                if server:
                    row['server_named'] = got.get('pid') == server.pid
                    row['client_named'] = bool(got.get('mine'))
                    row['line_said'] = stack[-1]['line'] if stack else None
                    row['save_line'] = line_of('return ioctl(bus')
                    server.kill()
                    server.wait()
                else:
                    at = next((s for s in stack or [] if s['function'] == 'same'), None)
                    row['true'] = line_of('sum += save(0x77)', 0 if case == 'same 1' else 1)
                    row['line'], row['or_line'] = (at['line'], at['or_line']) if at else (None, [])
                rows.append(row)
                say(row)
    return rows
