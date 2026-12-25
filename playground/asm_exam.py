"""An exam for the page's assembler, written before that assembler was seen.

The page has its own assembler in JavaScript. This compares it with
tools/chameleon/asm.py on every .cham file of the repository, one line at and
past each limit, random programs that use the whole grammar, and damaged copies
of both. The words, labels, settings and line numbers must be the same, and both
must refuse the same sources at the same line.

    python3 playground/asm_exam.py playground/asm.mjs     # the exam
    python3 playground/asm_exam.py --strength             # is the exam any good?

--strength changes asm.py and the encoder in isa.py, one operator, constant or
condition at a time, and counts the changes that the exam notices.
"""
import argparse
import ast
import copy
import json
import multiprocessing
from pathlib import Path
import random
import re
import subprocess
import sys
import _thread
import threading

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
from chameleon import asm, isa  # noqa: E402

LINE = re.compile(r'line (\d+): ')


def answer(source, base, assembler=asm):
    """What asm.py says, in the shape that asm_exam.mjs prints."""
    try:
        programs = assembler.assemble(source, base)
    except assembler.AsmError as e:
        m = LINE.match(str(e))
        return {'line': int(m.group(1)) if m else None}
    except IndexError:
        # asm.py has no message for a line with a side value or a delay and
        # no instruction. It is a refusal all the same; the line is not known.
        return {'line': 'any'}
    return {'programs': [
        {'name': p.name, 'base': p.base, 'words': p.words, 'lines': p.src_lines, 'labels': p.labels,
         'side': p.side_count, 'bottom': p.wrap_bottom, 'top': p.wrap_top} for p in programs]}


# ------------------------------------------------------------------ the cases
def number(r, lo, hi):
    v = r.choice([lo, hi, r.randint(lo, hi), r.randint(lo, hi)])
    if v < 0:
        return r.choice(['%d', '-0x%x', '-0b{0:b}']).replace('-0x%x', '-0x%x' % -v).replace(
            '-0b{0:b}', '-0b{0:b}'.format(-v)).replace('%d', str(v))
    text = r.choice([str(v)] * 3 + ['0x%x' % v, '0X%X' % v, '0b' + bin(v)[2:], '0o%o' % v, '+%d' % v])
    if r.random() < .05 and len(text) > 3 and text[-2:].isdigit():
        text = text[:-1] + '_' + text[-1]
    return text


def condition(r):
    k = r.randrange(len(isa.CONDS))
    return isa.CONDS[k] + (' ' + number(r, 0, 7) if k in isa.COND_USES_IDX else '')


def address(r, labels):
    where = r.choice(labels) if labels and r.random() < .5 else None
    if r.random() < .3:
        return '[%s]' % (where or number(r, 0, 1023))
    head = r.choice(['x', 'y', 'x++', 'y++', 'X', 'Y++'])
    if r.random() < .3:
        return '[%s]' % head
    space = r.choice(['', ' '])
    return '[%s%s%s%s%s]' % (head, space, r.choice('+-'), space, where or number(r, 0, 1023))


def instruction(r, labels):
    mn = r.choice(['nop', 'halt', 'jmp', 'call', 'ret', 'wait', 'wait', 'set', 'set', 'out', 'in', 'mov', 'mov', 'pull',
                   'push', 'lane', 'lane', 'lane', 'evt', 'ld', 'st', '.word'] + list(isa.ALU_OPS))
    target = r.choice(labels) if labels and r.random() < .7 else number(r, 0, 1023)
    if mn in ('nop', 'halt'):
        return mn
    if mn in ('jmp', 'call'):
        return '%s %s' % (mn, target if r.random() < .3 else condition(r) + ', ' + target)
    if mn == 'ret':
        return mn if r.random() < .3 else 'ret ' + condition(r)
    if mn == 'wait':
        k = r.randrange(len(isa.WAIT_SRCS))
        name = isa.WAIT_SRCS[k]
        pol = '' if name == 'ticks' and r.random() < .5 else r.choice('01') + ' '
        text = 'wait ' + pol + name + (' ' + number(r, 0, 7) if k in isa.WAIT_SRC_USES_IDX else '')
        tail = [t for t in ['timeout'] + (['consume'] if name == 'flag' else []) if r.random() < .4]
        r.shuffle(tail)
        return ' '.join([text] + tail)
    if mn == 'set':
        d = r.choice(isa.SET_DSTS)
        if d in ('x', 'y'):
            return 'set %s, %s' % (d, number(r, -32768, 65535))
        return 'set %s, %s, %s' % (d, number(r, 0, 255), number(r, 0, 255))
    if mn in ('out', 'in'):
        return '%s %s, %s' % (mn, r.choice(isa.OUT_DSTS if mn == 'out' else isa.IN_SRCS), number(r, 1, 32))
    if mn == 'mov':
        return 'mov %s, %s%s' % (r.choice(isa.MOV_DSTS), r.choice(['', '~', '!', '::', ':: ', '~ ']), r.choice(isa.MOV_SRCS))
    if mn in ('pull', 'push'):
        return mn + r.choice([' block', ' noblock'])
    if mn == 'lane':
        crc = r.choice(['tx', 'rx', 'both', 'none', number(r, 0, 3)]) + r.choice(['', ' preset a', ' preset b', ' preset 0', ' preset 1'])
        return 'lane ' + r.choice(['sel ' + number(r, 0, 1), 'mode ' + number(r, 0, 0x7FFF), 'crc reset ' + crc,
                                   'crc reset ' + number(r, 0, 7), 'crc emit', 'rx arm',
                                   'line ' + r.choice(list(isa.LANE_LINE) + [number(r, 0, 3)])])
    if mn == 'evt':
        return 'evt %s%s%s' % (r.choice(isa.EVT_ACTIONS), r.choice([' ', ', ']), number(r, 0, 255))
    if mn in ('ld', 'st'):
        return '%s %s, %s' % (mn, r.choice(isa.LD_REGS if mn == 'ld' else isa.ST_REGS), address(r, labels))
    if mn == '.word':
        return '.word ' + (r.choice(labels) if labels and r.random() < .3 else number(r, -2**31, 2**32 - 1))
    return '%s %s, %s' % (mn, r.choice('xy'), r.choice(['x', 'y', number(r, -32768, 65535)]))


def program(r):
    """A program that asm.py should accept, with odd spacing and case."""
    out = []
    for p in range(r.choice([1, 1, 1, 2])):
        out.append('.program p%d' % p)
        side = r.randrange(4)
        if side or r.random() < .2:
            out.append('.side_set %d' % side)
        n = r.randint(1, 10)
        labels = ['l%d_%s' % (k, r.choice(['a', 'B', '.x', 'loop'])) for k in range(r.randrange(4))]
        places = {label: r.randrange(n) for label in labels}
        bottom, top = sorted(r.randrange(n) for _ in range(2))
        wraps = r.random() < .5
        for k in range(n):
            here = [label for label in labels if places[label] == k]
            if wraps and k == bottom:
                out.append('.wrap_target')
            text = instruction(r, labels)
            if not text.startswith('.word'):
                if side and r.random() < .5:
                    text += ' side ' + number(r, 0, 2**side - 1)
                if r.random() < .3:
                    text += r.choice([' ', '']) + '[%s]' % number(r, 0, 31)
            if r.random() < .1:
                text = text.replace(' ', r.choice(['  ', '\t']))
            if r.random() < .1 and not any(label in text for label in labels):
                text = text.upper()
            joined = r.random() < .5
            for label in here:
                if joined:
                    text = label + ': ' + text
                else:
                    out.append(label + ':')
            out.append('    ' + text + r.choice(['', '', ' ; note', ' // note', ';[3]']))
            if wraps and k == top:
                out.append('.wrap')
    return '\n'.join(out) + r.choice(['', '\n', '\r\n'])


PIECES = ['side 1', '[3]', '[32]', '[', ']', ',', ':', ';', '//', '-1', '0x', '0b2', '99999', '1024', '256', '33', '0', 'x', 'y++',
          'nop', 'lane', 'preset b', 'timeout', 'consume', 'flag 1', '.wrap', '.wrap_target', '.side_set 4', '.side_set 2',
          '.program', '.program q', '.word', '.word -2147483649', '.data 1', 'lost:', 'jmp lost', 'pull', 'push block x',
          'wait pin 0', 'wait 1 flag', 'ld x, [x+]', 'ld pc, [y - 3]', 'st pins, [x+-4]', 'mov x, 3', 'mov x, ::y',
          'set pins, 1', 'lane crc reset both preset', 'lane crc reset 4 preset a', 'evt sig', 'add x', 'halt x', 'ret pin']


EDGES = [-32769, -32768, -1024, -1023, -1, 0, 1, 2, 3, 4, 5, 7, 8, 31, 32, 33, 255, 256, 1022, 1023, 1024, 32767, 32768, 65535, 65536,
         2**31, 2**32 - 1, 2**32]


def damage(r, source):
    """One to three small edits, most of them on a line that holds something."""
    lines = source.split('\n')
    for _ in range(r.choice([1, 1, 1, 2, 3])):
        full = [k for k, text in enumerate(lines) if text.strip() and not text.lstrip().startswith((';', '//'))]
        if not full:
            break
        k = r.choice(full)
        kind = r.randrange(10)
        words = lines[k].split()
        if kind == 0:
            del lines[k]
        elif kind == 1:
            lines.insert(k, r.choice(PIECES))
        elif kind == 2:
            lines.insert(k, lines[r.choice(full)])
        elif kind == 3:
            del words[r.randrange(len(words))]
            lines[k] = ' '.join(words)
        elif kind == 4:
            words.insert(r.randint(0, len(words)), r.choice(PIECES))
            lines[k] = ' '.join(words)
        elif kind == 5:
            words[r.randrange(len(words))] = r.choice(PIECES)
            lines[k] = ' '.join(words)
        elif kind in (6, 7) and re.search(r'\d+', lines[k]):
            at = r.choice(list(re.finditer(r'-?\b\d+\b|\d+', lines[k])))
            lines[k] = lines[k][:at.start()] + str(r.choice(EDGES)) + lines[k][at.end():]
        else:
            at = r.randrange(len(lines[k]))
            lines[k] = lines[k][:at] + r.choice(['', r.choice('0123456789xy,[]:.;+-~! _side')]) + lines[k][at + 1:]
    return '\n'.join(lines)


# One step past every limit, and a wrong word in every place that takes a name.
LIMITS = ['set x, 65535', 'set x, 65536', 'set y, -32768', 'set y, -32769', 'jmp pin 7, 0', 'jmp pin 8, 0', 'jmp pin -1, 0',
          'jmp pin, 0', 'jmp x-- 1, 0', 'jmp 1023', 'jmp 1024', 'jmp -1', 'ret x--, x--', 'ret pin 1, 0', 'wait 1 pin 8',
          'wait 1 pin -1', 'wait 2 pin 0', 'wait pin 0', 'wait 1 oops', 'wait 1 lane 0 consume', 'wait 1 flag 0 consume consume',
          'wait 1 ticks timeout timeout', 'set pins, 255, 255', 'set pins, 256, 0', 'set pins, 0, 256', 'set pindirs, -1, 0',
          'set pins, 0, -1', 'set oops, 1', 'out oops, 1', 'out x, 0', 'out x, 32', 'out x, 33', 'in oops, 1', 'in x, 0', 'in x, 33',
          'in pc, 1', 'out crc, 1', 'mov oops, x', 'mov x, oops', 'mov null, x', 'mov x, pc', 'lane sel 1', 'lane sel 2', 'lane sel -1',
          'lane mode 0x7fff', 'lane mode 0x8000', 'lane mode -1', 'lane crc', 'lane crc oops', 'lane rx', 'lane rx reset', 'lane oops 1',
          'lane sel reset tx', 'lane line reset tx', 'lane crc reset 7', 'lane crc reset 8', 'lane crc reset -1', 'lane crc reset 4 preset b',
          'lane crc reset tx preset c', 'lane crc reset tx oops b', 'lane line 3', 'lane line 4', 'lane line -1', 'lane line oops',
          'evt sig 255', 'evt sig 256', 'evt sig -1', 'evt oops 1', 'ld x, [x + 1023]', 'ld x, [x + 1024]', 'ld x, [x - 1023]',
          'ld x, [x - 1024]', 'ld x, [x - -1023]', 'ld x, [x - -1024]', 'ld x, [1024]', 'ld x, x]', 'ld x, [x', 'ld , [x]', 'ld [3]',
          'st pc, [0]', 'ld pins, [0]', 'ld x, []', 'ld x, [xy]', 'add z, 1', 'add x, z', 'cmp y, 65536', 'add x, -32769', 'pull', 'push x',
          'nop [31]', 'nop [32]', 'nop [-1]', 'nop side 7', 'nop side 8', 'nop side -1', '.word 4294967295', '.word 4294967296',
          '.word -2147483648', '.word -2147483649', '.word 1 side 1', '.word 1 [1]', '.word lost', 'halt 1', 'oops', '.oops']


def cases(seed, count):
    r = random.Random(seed)
    files = [p.read_text(encoding='utf-8') for p in sorted(ROOT.glob('*/**/*.cham')) if '.build' not in p.parts]
    out = [(f, base) for f in files for base in (0, 100, 1000)]
    out += [('.program p\n.side_set 3\n%s\n' % line, 0) for line in LIMITS]
    short = [f for f in files if len(f) < 4000]
    for _ in range(count):
        out.append((program(r), r.choice([0, 0, 7, 1015])))
    for _ in range(count):
        out.append((damage(r, r.choice(short) if r.random() < .3 else program(r)), r.choice([0, 0, 512])))
    return out


def differs(want, got):
    """None, or what is wrong with an answer."""
    if 'crash' in got:
        return 'crash: ' + got['crash']
    if 'line' in want:
        if 'programs' in got:
            return 'accepted, asm.py refuses at line %s' % want['line']
        if want['line'] == 'any':
            return None if isinstance(got['line'], int) else 'no line number'
        return None if got['line'] == want['line'] else 'refused at line %s, asm.py at %s' % (got['line'], want['line'])
    if 'programs' not in got:
        return 'refused, asm.py accepts: ' + str(got.get('error'))
    if len(want['programs']) != len(got['programs']):
        return 'number of programs'
    for w, g in zip(want['programs'], got['programs']):
        for key in w:
            if w[key] != g[key]:
                return '%s of %s: %s, asm.py says %s' % (key, w['name'], g[key], w[key])
    return None


def exam(module, seed, count):
    todo = cases(seed, count)
    text = json.dumps([{'source': s, 'base': b} for s, b in todo])
    run = subprocess.run(['node', str(ROOT / 'playground' / 'asm_exam.mjs'), str(Path(module).resolve())],
                         input=text, capture_output=True, text=True, encoding='utf-8', check=False)
    if run.returncode:
        sys.exit('the module did not run:\n' + run.stderr)
    wrong = refused = 0
    for (source, base), got in zip(todo, json.loads(run.stdout), strict=True):
        want = answer(source, base)
        refused += 'line' in want
        problem = differs(want, got)
        if problem:
            wrong += 1
            if wrong <= 10:
                print('--- base %d: %s\n%s\n' % (base, problem, source if len(source) < 1500 else source[:1500] + '...'))
    print('asm_exam: %d sources, %d of them refused by asm.py, %d different' % (len(todo), refused, wrong))
    return 1 if wrong else 0


# --------------------------------------------------------------- the strength
SWAPS = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
         ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.And: ast.Or, ast.Or: ast.And,
         ast.Add: ast.Sub, ast.Sub: ast.Add, ast.BitOr: ast.BitAnd, ast.BitAnd: ast.BitOr, ast.LShift: ast.RShift,
         ast.Mult: ast.Add}
SKIP = {'main', 'assemble_file', 'assemble_one', '__repr__', 'config', 'entry'}


def places(tree, only):
    """Every spot that a change can hit, as (line, function that changes it)."""
    for top in tree.body:
        for node in ([top] if not only or getattr(top, 'name', None) in only else []):
            if getattr(node, 'name', None) in SKIP:
                continue
            quiet = {id(x) for n in ast.walk(node) if isinstance(n, ast.Raise) or (
                isinstance(n, ast.FunctionDef) and n.name in SKIP) for x in ast.walk(n)}
            for n in ast.walk(node):
                if id(n) in quiet:
                    continue
                if isinstance(n, ast.Compare) and type(n.ops[0]) in SWAPS:
                    yield n.lineno, lambda n=n: n.ops.__setitem__(0, SWAPS[type(n.ops[0])]())
                elif isinstance(n, (ast.BoolOp, ast.BinOp, ast.AugAssign)) and type(n.op) in SWAPS:
                    yield n.lineno, lambda n=n: setattr(n, 'op', SWAPS[type(n.op)]())
                elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
                    yield n.lineno, lambda n=n: (setattr(n, 'op', ast.UAdd()), setattr(n, 'operand', ast.Call(ast.Name('bool', ast.Load()), [n.operand], [])))
                elif isinstance(n, ast.Constant) and type(n.value) is int:
                    yield n.lineno, lambda n=n: setattr(n, 'value', n.value + 1)


def load(asm_tree, isa_tree):
    """asm.py and isa.py from (changed) syntax trees, as fresh modules."""
    import types
    i, a = types.ModuleType('exam_isa'), types.ModuleType('exam_asm')
    exec(compile(ast.fix_missing_locations(isa_tree), 'isa.py', 'exec'), i.__dict__)
    asm_tree.body = [n for n in asm_tree.body if not isinstance(n, ast.ImportFrom)]
    a.__dict__['isa'] = i
    exec(compile(ast.fix_missing_locations(asm_tree), 'asm.py', 'exec'), a.__dict__)
    return a


def prepare(todo):
    global _todo, _trees
    _todo = todo
    _trees = [ast.parse((ROOT / 'tools/chameleon' / f).read_text(encoding='utf-8')) for f in ('asm.py', 'isa.py')]


def noticed(job):
    """Index of the first case that tells a changed assembler apart, or None.
    A change that never ends is noticed too."""
    which, k = job
    changed = copy.deepcopy(_trees)
    line, change = list(places(changed[which], ONLY[which]))[k]
    change()
    at = 0
    stop = threading.Timer(HANG, _thread.interrupt_main)
    stop.start()
    try:
        module = load(*changed)
        for at, (source, base, want) in enumerate(_todo):
            if answer(source, base, module) != want:
                return which, line, at
        return which, line, None
    except (Exception, KeyboardInterrupt):
        return which, line, at
    finally:
        stop.cancel()


HANG = 60       # seconds
ONLY = (None, {'encode'})


def strength(seed, count, sample):
    jobs = []
    for which, name in enumerate(('asm.py', 'isa.py')):
        tree = ast.parse((ROOT / 'tools/chameleon' / name).read_text(encoding='utf-8'))
        jobs += [(which, k) for k in range(len(list(places(tree, ONLY[which]))))]
    total = len(jobs)
    if sample and sample < total:
        jobs = random.Random(seed).sample(jobs, sample)
    todo = [(s, b, answer(s, b)) for s, b in cases(seed, count)]
    todo.sort(key=lambda case: len(case[0]))
    with multiprocessing.Pool(4, prepare, (todo,)) as pool:
        results = pool.map(noticed, jobs, chunksize=4)
    missed = sorted((w, line) for w, line, at in results if at is None)
    for which, line in missed:
        name = ('asm.py', 'isa.py')[which]
        print('not noticed: %s:%d: %s' % (name, line, (ROOT / 'tools/chameleon' / name).read_text(encoding='utf-8').split('\n')[line - 1].strip()))
    print('asm_exam: %d of %d changes noticed (%d possible)' % (len(jobs) - len(missed), len(jobs), total))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('module', nargs='?')
    p.add_argument('--strength', action='store_true')
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--count', type=int, default=3000, help='random programs, and as many damaged ones')
    p.add_argument('--sample', type=int, default=0, help='with --strength: only so many changes')
    a = p.parse_args()
    if a.strength:
        strength(a.seed, a.count, a.sample)
    elif a.module:
        sys.exit(exam(a.module, a.seed, a.count))
    else:
        p.error('name the module, or use --strength')
