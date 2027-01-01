"""What a certificate means for a user: who can make which edge late, and by when the host must answer.

All of it is read from the certificate, the crossbar settings and the lines of the source.
The words are defined in rules.md.
"""

from explorer import (CELLS, ON, PC, PV, PK, EV, EK, isa)

WHO = {'pin': 'device', 'edge': 'device', 'pattern': 'device', 'flag': 'engine', 'lane': 'lane', 'ticks': 'data'}
POLL = {'pin': 'device', 'flag': 'engine', 'lane': 'lane', 'txe': 'host', 'rxf': 'host', 'memory': 'memory', 'data': 'data'}
OUT_PAD, IN_PAD = 2, 3              # clocks from an engine to the pad, and from a pad to an engine


def level(p, s):
    """Level of a pad in a state: 0, 1, 'z', 'v' (fixed), or None for unknown."""
    k, m = p['src'], p['oe']
    on = 1 if m is None else (s[EV] >> m & 1 if s[EK] >> m & 1 else None)
    val = 'v' if k is None else (s[PV] >> k & 1 if s[PK] >> k & 1 else None)
    if p['od']:
        if on == 0 or val == 1:
            return 'z'
        return 0 if on == 1 and val == 0 else None
    if on == 0:
        return 'z'
    return val if on == 1 else None


class Timing:
    def __init__(self, cert, lines=None, input_from=None):
        self.cert, self.cfg = cert, cert['config']
        self.div = max(self.cfg['div'], 256)
        self.ins = {cert['base'] + i: isa.decode(w) for i, w in enumerate(cert['words'])}
        self.lines = lines or {a: a for a in self.ins}
        self.input_from = input_from or ['device'] * 8
        self.at = {}
        for s in cert['states']:
            self.at.setdefault(s[PC], []).append(s)
        self.t = cert['times']
        self.waits = self._waits()
        self.rest = self._rest()

    # clocks

    def least(self, ticks):
        return 4 * (ticks * self.div // 256)

    def most(self, ticks):
        return 4 * -(-ticks * self.div // 256)

    def text(self, a):
        return isa.disasm(self.cert['words'][a - self.cert['base']], self.cfg['side_count'])

    # who is waited for

    def who_pins(self, pins):
        who = set()
        for k in pins:
            f = self.input_from[k]
            for w in (f if isinstance(f, list) else [f]):
                if w is not None:
                    who.add('engine' if w.startswith('engine') else 'itself' if w == 'self' else 'device')
        if 'itself' in who and len(who) > 1:
            who.discard('itself')
        return sorted(who) or ['device']

    def stalls(self, a):
        """[who] of an instruction that can stall, or None."""
        d = self.ins[a]
        n = d['name']
        if d['illegal']:
            return None
        if n in ('pull', 'push'):
            return ['host'] if d['block'] else None
        if n == 'wait':
            src = isa.WAIT_SRCS[d['src']]
            if src in ('pin', 'edge'):
                return self.who_pins([d['arg'] & 7])
            if src == 'pattern':
                masks = {s[1] >> 8 for s in self.at[a] if s[2] >> 8 == 255}
                known = len(masks) and all(s[2] >> 8 == 255 for s in self.at[a])
                return self.who_pins([k for k in range(8) if not known or any(m >> k & 1 for m in masks)])
            if src == 'ticks':
                return ['data'] if any(s[2] != 0xFFFF for s in self.at[a]) else None
            return [WHO[src]]
        who = []
        if n == 'out':
            if self.cfg['autopull'] and any(s[ON] <= 0 for s in self.at[a]):
                who.append('host')
            if isa.OUT_DSTS[d['dst']] == 'lane':
                who.append('lane')
        if n == 'in':
            bits = d['n'] or 32
            if self.cfg['autopush'] and any(s[10] < 0 or min(32, s[10] + bits) >= self.cfg['push_bits'] for s in self.at[a]):
                who.append('host')
            if isa.IN_SRCS[d['src']] == 'lane':
                who.append('lane')
        if n == 'lane' and isa.LANE_SUBS[d['sub']] == 'crc emit':
            who.append('lane')
        return who or None

    def _waits(self):
        """{address: {who, how, place}} of every place where the program can wait or lose a word."""
        res = {}
        for a in sorted(self.at):
            d = self.ins[a]
            if d['illegal']:
                continue
            who = self.stalls(a)
            if who:
                res[a] = {'who': who, 'how': 'stalls', 'limit': self.limit(a)}
            elif str(a) in self.cert['polls']:
                kind, period = self.cert['polls'][str(a)]
                w = self.who_pins([d['idx']]) if kind == 'pin' else [POLL[kind]]
                res[a] = {'who': w, 'how': 'asks again', 'limit': None}
            elif d['name'] == 'pull':
                res[a] = {'who': ['host'], 'how': 'goes on without a word', 'limit': None}
            elif d['name'] == 'push':
                res[a] = {'who': ['host'], 'how': 'drops the word', 'limit': None}
            elif d['name'] in ('jmp', 'call', 'ret') and isa.CONDS[d['cond']] in ('txe', 'rxf'):
                res[a] = {'who': ['host'], 'how': 'takes another way', 'limit': None}
        return res

    def limit(self, a):
        """Ticks after which a wait ends by itself, None without a timeout, -1 if not known."""
        d = self.ins[a]
        if d['name'] != 'wait' or not d['tmo_en']:
            return None
        known = {s[15] for s in self.at[a] if s[16] == 0xFFFF}
        return max(known) if known and all(s[16] == 0xFFFF for s in self.at[a]) else -1

    # frames

    def _rest(self):
        """Levels of the pads at the first wait for the host, or at the first wait of any kind."""
        first = {}
        for who in ('host', None):
            seen, todo = {0}, [0]
            while todo:
                i = todo.pop(0)
                a = self.cert['states'][i][PC]
                w = self.waits.get(a)
                if w and w['how'] in ('stalls', 'asks again') and (who is None or who in w['who']):
                    first = {'address': a, 'levels': {p['pad']: self.common(p, a) for p in self.cert['pads']}}
                    return first
                for j in self.cert['next'][i]:
                    if j not in seen:
                        seen.add(j)
                        todo.append(j)
        return None

    def common(self, p, a):
        """The level of a pad when `a` is issued, side-set included, or None if it differs or is not known."""
        found = {level(p, self.sided(s)) for s in self.at[a]}
        return found.pop() if len(found) == 1 else None

    def sided(self, s):
        d = self.ins[s[PC]]
        if not d['ss_en'] or not self.cfg['side_count']:
            return s
        s = list(s)
        for i in range(self.cfg['side_count']):
            b = 1 << (self.cfg['side_base'] + i & 7)
            s[PV] = s[PV] | b if d['ss'] >> i & 1 else s[PV] & ~b
            s[PK] |= b
        return s

    def written(self):
        """Pads that the program can move."""
        outs = oes = 0
        for a in self.at:
            d = self.ins[a]
            n = d['name']
            if d['illegal']:
                continue
            if d['ss_en']:
                for i in range(self.cfg['side_count']):
                    outs |= 1 << (self.cfg['side_base'] + i & 7)
            if n == 'set' and d['dst'] < 2:
                if d['dst']:
                    oes |= d['imm'] >> 8
                else:
                    outs |= d['imm'] >> 8
            if n == 'out' and isa.OUT_DSTS[d['dst']] in ('pins', 'pindirs'):
                m = sum(1 << (self.cfg['out_base'] + i & 7) for i in range(min(d['n'] or 32, 8)))
                if d['dst']:
                    oes |= m
                else:
                    outs |= m
            if n == 'mov' and isa.MOV_DSTS[d['dst']] in ('pins', 'pindirs'):
                if d['dst']:
                    oes |= 255
                else:
                    outs |= 255
        return [p for p in self.cert['pads'] if (p['src'] is not None and outs >> p['src'] & 1)
                or (p['oe'] is not None and oes >> p['oe'] & 1)]

    def place(self, a):
        """'rest' if the pads are as they rest between frames, 'inside', or 'no pin'."""
        moved = self.written()
        if not moved or self.rest is None:
            return 'no pin'
        same = 0
        for p in moved:
            r, now = self.rest['levels'][p['pad']], self.common(p, a)
            if r is not None and now is not None:
                if r != now:
                    return 'inside'
                same += 1
        return 'rest' if same else 'inside'

    # edges

    def after(self, a):
        """{edge: [least, most] clocks since the wait at a completed}, both ways out of a timeout joined."""
        res = {}
        for edge, row in self.t['clocks']['since_wait'].items():
            for key in (str(a), '%d!' % a):
                if key in row:
                    lo, hi = row[key]
                    if edge in res:
                        res[edge] = [min(res[edge][0], lo), None if hi is None or res[edge][1] is None else max(res[edge][1], hi)]
                    else:
                        res[edge] = [lo, hi]
        return res

    def answers(self):
        """[(wait, edge, least, most)]: clocks from an input edge at the pad to an output edge at the pad."""
        res = []
        for edge, row in sorted(self.t['since_wait'].items(), key=lambda r: (int(r[0][:-1]), r[0])):
            for key, (lo, hi) in sorted(row.items()):
                if key == 'start' or key[-1] == '!':
                    continue
                a = int(key)
                d = self.ins[a]
                w = self.waits.get(a)
                if not w or not {'device', 'engine', 'itself'} & set(w['who']):
                    continue
                if d['name'] == 'wait' and isa.WAIT_SRCS[d['src']] in ('pin', 'edge'):
                    f = [self.cert['filters'][d['arg'] & 7]]
                elif d['name'] == 'wait' and isa.WAIT_SRCS[d['src']] == 'pattern':
                    f = self.cert['filters']
                elif d['name'] == 'jmp' and isa.CONDS[d['cond']].strip('!') == 'pin':
                    f = [self.cert['filters'][d['idx']]]
                else:
                    continue
                gap = 1
                if w['how'] == 'asks again':
                    gap = self.cert['polls'][key][1]
                least = IN_PAD + min(f) + self.least(lo) + OUT_PAD
                most = None
                if hi is not None and gap is not None:
                    most = IN_PAD + max(f) - 1 + self.most(hi + gap) + OUT_PAD
                res.append({'wait': a, 'edge': edge, 'ticks': [lo, hi], 'least': least, 'most': most})
        return res

    # deadlines

    def deadlines(self):
        """Every time by which the host has to bring or take a word (rules.md section 3)."""
        res = []
        for table in ('take1', 'take2', 'give2'):
            for dst, row in self.t[table].items():
                for src, (n,) in row.items():
                    a = int(dst)
                    res.append({'table': table, 'from': int(src), 'to': a, 'ticks': n, 'clocks': self.least(n) - 1,
                                'late': self.effect(a)})
        res.sort(key=lambda r: (r['table'], r['to'], r['from']))
        return res

    def effect(self, a):
        d = self.ins[a]
        n = d['name']
        if n == 'pull' and not d['block']:
            return 'misses'
        if n == 'push' and not d['block']:
            return 'loses'
        if n in ('jmp', 'call', 'ret'):
            return 'branches'
        return 'moves' if self.after(a) else 'waits'

    def feeds(self, settings):
        """{wait: clocks}: waits that hold up the bits for a lane. If such a wait takes longer than that, the lane
        runs empty and its line goes idle. None: not known, or the lane is empty by then in any case."""
        rows = self.lanes(settings)
        res = {}
        for to in {r['to'] for r in rows}:
            spare = [r.get('spare') for r in rows if r['to'] == to and r['bits']]
            least = min(spare) if spare and None not in spare else None
            for a in [str(to)] + list(self.t['arrive'].get(str(to), {})):
                if a != 'start' and int(a.strip('!')) in self.waits:
                    a = int(a.strip('!'))
                    res[a] = least if a not in res or least is None or res[a] is None else min(res[a], least)
        return res

    def lanes(self, settings):
        """How long the lane still has bits when the program brings the next ones, for each pair of places that
        give it bits. `spare` is in clocks: negative if the lane can run empty. `settings`: the lane registers."""
        ldiv = {int(k): max(v[0], 512) for k, v in (settings or {}).items() if v}
        codec = {d['arg'] >> 5 & 3 for d in self.ins.values() if d['name'] == 'lane' and not d['illegal'] and d['sub'] == 1}
        res = []
        for p, l, bits, ticks in self.t['lane']:
            used = {ldiv.get(s[17] if s[17] < 2 else 0) for s in self.at[p]}
            row = {'from': p, 'to': l, 'bits': bits, 'ticks': ticks}
            if bits and ticks is not None and None not in used and used:
                half = 2 if codec and all(c > 1 for c in codec) else 1
                row['spare'] = bits * half * min(used) // 256 - self.most(ticks)
            res.append(row)
        return res
