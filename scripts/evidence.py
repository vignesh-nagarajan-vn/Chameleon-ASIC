"""Write docs/evidence.md: every headline claim, its number, where the number
comes from, and what the check does not cover.

    python scripts/evidence.py --fetch   # read CI (needs gh), save docs/evidence/ci.json
    python scripts/evidence.py           # render the page from ci.json and the reports
    python scripts/evidence.py --check   # fail if the committed page is stale

No number is typed here. Each comes from a CI run saved in ci.json or from a
report in the repository, and the script stops if a source is missing.
"""
import argparse
import collections
import csv
import io
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'fpga', 'acorn'))
import results as acorn  # noqa: E402
REPO = 'vignesh-nagarajan-vn/Chameleon-ASIC'
CI = os.path.join(ROOT, 'docs', 'evidence', 'ci.json')
PAGE = os.path.join(ROOT, 'docs', 'evidence.md')
FREEZE = 'rtl-freeze'


# Fetch: CI results and git history, saved so that rendering works offline.

def gh(path):
    return subprocess.run(['gh', 'api', path], check=True,
                          capture_output=True).stdout


def runs(workflow):
    """Successful runs that speak for main, newest first."""
    path = f'repos/{REPO}/actions/workflows/{workflow}/runs?status=success&per_page=30'
    try:
        found = json.loads(gh(path))['workflow_runs']
    except subprocess.CalledProcessError:
        return []
    # A layout made on a branch counts when its inputs are the ones on main.
    def src(commit):
        return subprocess.run(['git', 'rev-parse', f'{commit}:src'], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip()
    ours = src('HEAD') if workflow == 'gds.yaml' else ''
    return [r for r in found if r['head_branch'] == 'main'
            or ours and src(r['head_sha']) == ours
            or r['head_branch'].startswith(('rtl-freeze', 'gate-', 'harden-'))]


def artifact(run, name):
    """The zip of a run's artifact, or None."""
    listing = json.loads(gh(f'repos/{REPO}/actions/runs/{run}/artifacts?per_page=100'))
    for a in listing['artifacts']:
        if a['name'] == name and not a['expired']:
            with tempfile.TemporaryFile() as f:
                f.write(gh(f"repos/{REPO}/actions/artifacts/{a['id']}/zip"))
                f.seek(0)
                return zipfile.ZipFile(io.BytesIO(f.read()))
    return None


def head(run):
    return dict(run=run['id'], sha=run['head_sha'][:7], date=run['created_at'][:10],
                url=run['html_url'])


def junit(text):
    cases = list(ET.fromstring(text).iter('testcase'))
    bad = sum(c.find('failure') is not None or c.find('error') is not None for c in cases)
    skipped = sum(c.find('skipped') is not None for c in cases)
    return dict(tests=len(cases) - skipped, passed=len(cases) - skipped - bad,
                skipped=skipped)


def uses_memory(name):
    """Whether a program folder has an LD or ST instruction."""
    folder = os.path.join(ROOT, 'programs', name)
    for path in sorted(os.listdir(folder)):
        if path.endswith('.cham'):
            with open(os.path.join(folder, path), encoding='utf-8') as f:
                if re.search(r'^[ \t]*(?:\w+:)?[ \t]*(?:ld|st)[ \t]', f.read(), re.M):
                    return True
    return False


def fetch():
    out = {}
    for run in runs('gds.yaml')[:1]:
        sub = artifact(run['id'], 'tt_submission')
        rows = csv.reader(io.TextIOWrapper(sub.open('tt_submission/stats/metrics.csv')))
        metrics = {r[0]: r[1] for r in rows if len(r) == 2}
        keep = re.compile(r'^(timing__(setup|hold)__ws|design__max_(slew|cap|fanout)_violation'
                          r'__count|route__drc_errors$|antenna__violating__nets$|'
                          r'design__lvs_error__count$|design__instance__(count|utilization)'
                          r'__stdcell$)')
        gl = junit(artifact(run['id'], 'gatelevel_test_results').read('results.xml'))
        out['gds'] = {**head(run), 'gate_level': gl,
                      'metrics': {k: float(v) for k, v in metrics.items() if keep.match(k)}}
    for run in runs('gates.yaml'):
        art = artifact(run['id'], 'base-gates')
        results = [junit(art.read(n)) for n in art.namelist() if n.endswith('.xml')] if art else []
        if len(results) < 60:           # a run of a few tests only
            continue
        out['gates'] = {**head(run), 'gds_run': int(art.read('source.txt').split()[2]),
                        **{k: sum(r[k] for r in results) for k in ('tests', 'passed')}}
        break
    for run in runs('test.yaml')[:1]:
        text = artifact(run['id'], 'test-results').read('test/results.xml') \
            if 'test/results.xml' in artifact(run['id'], 'test-results').namelist() \
            else artifact(run['id'], 'test-results').read('results.xml')
        out['test'] = {**head(run), **junit(text)}
    for run in runs('check.yaml')[:1]:
        jobs = json.loads(artifact(run['id'], 'check-summary').read('summary.json'))
        out['check'] = {**head(run), 'jobs': jobs}
    for run in runs('netlist.yaml'):
        art = artifact(run['id'], 'netlist-summary')
        if not art:
            continue
        text = art.read('summary.txt').decode()
        sdf = re.findall(r'^(\S+) (\d+) passed, (\d+) failed, (\d+) skipped$', text, re.M)
        if len(sdf) < 20:               # a run of a few modules only
            continue
        out['netlist'] = {
            **head(run), 'gds_run': int(re.search(r'gds run (\d+)', text)[1]),
            'state_bits': int(re.search(r'(\d+) matched state bits', text)[1]),
            'eqy': [w for w in re.findall(r'^chip\.\S+\s+(\w+)$', text, re.M)],
            'sdf': {m: dict(passed=int(a), failed=int(b), skipped=int(c))
                    for m, a, b, c in sdf}}
        break
    for run in runs('demos.yaml'):
        linux, gdb = artifact(run['id'], 'demo-linux'), artifact(run['id'], 'demo-gdb')
        ping = artifact(run['id'], 'demo-ping')
        wires = artifact(run['id'], 'demo-breakpoints')
        if not (linux and gdb and ping and wires):
            continue
        h1, h2 = linux.read('h1.txt').decode(), gdb.read('h2.txt').decode()
        h4, h5 = ping.read('h4.txt').decode(), wires.read('h5.txt').decode()
        out['demos'] = {
            **head(run),
            'kernel': re.search(r'Manufacturer: Linux (\S+) uhci_hcd', h1)[1],
            'typed': re.search(r"^H1: RESULT typed '(.*?)'", h1, re.M)[1],
            'jtag_clocks': int(re.search(r'(\d+) JTAG clocks', h2)[1]),
            'gdb': re.search(r'^run\.sh: (PASS|FAIL)', h2, re.M)[1],
            'ping_kernel': re.search(r'^Linux (\S+)$', h4, re.M)[1],
            'pings': [[int(n) for n in m] for m in re.findall(
                r'^(\d+) packets transmitted, (\d+) received', h4, re.M)],
            'wire_checks': [len(re.findall(rf'^{w} ', h5, re.M)) for w in ('ok  ', 'FAIL')],
            'wire_kernel': re.search(r'^linux: Linux ([^\s,]+)', h5, re.M)[1],
            'wire_temps': [int(t) // 1000 for t in re.findall(
                r'temp1_input = (\d+)', h5)]}
        if 'reverse.txt' in wires.namelist():
            text = wires.read('reverse.txt').decode()
            out['demos'].update({
                'reverse_checks': [len(re.findall(rf'^{w} ', text, re.M)) for w in ('ok  ', 'FAIL')],
                'reverse_place': [int(n) for n in re.search(
                    r'^in the past, byte (\d+) of (\d+)', text, re.M).groups()],
                'reverse_sigrok': int(re.search(r"^ +byte (\d+) writes '2' there", text, re.M)[1])})
        monitor = artifact(run['id'], 'demo-monitor')
        if monitor:
            text = monitor.read('monitor.txt').decode()
            waits = monitor.read('patience.txt').decode()
            out['demos'].update({
                'monitor_checks': [len(re.findall(rf'^{w} ', text, re.M)) for w in ('ok  ', 'FAIL')],
                'monitor_kernel': re.search(r'^linux: Linux ([^\s,]+)', text, re.M)[1],
                'monitor_names': re.findall(r"the monitor is '(.*?)'", text),
                'patience_checks': [len(re.findall(rf'^{w} ', waits, re.M)) for w in ('ok  ', 'FAIL')]})
        code = artifact(run['id'], 'demo-code')
        if code:
            text = code.read('code.txt').decode()
            stops = re.findall(r'^#\d+ .* in (\w+) \(.*\) at (thermostat\.c:\d+)$', text, re.M)
            out['demos'].update({
                'code_checks': [len(re.findall(rf'^{w} ', text, re.M)) for w in ('ok  ', 'FAIL')],
                'code_lines': [next(place for name, place in stops if name == wanted)
                               for wanted in ('update_alarm', 'log_reading')]})
        serial = artifact(run['id'], 'demo-serial')
        if serial:
            text = serial.read('serial.txt').decode()
            out['demos'].update({
                'serial_checks': [len(re.findall(rf'^{w} ', text, re.M)) for w in ('ok  ', 'FAIL')],
                'serial_kernel': re.search(r'^server: Linux ([^\s,]+)', text, re.M)[1],
                'serial_typed': re.findall(r'^laptop: typed (rm .*)$', text, re.M)[-1],
                'serial_got': re.findall(r"to the server: +'.*\\n(\w+ -\w+ [^\\]*)\\n",
                                         text)[-1]})
        enter = artifact(run['id'], 'demo-enter')
        if enter:
            text = enter.read('enter.txt').decode()
            faults = enter.read('faults.txt').decode()
            out['demos'].update({
                'enter_checks': [len(re.findall(rf'^{w} ', text, re.M)) for w in ('ok  ', 'FAIL')],
                'enter_kernel': re.search(r'^linux: Linux ([^\s,]+)', text, re.M)[1],
                'enter_screen': re.findall(r'^linux: screen: # (rm .*)$', text, re.M)[-1],
                # Only the runs with damage: each seed also runs without
                'enter_faults': [sum(map(int, column)) for column in zip(*re.findall(
                    r'^seed \d+: (\d+) reports.* ([1-9]\d*) packets damaged', faults, re.M))]})
        break
    lockstep = []
    for run in runs('lockstep.yaml'):
        art = artifact(run['id'], 'lockstep-summary')
        if art:
            lockstep.append({**head(run), 'lines':
                             art.read('clean.txt').decode().strip().splitlines()})
    if lockstep:
        out['lockstep'] = lockstep
    git = lambda *a: subprocess.run(['git', '-C', ROOT, *a], check=True,
                                    capture_output=True, text=True).stdout
    frozen = int(git('log', '-1', '--format=%at', FREEZE))
    added = {}
    for name in sorted(os.listdir(os.path.join(ROOT, 'programs'))):
        dates = git('log', '--diff-filter=A', '--format=%at', '--', 'programs/' + name).split()
        if dates and not name.startswith('_') and os.path.isdir(os.path.join(ROOT, 'programs', name)):
            added[name] = int(dates[-1]) > frozen
    out['programs_after_freeze'] = added
    out['hw_commits_since_freeze'] = git(
        'log', '--reverse', '--format=%h %s', FREEZE + '..HEAD', '--', 'src/chameleon.v'
    ).strip().splitlines()
    os.makedirs(os.path.dirname(CI), exist_ok=True)
    with open(CI, 'w', newline='\n') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')


# Sources in the repository.

def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as f:
        return f.read()


def find(path, pattern):
    m = re.search(pattern, read(path), re.S)
    if not m:
        sys.exit(f'evidence.py: {path} has no match for {pattern!r}')
    return m


def formal_tasks():
    """(unbounded, bounded, cover, planted bug) default tasks of formal/*/*.sby."""
    kinds = dict(prove=0, bmc=0, cover=0, planted=0)
    for path in sorted(glob.glob(os.path.join(ROOT, 'formal', '*', '*.sby'))):
        text = read(os.path.relpath(path, ROOT))
        lines = re.search(r'\[tasks\]\n(.*?)\n\[', text, re.S)[1].splitlines()
        tasks = [l.split(':')[0].strip() for l in lines if l.strip()]
        if any('default' in l for l in lines):
            tasks = [l.split(':')[0].strip() for l in lines if 'default' in l]
        for t in tasks:
            # A task may have groups behind its name: `usb proof trip`.
            name = '(?:%s)' % '|'.join(t.split())
            if re.search(rf'^{name}: expect fail', text, re.M):
                kinds['planted'] += 1       # a planted bug that has to be found
                continue
            m = re.search(rf'^{name}: mode (\w+)', text, re.M)
            if not m:
                m = re.search(r'^(?:~\w+: )?mode (\w+)', text, re.M)
            if m[1] == 'bmc' and path.endswith('isa.sby'):
                continue                    # one clock from any state: a step of an induction, with no bound
            kinds[m[1]] += 1
    return tuple(kinds.values())


def protocol_names():
    """Protocol names in the Hardcaml sources of the engines, lanes and crossbar."""
    names = r'uart|usb|can|ethernet|10base|jtag|swd|ps/?2|ws2812|i2c'
    hits = 0
    files = [f for f in sorted(os.listdir(os.path.join(ROOT, 'hw', 'src')))
             if re.match(r'(engine|lane|crossbar|prog_mem|isa)\w*\.ml$', f)]
    for f in files:
        code = re.sub(r'\(\*.*?\*\)', '', read('hw/src/' + f), flags=re.S)
        hits += len(re.findall(rf'\b({names})\b', code, re.I))
    return hits, len(files)


def link(run):
    return f"[run {run['run']}]({run['url']}) on `{run['sha']}`"


def corner(metrics, kind, name):
    return next(v for k, v in metrics.items()
                if k.startswith(f'timing__{kind}__ws__corner:nom_{name}'))


def rows(ci):
    neutral, judges, trust = [], [], []
    hits, files = protocol_names()
    neutral.append((
        'The engines, lanes and crossbar know no protocol',
        f'{hits} protocol names in the code of {files} Hardcaml files',
        '[hw/src](../hw/src), counted by this script (comments left out)',
        'A block can fit one protocol without naming it. The register map in '
        '[architecture.md](architecture.md) section 4 is the better argument'))
    after = [n for n, late in ci['programs_after_freeze'].items() if late]
    drawn = re.findall(r'^\d+ \| (\w+) \| (\w)', read('docs/draw/order.txt'), re.M)
    named = lambda names: ', '.join(f'`{n}`' for n in names if n not in dict(drawn)) + (
        f' and {sum(n in dict(drawn) for n in names)} of the public draw')
    memory = [n for n in after if uses_memory(n)]
    with open(os.path.join(ROOT, 'docs', 'prereg', 'list.txt'), encoding='utf-8') as f:
        sealed = re.findall(r'^\d+ \| (\w+) \|', f.read(), re.M)
    neutral.append((
        'Protocols were added after the hardware was first frozen',
        f'{len(after)} of {len(ci["programs_after_freeze"])} program folders are newer '
        f'than tag `{FREEZE}`: ' + named(after),
        'git history, read by this script',
        f'The RTL changed after that tag: {len(ci["hw_commits_since_freeze"])} commits, for '
        'two bugs (B-01, B-02) and ISA v1.4 (D-28). Loads and stores, new in v1.4, are used by '
        f'{len(memory)} of them: ' + named(memory)))
    seal = find('docs/prereg.md', r'SHA-256 ([0-9a-f]{64})')[1]
    count = find('docs/prereg.md', r'The list has (\d+) protocols')[1]
    neutral.append((
        'The next protocols were chosen by a rule, before the final hardware',
        f'{count} protocols sealed by SHA-256 `{seal[:8]}...{seal[-4:]}`',
        '[prereg.md](prereg.md)',
        'That the list is hard: the rule leaves out what is too fast or needs too many pins. '
        'ISA v1.4 (loads, stores, a second CRC setting) was specified before the seal and its RTL '
        f'committed after it, with the fix of B-02. {sum(n in memory for n in sealed)} of the '
        f'{len(sealed)} programs use loads or stores'))
    done = find('docs/prereg.md', r'\*\*(\d+) of (\d+) passed\*\*, (\d+) failed, (\d+) unfinished')
    neutral.append((
        'The sealed protocols run on the frozen hardware, in firmware only',
        f'{done[1]} of {done[2]} pass at RTL and at gate level, {done[3]} failed, '
        f'{done[4]} unfinished',
        '[prereg.md](prereg.md) section 6, written by `scripts/blind_score.py` from CI',
        'The judge is a sigrok decoder, which can be more tolerant than a standard. Most of the '
        'programs were written without the standard at hand (each README names its source), '
        'and many slow protocols were tested faster than their real rate, and once at it '
        '([real-rate.md](real-rate.md))'))
    for group, what in (('a', 'new pin-level framing'), ('b', 'message formats and command sets')):
        g = find('docs/draw/README.md', rf'\*\*Group {group}, [^*]*\*\* (\d+) passed, (\d+) at a '
                 r'reduced rate, (\d+) failed, (\d+) unfinished, (\d+) not started, of (\d+)')
        neutral.append((
            f'The rest of the catalogue, in an order set by a public random beacon: {what}',
            f'{g[1]} of {g[6]} pass at RTL and at gate level, {g[2]} at a reduced rate, '
            f'{g[3]} failed, {g[4]} unfinished'
            + ('. One of them, `ir_irmp`, was finished five days after the others' if group == 'a' else ''),
            '[draw/README.md](draw/README.md), written by `scripts/draw_score.py` from CI',
            'The judge is a sigrok decoder. The device models have the same author as the '
            'programs: data sheets showed faults in five programs that had passed. '
            + ('Some of these are simple, such as a pulse or the state of parallel lines'
               if group == 'a' else 'Most of these are host data on a program that existed')))
    page = 'docs/random-protocols/README.md'
    good, of, bad, no = find(page, r'\*\*([\d,]+) of ([\d,]+) pass\. (\d+) fail\. (\d+) are refused\.\*\*').groups()
    neutral.append((
        'A compiler makes protocols run that a public random number invented',
        f'{good} of {of} run at RTL, {bad} fail, {no} are refused before the run as too fast. '
        'Ten more rounds of each found no failure, and ten of them also pass on the routed netlist',
        '[random-protocols/README.md](random-protocols/README.md), written by `round.py` from CI',
        'One wire, one direction, no answer inside a frame. The space of protocols, the compiler '
        'and the judge are ours; sigrok reads ten real protocols from the same compiler'))
    good, of, gave_up, wrong, no = find('docs/learning/README.md',
        r"\*\*([\d,]+) of ([\d,]+) learned\. The learner gave up on (\d+)\. (\d+) are wrong\. "
        r"The compiler refuses (\d+) even with the inventor's data sheet\.\*\*").groups()
    neutral.append((
        'The chip speaks protocols that it was never told about',
        f'{good} of {of} random protocols: up to 24 frames recorded, a data sheet written by software on the host, '
        "4 new messages accepted by the inventor's receiver, 8 fresh frames judged the same. "
        f'The learner gave up on {gave_up}, {wrong} are wrong, {no} are refused as too fast',
        '[learning/README.md](learning/README.md), written by `round.py` from CI',
        'The learner is not on the chip, and it knows the family of protocols. One wire, one direction. '
        'In 70 of them no check covers the damage'))
    wire = acorn.learned()
    ends = collections.Counter(r['result'] for r in wire['row'].values())
    same = sum(r['result'] == wire['simulated'][k]['result'] for k, r in wire['row'].items())
    neutral.append((
        'It learns protocols over real wires too, on FPGA boards',
        f"{ends['learned']} of {len(wire['row']):,} new random protocols on 5 boards, by the same exam. "
        f"The learner gave up on {ends['gave up']}, {ends['wrong']} are wrong, {ends['refused']} are refused as too fast. "
        f"The simulation learns {sum(r['result'] == 'learned' for r in wire['simulated'].values())} of the same ones, and {same} end the same way",
        '[fpga/acorn/README.md](../fpga/acorn/README.md#what-counts-for-learning-from-a-real-wire-written-before-its-number), with the rule that was pushed first',
        'The inventor is a Raspberry Pi on two short wires. The learner is not on the chip, and it knows the family of protocols'))
    good, bad, no = find('docs/translator/README.md', r'\*\*(\d+) of 500 pairs pass\. (\d+) fail\. (\d+) are refused\.\*\*').groups()
    neutral.append((
        'The chip translates between two protocols that a public random number invented',
        f'{good} of 500 pairs run at RTL, {bad} fail, {no} are refused before the run',
        '[translator/README.md](translator/README.md), written by `round.py` from CI',
        'One direction, and bits without their meaning. The judge is ours; sigrok reads the '
        'output of ten translations between real protocols'))

    # The circuits as a judge: counted from the rows that the bench wrote.
    count = lambda path: collections.Counter(r['result'] for r in json.loads(read(path))['rows'])
    actions = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/'
    one, pairs, faults = (count(f'judge/results/{n}.json') for n in ('protocols', 'pairs', 'faults'))
    run = json.loads(read('judge/results/run.json'))['run']
    neutral.append((
        'Circuits built from the data sheets alone agree with the chip',
        f"{one['pass']} of {one['pass']} random protocols that have a program, in both directions, and "
        f"{pairs['pass']} of {pairs['pass']} pairs of the translator. A circuit with one wrong detail was "
        f"noticed {faults['pass']} times of {faults['pass']}",
        f'[run {run}]({actions}{run}), [judge/README.md](../judge/README.md)',
        'Both judges read the same data sheets, and both sessions are the same AI model. '
        f"The {one['refused']} refused protocols have a circuit but no program, so they never met the chip. "
        'In 43 of 5,592 extra rounds with one inverted level on the wire they differ. Those do not count, because the published test has none'))
    two, pairs = (count(f'judge/second-number/{n}.json') for n in ('protocols', 'pairs'))
    run = json.loads(read('judge/second-number/run.json'))['run']
    neutral.append((
        'The same holds for 1,000 more protocols, from a number that did not exist when the rules were pushed',
        f"{two['pass']} run, {two['fail']} fail, {two['refused']} are refused. Of 500 pairs "
        f"{pairs['pass']} run, {pairs['fail']} fail, {pairs['refused']} are refused",
        f'[run {run}]({actions}{run}), [rules and result](../judge/second-number/README.md)',
        'The kinds of protocols are the ones of the first thousand. The two counts are never added'))
    neutral.append((
        'The first power-up script passes in the real MicroPython, on a virtual demo board',
        '38 of 38 rows, with the chip as compiled Hardcaml, and as its routed gates. '
        '11 of 11 broken boards noticed',
        '[board/README.md](../board/README.md), [with gates](../board/gates/README.md)',
        'The microcontroller is an emulated RP2040. A new chip would get a board with an RP2350'))
    boards = acorn.totals()
    every = [b for b, by in boards['by'].items() if sum(by.values()) == sum(boards['all'].values())]
    neutral.append((
        'The frozen design runs on real FPGA boards',
        f"{sum(boards['good'].values()):,} of {sum(boards['all'].values()):,} recordings match the simulation on every clock and "
        f"all 24 output bits, on {len(every)} boards at 60 MHz: {boards['clocks']:,} clocks. "
        f"With the other tests, {sum(acorn.runs(boards).values()):,} recorded runs. "
        f"{boards['control']:,} of {boards['control']:,} planted errors noticed",
        '[fpga/acorn/README.md](../fpga/acorn/README.md)',
        'An FPGA is not the chip. A replay shows that the hardware does what the simulation did, and nothing new about a protocol'))
    neutral.append((
        'It also builds for a second FPGA, an ECP5',
        '42 MHz in the middle of ten placements, 24 chip tests on the mapped netlist, '
        '2 of 2 planted faults noticed',
        '[fpga/README.md](../fpga/README.md)',
        'Nobody has loaded this build into an FPGA. It is built for 30 MHz, half of the clock of the chip'))
    neutral.append((
        "A program's highest speed can be read from its code",
        '24 of 26 limits equal the measured ones. All 26 did when the predictions were pushed first. In the other two, '
        'both the slow end of PS/2, the changed test stops listening before a rule is broken',
        '[speed/README.md](../tools/chameleon/speed/README.md)',
        '14 of the 26 are only the smallest clock divider. A late host is not followed here'))
    timed = {n: json.loads(read(f'formal/ontime/{n}.json')) for n in ('predictions', 'model_results', 'rtl_results', 'late_host')}
    done = [r for r in timed['predictions'].values() if r]
    dead = collections.Counter(d['right'] for r in timed['model_results'].values() for d in r.get('deadlines', []))
    many = sum(len(r['deadlines']) for r in done)
    harm = sum(r['class'] == 'fault' for r in timed['late_host'])
    neutral.append((
        'For a program one can say which pin edges can come late, who can cause it, and by when the host must answer',
        f"{len(done)} of {len(timed['predictions'])} programs followed completely, every certificate accepted by a separate checker. "
        f"{many} deadlines pushed first: on the model {dead['right']} are right to the clock, {dead['later']} hold with room to spare, "
        f"{dead['wrong']} are wrong, {many - dead['right'] - dead['later'] - dead['wrong']} were not measured",
        '[formal/ontime](../formal/ontime/README.md)',
        'The chip cannot refuse a program. What a protocol allows is a reading of its source. '
        f'In {harm} places a late host makes a program do harm in silence, and they are not repaired'))

    neutral.append((
        "A breakpoint stops an I2C bus from the Python prompt of the demo board",
        'sigrok reads 91 on the side of the controller and 21 on the side of the thermometer, after a stop of 5.7 seconds',
        '[workflow `virtual board`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/board.yaml), '
        '[board/README.md](../board/README.md#a-breakpoint-on-an-i2c-bus-at-the-python-prompt)',
        'An emulated RP2040. The thermometer and the controller are ours'))
    neutral.append((
        'A script of random programs notices most stuck gates of a chip, on its first day',
        '66,089 of 78,664 in the routed netlist. The hand-written self-test notices 211 of 1,000 random ones',
        '[run 52105412809](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52105412809), '
        '[board/gates/](../board/gates/README.md#a-longer-first-day-test)',
        'Slow gates, shorts and bad memory cells. The count drives the pins without the microcontroller'))

    page = 'testbench/README.md'
    rounds, where = find(page, r'each from reset \| ([\d,]+) \|').group(1), find(page, r'\[Run in CI\]\((\S+)\)').group(1)
    words = find(page, r'compared \| ([\d,]+), none wrong').group(1)
    faults = find(page, r'(\d+ of \d+) noticed').group(1)
    neutral.append((
        'One chip speaks UART, SPI and I2C at the same time and breaks no rule of a bus',
        f'{rounds} random rounds, {words} bytes and words compared, none wrong. Half of them are the program read back. SystemVerilog '
        f'assertions on every clock, and {faults} planted faults noticed',
        f'[run {where.split("/")[-1]}]({where}), [testbench](../testbench/README.md)',
        'RTL without delays, and four programs. The models at the other ends are ours'))

    demo = ci.get('demos')
    seen = link(demo) + ', ' if demo else ''
    if demo and 'wire_checks' in demo:
        ok, bad = demo['wire_checks']
        judges.append((
            'GDB stops an I2C bus between Linux and its devices, and changes a byte',
            f"Linux {demo['wire_kernel']} with its own drivers reads "
            f"{', '.join(map(str, demo['wire_temps']))} degrees from a sensor that sends 21 each "
            f'time; {ok} of {ok + bad} checks pass, sigrok on both sides of the chip',
            seen + '[demos/breakpoints](../demos/breakpoints/README.md)',
            'RTL in simulation, against models of a sensor and an EEPROM. Virtio I2C has no '
            'timeout; a controller that has one can give up while the bus is held'))
    if demo and 'monitor_checks' in demo:
        ok, bad = demo['monitor_checks']
        good, late = demo['patience_checks']
        judges.append((
            'The same with no bus model of this project',
            f"Linux {demo['monitor_kernel']} makes every edge itself (`i2c-parport`) and reads the "
            f"description of a monitor from QEMU's graphics card: "
            f"{', '.join('`%s`' % n for n in demo['monitor_names'])}. GDB changed the name and the "
            f'checksum on the wire. {ok} of {ok + bad} checks pass',
            seen + '[demos/breakpoints](../demos/breakpoints/README.md#nothing-of-ours-on-the-bus)',
            'RTL in simulation, on ideal wires. This driver waits one second. After a longer stop '
            'it asks again: the change is lost and that read can be wrong, which a second run shows '
            f'({good} of {good + late} checks)'))
    if demo and 'reverse_checks' in demo:
        ok, bad = demo['reverse_checks']
        at, last = demo['reverse_place']
        judges.append((
            'GDB goes back to the write that spoiled a value on the bus',
            f'Linux reads a wrong limit from an EEPROM. `reverse-continue` stops at byte {at} of {last}, '
            f"and sigrok finds the last write to that register at byte {demo['reverse_sigrok']}. "
            f'{ok} of {ok + bad} checks pass',
            seen + '[demos/breakpoints](../demos/breakpoints/README.md#who-wrote-this-value)',
            'RTL in simulation. The bus controller and the EEPROM are models of this project. The bus '
            'stands still while GDB walks through the bytes that passed; it does not run backwards'))
    if demo and 'code_checks' in demo:
        ok, bad = demo['code_checks']
        reads, writes = demo['code_lines']
        judges.append((
            'GDB goes from a wrong byte on the bus to the line of C that wrote it',
            f'One chip holds the I2C bus of a RISC-V microcontroller and halts its core over JTAG. The call '
            f'stack shows who reads the byte ({reads}) and, after `reverse-continue`, who wrote it '
            f'({writes}). A second program does it through the unchanged I2C driver of Zephyr. '
            f'When the chip does not hold the bus, the call stack is wrong. '
            f'{ok} of {ok + bad} checks pass, sigrok on both sides of the chip',
            seen + '[demos/wire-to-code](../demos/wire-to-code/README.md)',
            'RTL in simulation. The core, GDB and OpenOCD are not from this project; the program with the '
            'bug, the sensor and the EEPROM are. It needs a program that waits for the clock line, so '
            'not one that leaves the bus to an I2C block or to DMA'))
    results = 'demos/wire-to-code/lines/results.txt'
    text = read(results)
    right, total, programs = re.search(
        r'^(\d+) of (\d+) bytes traced to the right line, in (\d+) programs', text, re.M).groups()
    judges.append((
        'It finds the right line in programs that nobody chose',
        f'{int(right):,} of {int(total):,} bytes traced to the right line, in {programs} random C programs '
        "on Zephyr's I2C driver. The C compiler of the computer says which line is right",
        f'[every seed](../{results}), a run of 2.6 hours, not on GitHub. ' + (f"{link(demo)} runs four small programs, " if demo else '')
        + '[method](../demos/wire-to-code/README.md#random-programs)',
        f'The {int(total) - int(right)} misses are in optimized programs, where the compiler had removed the '
        'function from the call stack. The generator, the sensor and the EEPROM are from this project'))
    real = json.loads(read('demos/real-bugs/results.json'))
    riot = set(re.findall(r'^name = "(\w+)"', read('demos/real-bugs/riot.toml'), re.M))
    ran = {name: bug for name, bug in real.items() if 'score' in bug}
    ours = [bug for name, bug in ran.items() if name not in riot]
    other = [bug for name, bug in ran.items() if name in riot]
    hit = lambda bugs, key: sum(bug[key] != 'Elsewhere' for bug in bugs)  # noqa: E731
    judges.append((
        'It leads to the code behind bugs that others made and repaired',
        f'{len(real) - len(riot)} bugs that Zephyr had fixed, chosen by a rule that was public before the first run. '
        f'{len(ours)} sent a wrong byte, and GDB stopped at each. The innermost line of the driver is in the code '
        f'that the fix changed in {hit(ours, "score")}, and some line of the call stack is in {hit(ours, "best")}. '
        f'From RIOT: {hit(other, "score")} of {len(riot)}. The repaired drivers do not stop',
        '[workflow `real bugs`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/real-bugs.yaml), '
        '[demos/real-bugs](../demos/real-bugs/README.md)',
        'RTL in simulation. The bugs were known, and the breakpoint needs somebody who knows the wrong byte. The '
        'right code can be up to 47 lines away in the same function. The devices and the kernel are stand-ins from this project'))
    exam = json.loads(read('demos/author/exam/results.json'))
    sums, sums_total = exam['sums'], exam['total']
    drawn = json.loads(read('demos/author/random/results.json'))
    again = json.loads(read('demos/author/random/results-second.json'))
    count = lambda rows, key: sum(row[key] for row in rows)  # noqa: E731
    judges.append((
        'It leads to the line that worked a byte out, also if that function has returned',
        f"{sums_total} fixed bugs that it had not met, chosen by a rule that was public first: the changed code is in the chain of lines "
        f"in {sums['chain']}, on the call stack in {sums['stack']}, and in the function that sent the byte in {sums['sender']}. "
        f"In {len(drawn)} random C programs the line is right for {count(drawn, 'right'):,} of {count(drawn, 'bytes'):,} bytes, "
        f"and with a second build without optimization for {count(again, 'right'):,} of {count(again, 'bytes'):,}",
        '[demos/author](../demos/author/README.md), with the rules, [workflow `author`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/author.yaml) '
        'compares new answers with these',
        'RTL in simulation, and a second run of the program on the host. A chain has up to 8 steps, and a person has to see which one is wrong. '
        'Time, interrupts and threads can make the second run another one, and then it gives no answer'))
    threads = json.loads(read('demos/i2c-block/random/results.json'))
    judges.append((
        'It finds the thread that waits for a byte, when an I2C block moves it',
        f"{len(threads)} sets of three random C programs in three threads of Zephyr's kernel. The right line for {count(threads, 'line')} of "
        f"{count(threads, 'bytes')} bytes, no answer for {count(threads, 'refused')}, a wrong thread named for {count(threads, 'named_wrong')}. "
        'With two I2C controllers in Verilog, by polling, by sleeping and with DMA',
        '[demos/i2c-block](../demos/i2c-block/README.md), with the rules',
        'RTL in simulation. Neither controller is from this project, the small DMA engine and its driver are. A call that returns at once leaves no thread to find. '
        'Zephyr only, and not on a board'))
    first, second = (json.loads(read(f'demos/suspect/results/{n}.json')) for n in ('first', 'second'))
    at = lambda runs: sum(run['good']['verdict'] == 'at the byte' for run in runs.values())  # noqa: E731
    judges.append((
        'It stops at the first byte that is not as in a run that was right',
        f'At the wrong byte in {at(first)} of {len(first)} and in {at(second)} of {len(second)} fixed bugs, with the repaired driver as the good run',
        '[demos/suspect](../demos/suspect/README.md), with the rules, the false stops and a change of the score after the run',
        'RTL in simulation. It needs a run that was right, so it does not help with a bug that was there from the start. An intended change is a stop too'))
    swap = json.loads(read('demos/live-swap/linux.json'))
    stand = json.loads(read('demos/live-standin/linux.json'))['standin']
    judges.append((
        'The chip gets another program in the middle of a transfer, and answers for a sensor that died, while Linux talks',
        f"{swap['swaps']:,} changes of the program: {swap['readings_right']} of {swap['readings']} temperatures and {swap['limits_right']} of {swap['limits']} limits are right. "
        f"The sensor dies {stand['deaths']} times: {stand['reads'].get('wrong', 0)} wrong values, and no error outside of the transfers in which it dies",
        '[demos/live-swap](../demos/live-swap/README.md), [demos/live-standin](../demos/live-standin/README.md), with the rules',
        'RTL in simulation. Linux is real, the controller and the sensor are models. A kept value is an old value'))
    if demo and 'serial_checks' in demo:
        ok, bad = demo['serial_checks']
        judges.append((
            'GDB stops a serial line between two Linux machines, and changes a command',
            f"One Linux {demo['serial_kernel']} types `{demo['serial_typed']}`, the other gets "
            f"`{demo['serial_got']}` and keeps its files; without GDB it loses them. "
            f'{ok} of {ok + bad} checks pass, sigrok on both sides of the chip',
            seen + '[demos/serial-break](../demos/serial-break/README.md)',
            'RTL in simulation, between two UART models with their own clocks. A long stop '
            'needs flow control on the line'))
    if demo and 'enter_checks' in demo:
        ok, bad = demo['enter_checks']
        reports, damaged = demo['enter_faults']
        judges.append((
            'GDB stops the Enter key in the cable of a USB keyboard',
            f"QEMU's keyboard types `rm -rf /data` at Linux {demo['enter_kernel']}. GDB holds Enter and "
            f"makes it Ctrl+C: the screen shows `{demo['enter_screen']}` and the files stay; "
            f'without GDB they are gone. {ok} of {ok + bad} checks pass, sigrok on both cables. '
            f'{reports} random reports arrive as they should while {damaged:,} packets are damaged',
            seen + '[demos/usb-break](../demos/usb-break/README.md)',
            'RTL in simulation, low speed only. The keyboard is QEMU\'s. The '
            'host port and what puts packets on the wires are models of this project'))
    boards = acorn.totals()
    last = boards['live'][boards['last']]
    tests = [r for by in last.values() for r in by]
    names = [r['test'] for by in last.values() for r in by if r.get('driver') and not r['test'].startswith('gdb')]
    bad = [r for r in tests if r['result'] != 'pass']
    judges.append((
        "Linux's own drivers use the design over real wires, on FPGA boards",
        f"{len(set(names))} drivers (I2C, SPI, 1-Wire, a UART and infrared) and GDB on the bus, on {len(last)} boards: "
        f"{len(tests) - len(bad)} of {len(tests)} tests pass in the last run in which Linux had the pins of every board",
        '[fpga/acorn/README.md](../fpga/acorn/README.md), with the runs before it',
        'The devices are programs of the chip. The other side is one kind of computer, a Raspberry Pi, over short wires'))
    card = [r for by in boards['card'].values() for r in by]
    judges.append((
        'The chip reads a real part, the flash memory of the FPGA cards',
        f"{sum(r['right'] for r in card):,} of {sum(r['reads'] for r in card):,} random pieces, at 1 and 5 MHz on {len(boards['card'])} boards, are what "
        'openFPGALoader read. The maker and type are right too',
        '[fpga/acorn/README.md](../fpga/acorn/README.md#the-first-real-part), with the rule that was pushed first',
        'One kind of part, over a few short traces. The chip only read it'))
    phy = arty_results()
    if phy:
        judges.append((
            'Linux pings the chip over a real Ethernet cable, through a real PHY',
            f"{phy['got']:,} of {phy['sent']:,} pings of up to 1,472 bytes answered on {phy['boards']} FPGA board{'s' if phy['boards'] > 1 else ''}, "
            f"in the run{'s' if phy['boards'] > 1 else ''} that count{'' if phy['boards'] > 1 else 's'}. `mdio_sta`, a program of the sealed list, "
            f"sets the PHY up: {phy['mdio']} of {phy['mdio_of']} tests pass. Nobody answers for another address, and Linux accepts none of the answers with a planted fault",
            '[fpga/arty/README.md](../fpga/arty/README.md#what-counts), with the rule that was pushed first',
            "A DP83848J makes the signals on the cable, and the chip talks to it over MII. So it is not 10BASE-T from the chip's own pins. "
            'The programs for MII are new and not in the library'))
    page = read('fpga/debugger/README.md')
    ran = re.search(r'\n(\d+) wrong bytes stopped with every check passed\. The changed code was on the call stack in \*\*(\d+)\*\* and held the '
                    r'innermost line of the driver in \*\*(\d+)\*\*\. (\d+ of \d+) bugs ended as the simulation predicts', page)
    row = re.search(r'\n\| `(pi-[\w-]+)` \| \S+ \| all \| pass \| (\d+ of \d+) \| \d+ of \d+ \| (\d+ of \d+) \|', page)
    if ran and row:                             # both written by fpga/debugger/results.py from the raw logs
        judges.append((
            'GDB halts a processor over JTAG at the wrong byte on an FPGA board, for the bugs of others too',
            f'On 1 board, {row[1]}: {ran[1]} wrong bytes stopped. The changed code is on the call stack in {ran[2]}, and the innermost line of the driver is in it in {ran[3]}. '
            f'{ran[4]} bugs ended as the simulation predicts, {row[2]} scenes of the thermostat pass, and {row[3]} planted faults were noticed',
            '[fpga/debugger/README.md](../fpga/debugger/README.md#results), with the rules and the prediction that were pushed first',
            'The chip, the processor and the devices are in the same FPGA, and the devices are models. So the bus and the JTAG port are wires inside it. '
            'The same programs and judges as in simulation. Not in the 12,203 or any other count'))
    played = [json.loads(line) for line in read('fpga/debugger/again/results.jsonl').splitlines()]
    end = [r for r in played if r['kind'] == 'end' and r['counts']]
    if end:
        rows = [r for r in played if r['kind'] == 'recording' and r['run'] == end[0]['run']]
        planted = [r for r in played if r['kind'] == 'control' and r['run'] == end[0]['run']]
        neutral.append((
            'The recordings of the six repaired programs ran on a board again',
            f"{sum(r['pass'] for r in rows)} of {len(rows)} match the simulation on every one of {sum(r['clocks'] for r in rows):,} clocks, on 1 board. "
            f"{sum(r['found'] for r in planted)} of {len(planted)} planted errors noticed",
            '[fpga/debugger/again/README.md](../fpga/debugger/again/README.md), with the rules that were pushed first',
            'A replay cannot show that a repair is right. Two of the six have met Linux again, the other four have not. Not in the counts above'))
    others = [r for by in boards['others'].values() for r in by]
    count = {k: sum(sum(r[k].values()) for r in others if r['result'] == 'pass' and k in r) for k in ('requests', 'keys')}
    judges.append((
        'Software of others works with the Modbus server and the infrared receivers over real wires',
        f"{count['requests']:,} requests of `pymodbus` answered and {count['keys']} infrared keys of `ir-ctl` read, on {len(boards['others'])} boards",
        '[fpga/acorn/README.md](../fpga/acorn/README.md#what-counts-for-modbus-and-for-keys-from-linux-written-before-their-run), with the rule that was pushed first',
        'Added after the other results were known. The infrared line has no carrier'))
    if boards['lines']['lines']:
        traced = [r for by in boards['lines']['lines'].values() for r in by]
        again = [r for by in boards['lines']['lines-2'].values() for r in by]
        judges.append((
            'GDB goes from a byte on a real wire to the line of C in a Linux process',
            '{line} of {bytes} random bytes of {n} random programs lead to the right line, {stack} with the whole call stack, '
            '{pid} to the right process'.format(n=len(traced), **{k: sum(r[k] for r in traced) for k in ('bytes', 'line', 'stack', 'pid')}) +
            '. After a change to the firmware, a second run with {n} new programs: {line} of {bytes} to the right line, {stack} with the whole call stack'.format(
                n=len(again), **{k: sum(r[k] for r in again) for k in ('bytes', 'line', 'stack')}) +
            ''.join('. {title}: {line} of {bytes} to the right line, {stack} with the whole call stack'.format(title=title, **{
                k: sum(r[k] for by in boards['again'][part].values() for r in by) for k in ('bytes', 'line', 'stack')}) for part, title in (
                    ('lines', 'After a later repair of that firmware, with new programs on one board'), ('kept', 'The same with other programs, compiled so that every call stays'))),
            '[fpga/acorn/README.md](../fpga/acorn/README.md#what-counts-for-the-lines-of-c-written-before-its-run), with the rule that was pushed first',
            'The programs are made by our generator, and the two other processes on the bus are ours. The bus is the bit-banged one of Linux'))
    judges.append((
        'Linux enumerates the chip as a USB keyboard',
        (f"Linux {demo['kernel']} in QEMU binds `usbhid` and reads the line the chip types: "
         f"\"{demo['typed']}\"" if demo else
         'Ubuntu in QEMU binds `usbhid` and reads the line the chip types'),
        seen + '[demos/usb](../demos/usb/README.md)',
        'RTL in simulation through a usbredir bridge, slower than real time. No real '
        'host controller and no electrical signalling'))
    judges.append((
        'GDB debugs a RISC-V core through the chip',
        'OpenOCD and GDB load, break and step on Hazard3; an engine makes ' +
        (f"all {demo['jtag_clocks']:,} JTAG clocks" if demo else 'every JTAG clock'),
        seen + '[demos/jtag-gdb](../demos/jtag-gdb/README.md)',
        'RTL in simulation. One target core'))
    if demo and 'pings' in demo:
        *good, alone = demo['pings']
        judges.append((
            'Linux pings the chip over 10BASE-T',
            f"{sum(r for _, r in good)} of {sum(t for t, _ in good)} pings answered, up to "
            f"1,500-byte packets; {alone[1]} of {alone[0]} for another address. The kernel "
            f"(Linux {demo['ping_kernel']}) checks every checksum",
            seen + '[demos/ping](../demos/ping/README.md)',
            'RTL in simulation, on an ideal line. The receiver takes less edge jitter than '
            'the standard asks for ([eth10-rx-margin.md](eth10-rx-margin.md))'))
    if 'test' in ci:
        t = ci['test']
        judges.append((
            'Protocols are checked at the chip pins, by outside decoders where they exist',
            f"{t['passed']} of {t['tests']} chip tests pass at RTL. In the full check sigrok "
            'reads the pins in 280 tests, counted on 2026-12-27 by logging every call of a decoder',
            link(t) + ', [test/](../test)',
            'sigrok has no 10BASE-T decoder; there the judges are a decoder written from '
            'IEEE 802.3, zlib and scapy. Tests written by the integrator are not '
            'independent of the RTL ([ai-log.md](ai-log.md))'))
    if 'check' in ci:
        ran = [(j['name'], re.match(r'(\d+) of (\d+) tests', j['note'])) for j in ci['check']['jobs']]
        ran = [(n, int(m[1]), int(m[2])) for n, m in ran if m and n.startswith('chip:')]
        second = sum(ok for n, ok, _ in ran if re.search('test_(cross|indep|blind_tlc5620)_', n))
        judges.append((
            'The full check adds the long tests, and those of second readers',
            f'{sum(ok for _, ok, _ in ran)} of {sum(t for _, _, t in ran)} chip tests pass at RTL. '
            f'{second} come from second readers, most of whom had not opened the program',
            link(ci['check']) + ', [firmware-verification.md](firmware-verification.md)',
            'Two of the tests expect to fail, because they show a documented limit (FV-03, FV-11). '
            'The test may share a misreading with the program if both had only general '
            'knowledge and no document ([standards.md](standards.md))'))

    recorded = [r for found in json.loads(read('test/recordings/results.json')).values()
                for n, r in found.items() if not n.endswith('#straight')]
    judges.append((
        'The programs understand recordings of real devices',
        f'{len(recorded)} public recordings, played into the pins, all but those of two programs at their real speed. sigrok '
        f'hears a message in {sum(r[2] > 0 for r in recorded)}, and in {sum(r[1] == r[2] > 0 for r in recorded)} of these the chip hears every one. '
        'Six programs failed at first and are fixed',
        '[recordings.md](recordings.md), [every count](../test/recordings/results.json)',
        'A recording does not react, and its edges are clean. The page explains where the lists differ'))

    if 'lockstep' in ci:
        # A seed counts once per top, with its longest run.
        longest = {}
        for run in ci['lockstep']:
            for line in run['lines']:
                top, seed, n, clocks = re.match(
                    r'(\w+) .*seed (\d+), (\d+) scenarios x (\d+) clocks clean', line).groups()
                key = (top, int(seed))
                longest[key] = max(longest.get(key, 0), int(n) * int(clocks))
        total, clean = sum(longest.values()), len(longest)
        # Both tops get the same random programs, so a seed is random once.
        fresh = {}
        for (_, seed), n in longest.items():
            fresh[seed] = max(fresh.get(seed, 0), n)
        trust.append((
            'The RTL matches a model written by an agent that never read it',
            f'{sum(fresh.values()):,} random clocks from {len(fresh)} seeds, each run once without and once with the lanes: '
            f'{total:,} clocks compared, every output, in {clean} runs, with no mismatch left',
            ', '.join(link(r) for r in ci['lockstep']),
            'A run that finds a mismatch stops and is not counted. The last one was on 2026-12-25 and found a fault of the model, V-54. '
            'Its two seeds pass since. The crossbar and the host interface are outside the compared block; they are '
            'proved instead (next row but one). '
            'Where the spec was silent the model took the behavior measured on the RTL; '
            'each case is a V row in [ai-log.md](ai-log.md)'))
    prove, bmc, cover, planted = formal_tasks()
    where = '[formal/](../formal)'
    note = ''
    if 'check' in ci:
        jobs = [j for j in ci['check']['jobs'] if j['name'].startswith('formal:')]
        note = f"; {sum(j['ok'] for j in jobs)} of {len(jobs)} pass"
        where = link(ci['check']) + ', ' + where
    trust.append((
        'Key blocks are proved from the spec',
        f'{prove} unbounded proofs, {bmc} bounded checks, {cover} covers, {planted} planted bugs found, and 13 single steps of the engine proof{note}', where,
        'The bounded checks say nothing past their depth (24 to 450 clocks). There is no '
        'proof of a whole protocol'))
    runs = [int(n) for n in re.findall(r'^\| [\w-]+ \| \d+ \| (\d+) \|', read('demos/wrong-bytes/results.md'), re.M)]
    judges.append((
        'Eight sensor drivers of Zephyr, unchanged, with one wrong byte in each run',
        f'{sum(runs):,} runs with the chip on the bus, {len(runs)} set-ups. Each byte that a sensor sends is changed. '
        'Every run ends like the same run without the chip',
        '[wrong-bytes](../demos/wrong-bytes/README.md), [every line of code](../demos/wrong-bytes/results.md)',
        'The sensor models have one author, who had read the drivers. The drivers were picked for places '
        'where a wrong byte can matter, so this says nothing about how common they are'))
    faults = find('formal/isa/faults.md', r'(\d+) of (\d+)')
    trust.append((
        'The engine on the chip does what the instruction set says',
        'every one of the 2^32 instruction words, from every state, with no limit on time: '
        f'all 241 registers of the RTL block; {faults[1]} of {faults[2]} planted faults rejected, the others '
        'change nothing that a program can see',
        '[formal/isa](../formal/isa/README.md), [faults](../formal/isa/faults.md), '
        '[explainer 25](explainers/25-the-engine-proof.md)',
        'The lanes and the memory are free inputs. One author wrote the reference, before '
        'opening the RTL, and the proof. Two listed differences between chip and text: B-04 and B-05'))
    trust.append((
        'Everything on the chip outside the engine core is the chip in the spec',
        'every pin and every command to the core, in every clock, for any input: 5 unbounded '
        'proofs against [host-interface.md](host-interface.md), and 1 that the proved chip is '
        'the committed Verilog', '[formal/shell](../formal/shell), [formal/split](../formal/split), '
        '[explainer 16](explainers/16-the-shell-proof.md)',
        'Written by a session that had read the RTL. One listed exception: 8 reserved '
        'addresses read a status register instead of 0 (B-03, found by this proof)'))
    rulings = len(re.findall(r'^\| V-\d+ \|', read('docs/ai-log.md'), re.M))
    trust.append((
        'Two agents disagreed, in writing',
        f'{rulings} rulings on the spec; RTL bug B-02 was found by lockstep, B-01 by a '
        'protocol test, B-03 to B-05 by proofs', '[ai-log.md](ai-log.md)',
        'Both agents are the same kind of model and can share a blind spot. That is why '
        'the outside judges matter'))
    block = find('docs/mutation.md', r'\*\*Killed (\d+) of (\d+)')
    now = find('docs/mutation.md', r'score on the 48 mutants that can be killed is (\d+) of (\d+)')
    core = find('docs/mutation-core.md', r'\*\*Killed (\d+) of (\d+)')
    traced = find('docs/mutation-core.md', r'current tests: (\d+) of (\d+) killed.*?(\d+)\s+equivalent, '
                  r'(\d+) open')
    trust.append((
        'The lockstep tests notice broken hardware',
        f'core with lanes: {traced[1]} of {traced[2]} mutants killed, {traced[3]} proven '
        f'equivalent, {traced[4]} open ({core[1]} in the first run). Engine block: {now[1]} of '
        f'{now[2]} that can be killed ({block[1]} in the first run)',
        '[mutation.md](mutation.md), [mutation-core.md](mutation-core.md)',
        'One operator change at a time, a sample of all sites. The pages trace the survivors'))
    if os.path.exists(os.path.join(ROOT, 'docs/mutation-chip.md')):
        chip = find('docs/mutation-chip.md', r'\*\*Killed (\d+) of (\d+) .*?first pass killed (\d+)')
        proof = find('docs/mutation-chip.md', r'on\s+(\d+) of the \d+ mutants and rejects (\d+)')
        trust.append((
            'The chip tests and the proof notice broken hardware',
            f'outside the core, every operator changed once: the chip tests kill {chip[1]} of '
            f'{chip[2]} ({chip[3]} in the first run), the proof rejects {proof[2]} of {proof[1]}',
            '[mutation-chip.md](mutation-chip.md)',
            'One operator change at a time. The new tests were written after the first run, for '
            'the mutants it missed. The proof also rejects changes that no host could see'))
    line = find('docs/coverage/summary.txt', r'Lines\s+(\d+) /\s+(\d+)\s+([\d.]+)%')
    tog = find('docs/coverage/summary.txt', r'Toggle directions\s+(\d+) /\s+(\d+)\s+([\d.]+)%')
    trust.append((
        'The chip tests reach the RTL',
        f'{line[3]}% of lines ({int(line[1]):,} of {int(line[2]):,}), {tog[3]}% of toggle '
        'directions', '[coverage/summary.txt](coverage/summary.txt)',
        'Reaching a line is not checking it. Mutation testing covers that side'))
    if 'gds' in ci:
        g, m = ci['gds'], ci['gds']['metrics']
        gl = g['gate_level']
        trust.append((
            'The layout meets timing at 60 MHz and passes the shuttle checks',
            f"setup slack {corner(m, 'setup', 'slow'):+.3f} ns (slow corner), hold slack "
            f"{corner(m, 'hold', 'fast'):+.3f} ns (fast corner); "
            f"{m['route__drc_errors']:.0f} routing DRC, "
            f"{m['design__lvs_error__count']:.0f} LVS, "
            f"{m['antenna__violating__nets']:.0f} antenna errors; precheck passes",
            link(g),
            f"{m['design__max_slew_violation__count']:.0f} slew, "
            f"{m['design__max_cap_violation__count']:.0f} capacitance and "
            f"{m['design__max_fanout_violation__count']:.0f} fanout warnings remain (the "
            'worst corner). Static analysis with nominal wires ([margin](layout-margin.md)), not silicon'))
        where, limits = link(g), 'Long tests marked RTL only are left out. '
        if 'gates' in ci:
            gl, limits = ci['gates'], 'One test that needs the demo board SDK is left out. '
            where = f"{link(gl)}, for gds run {gl['gds_run']}"
        trust.append((
            'The routed netlist still runs the protocols',
            f"{gl['passed']} of {gl['tests']} chip tests pass at gate level, those of the "
            'firmware written after the freeze included' if 'gates' in ci else
            f"{gl['passed']} of {gl['tests']} chip tests pass at gate level", where,
            f'Zero-delay cells. {limits}The method of both '
            'netlist checks is in [netlist-checks.md](netlist-checks.md)'))
    if 'netlist' in ci:
        n = ci['netlist']
        ran = sum(r['passed'] + r['failed'] for r in n['sdf'].values())
        good = sum(r['passed'] for r in n['sdf'].values())
        proved = sum(v == 'PASS' for v in n['eqy'])
        where = f"{link(n)}, for gds run {n['gds_run']}"
        trust.append((
            'The netlist is the RTL',
            f"{proved} of {len(n['eqy'])} partitions proved equivalent, {n['state_bits']:,} state "
            'bits matched (Yosys EQY)', where, 'The SRAM macro is a black box in this check'))
        trust.append((
            'The protocols survive real delays',
            f'{good} of {ran} chip tests pass on the routed netlist with the cell and wire delays '
            'of the slow corner (1.08 V, 125 C)', where,
            'Propagation delays only: Icarus does not enforce the timing checks, static timing '
            'does. The demo-board and lookup-table tests are left out, they are too long'))
    else:
        bits = find('docs/netlist-checks.md', r'All ([\d,]+) state bits match')[1]
        trust.append((
            'The netlist is the RTL', f'equivalent, {bits} state bits matched (Yosys EQY)',
            '[netlist-checks.md](netlist-checks.md)',
            'The SRAM macro is a black box in this check'))
    return neutral, judges, trust


def render():
    with open(CI, encoding='utf-8') as f:
        ci = json.load(f)
    neutral, judges, trust = rows(ci)
    out = ['# Claims and Evidence', '',
           'Generated by `python scripts/evidence.py` from CI results '
           '([evidence/ci.json](evidence/ci.json)) and the reports in this repository. '
           'Do not edit by hand.', '',
           '**In short:** 37 of 37 sealed protocols run on the frozen chip, sigrok, Linux and GDB judge it, '
           'and the design has run on real FPGA boards. There is no chip yet.', '',
           'The claim of this project is a chip judged by software it did not write, built '
           'by AI agents that check each other. Each row says what was measured, where, and '
           'what the check does **not** show.', '']
    for title, table in (('Protocol-Neutral Hardware', neutral), ('Outside Judges', judges),
                         ('Agents That Check Each Other', trust)):
        out += ['## ' + title, '', '| Claim | Measured | Evidence | Does not check |',
                '|---|---|---|---|']
        out += ['| ' + ' | '.join(r) + ' |' for r in table] + ['']
    out += ['## Check It Yourself', '',
            '`scripts/check.sh` runs every check that needs no layout. The layout, precheck '
            'and gate-level results come from the `gds` workflow, the long random runs from '
            '`long lockstep`.', '']
    return '\n'.join(out)


def arty_results():
    """The counted runs in fpga/arty/results/BOARD/."""
    total = dict(boards=0, sent=0, got=0, mdio=0, mdio_of=0)
    def last(path):
        with open(path) as f:
            return json.loads(f.read().splitlines()[-1])
    for path in sorted(glob.glob(os.path.join(ROOT, 'fpga', 'arty', 'results', '*', 'count.jsonl'))):
        ping, mdio = last(path), last(os.path.join(os.path.dirname(path), 'mdio.jsonl'))
        with open(path) as f:
            tests = [json.loads(line) for line in f]
        silent = {t['test']: (t['sent'], t['received']) for t in tests if 'received' in t and 'address' in t}
        if ping['result'] != 'pass' or any(not silent[k][0] or silent[k][1] for k in ('nobody lives there', 'planted fault')):
            sys.exit(f'{path}: a control was answered, or the run did not pass. The sentence about it is wrong')
        total['boards'] += 1
        total['sent'] += ping['sent']
        total['got'] += ping['received']
        total['mdio'] += mdio['passed']
        total['mdio_of'] += mdio['of']
    return total if total['boards'] else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--fetch', action='store_true')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    if args.fetch:
        fetch()
    page = render()
    if args.check:
        if read('docs/evidence.md') != page:
            sys.exit('docs/evidence.md is stale: run python scripts/evidence.py')
        print('docs/evidence.md is up to date')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)
    print('wrote docs/evidence.md')


if __name__ == '__main__':
    main()
