"""Temporary: cuts the functions of chip.js into pieces of LIMIT characters, as js_backend.ml would. recut.py IN OUT LIMIT"""
import re, sys
t, limit = open(sys.argv[1]).read(), int(sys.argv[3])
size = int(re.search(r's=new Int32Array\((\d+)\)', t).group(1))
stmts = []
parts = list(re.finditer(r'^function (c\d+)\(\)\{\n(.*?)^\}\n', t, re.S | re.M))
for m in parts:
    here = m.group(1)
    stmts += [(here, l) for l in m.group(2).splitlines()]
chunk, n, c, last = [], 0, 0, None
for here, l in stmts:
    n += len(l)
    if n > limit or (last and here != last):
        c, n = c + 1, 0
    last = here
    chunk.append(c)
let = re.compile(r'const v(\d+)=(s\[\d+\]=)?')
home, slot, fresh = {}, {}, {}
for k, (here, l) in zip(chunk, stmts):
    m = let.match(l)
    if m:
        home[m.group(1)] = k
        if m.group(2): slot[m.group(1)] = int(m.group(2)[2:-2])
use = re.compile(r'\bv(\d+)\b')
for k, (here, l) in zip(chunk, stmts):
    for v in use.findall(l):
        if home[v] != k and v not in slot:
            slot[v] = fresh[v] = size
            size += 1
out, at = [], None
for k, (here, l) in zip(chunk, stmts):
    if k != at:
        out.append(('}\n' if at is not None else '') + f'function c{k}(){{\n')
        at = k
    m = let.match(l)
    head = f'const v{m.group(1)}=' + (f's[{slot[m.group(1)]}]=' if m.group(1) in slot else '') if m else ''
    body = l[m.end():] if m else l
    out.append(head + use.sub(lambda x: x.group(0) if home[x.group(1)] == k else f's[{slot[x.group(1)]}]', body) + '\n')
out.append('}\n')
t = t[:parts[0].start()] + ''.join(out) + t[parts[-1].end():]
t = re.sub(r's=new Int32Array\(\d+\)', f's=new Int32Array({size})', t, count=1)
t = re.sub(r'function clock\(\)\{(c\d+\(\);)+', 'function clock(){' + ''.join(f'c{k}();' for k in range(at + 1)), t)
open(sys.argv[2], 'w').write(t)
print(limit, 'pieces', at + 1, 'words', size)
