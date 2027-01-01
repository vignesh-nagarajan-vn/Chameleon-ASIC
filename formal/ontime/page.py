"""Writes the tables of README.md, programs.md and rtl.md from the raw results. Nobody types a number there.

    python3 formal/ontime/page.py            # write
    python3 formal/ontime/page.py --check    # fail if a page is stale
"""

import argparse
import collections
import json
import os
import re
import sys

import library
import predict
from library import HERE

NAMES = {'host': 'host', 'device': 'other device', 'engine': 'another engine', 'lane': 'lane', 'itself': 'its own pin',
         'data': 'time or value from the data', 'memory': 'word in memory'}
LATE = {'moves': 'edges move', 'waits': 'waits, no edge moves', 'misses': 'old data sent again', 'loses': 'word lost', 'branches': 'takes another way'}


def raw(name):
    path = os.path.join(HERE, name)
    return library.read(name) if os.path.exists(path) else None


def num(n):
    return format(n, ',')


def span(clocks):
    """A time for a reader, at 60 MHz."""
    us = clocks / 60
    return '%.2g us' % us if us < 10 else '%.0f us' % us if us < 1000 else '%.3g ms' % (us / 1000)


def table(head, rows):
    return '\n'.join(['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] + ['| ' + ' | '.join(map(str, r)) + ' |' for r in rows])


class Data:
    def __init__(self):
        self.chosen = library.read('chosen.json')
        self.library = library.read('library.json')
        self.pred = library.read('predictions.json')
        self.model = raw('model_results.json') or {}
        self.first = raw('first_model_results.json') or {}
        self.rtl = raw('rtl_results.json')
        self.faults = raw('faults.json')
        self.links = raw('link_predictions.json')
        self.late = raw('late_host.json') or []
        self.link_results = raw('link_results.json')
        self.done = {k: r for k, r in self.pred.items() if r}
        self.hosts = [(k, w) for k, r in self.done.items() for w in r['waits'] if 'host' in w['who']]
        self.feeds = {}
        for k in self.done:
            self.feeds[k] = predict.timing_of(k, self.chosen[k]).feeds(self.chosen[k].get('lanes'))

    def bites(self, k, w):
        """What a late answer at this wait does: 'edge', 'lane', 'data' or None."""
        if w['edges']:
            return 'edge'
        if w['address'] in self.feeds[k] and w['who'] != ['lane']:
            return 'lane'
        if w['how'] in ('goes on without a word', 'drops the word'):
            return 'data'
        return None

    def right(self, k=None):
        c = collections.Counter()
        for key, r in self.model.items():
            if k in (None, key):
                c.update(d['right'] for d in r.get('deadlines', []))
        return c


def summary(d):
    host = collections.Counter(w['protocol'] for _, w in d.hosts)
    deads = sum(len(r['deadlines']) for r in d.done.values())
    right = d.right()
    states = sum(r.get('states', 0) for r in d.library.values())
    kinds = collections.Counter(x for r in d.done.values() for w in r['waits'] for x in w['who'])
    rows = [
        ('Programs followed completely', '%d of %d' % (len(d.done), len(d.pred)), '%s states. A separate checker accepts every certificate' % num(states)),
        ('Places that can wait or lose a word', num(sum(len(r['waits']) for r in d.done.values())),
         ', '.join('%s %s' % (num(n), NAMES[k]) for k, n in kinds.most_common()) + '. A place can wait for more than one'),
        ('Places where the host can be late', num(len(d.hosts)), 'the protocol allows it in %d, it breaks something in %d, no source says in %d' % (
            host['allowed'], host['broken'], host['unknown'])),
        ('Deadlines for the host, predicted', num(deads), 'pushed before the first was measured'),
    ]
    if right:
        exact = right['right']
        rows.append(('Right on the golden model, to the clock', '%d of %d' % (exact, deads),
                     '%d more hold and have room to spare, because no run on the shortest way was found. %d wrong, %d not measured' % (
                         right['later'], right['wrong'], right['not measured'] + deads - sum(right.values()))))
        listed = sum(x['right'] == 'right' and not x['from_reset'] for r in d.model.values() for x in r['deadlines'])
        first = collections.Counter(x['right'] for r in d.first.values() for x in r['deadlines'])
        rows.append(('The same in the first run', '%d of %d' % (first['right'], deads),
                     '%d held with room to spare, %d wrong, %d not measured. The measurement was at fault, see below' % (
                         first['later'], first['wrong'], first['not measured'])))
        rows.append(('Of the right ones, started in the middle', num(listed),
                     'the run begins in a state of the certificate that the program may or may not be able to reach'))
        seen = [a for r in d.model.values() for a in r.get('answers', []) if a.get('seen')]
        ok = [a for a in seen if a['least'] <= a['seen'][0] and a['seen'][1] <= a['most']]
        rows.append(('Answer times measured', num(len(seen)), '%d inside the predicted range, in %d both ends are reached' % (
            len(ok), sum([a['least'], a['most']] == a['seen'] for a in seen))))
    return table(['What', 'Number', 'Detail'], rows)


def verdict_of(d, k):
    """What a late host does to this program, for the table."""
    worst = []
    for w in d.done[k]['waits']:
        if 'host' in w['who'] and w['protocol'] != 'allowed':
            worst.append((w['protocol'], d.bites(k, w), w['line']))
    return worst


def groups(d):
    """Programs by what a late host does to them."""
    res = collections.OrderedDict((n, []) for n in (
        'no wait on the host', 'a late host is allowed everywhere', 'a late host can lose or repeat data, and holds up no edge',
        'a late host can hold up an edge, and it breaks the protocol', 'a late host can hold up an edge, and no source says if that is allowed'))
    names = list(res)
    for k in sorted(d.done):
        hosts = [w for w in d.done[k]['waits'] if 'host' in w['who']]
        bad = verdict_of(d, k)
        move = [b for b in bad if b[1] in ('edge', 'lane')]
        if not hosts:
            n = 0
        elif not bad:
            n = 1
        elif not move:
            n = 2
        else:
            n = 3 if any(b[0] == 'broken' for b in move) else 4
        res[names[n]].append(k)
    return res


def group_table(d):
    return table(['A late host', 'Programs'], [(n[0].upper() + n[1:], len(v)) for n, v in groups(d).items()])


def engines(d):
    """Programs that another engine can hold up, with the lines."""
    rows = []
    for k, r in sorted(d.done.items()):
        lines = sorted({w['line'] for w in r['waits'] if 'engine' in w['who']})
        if lines:
            rows.append((link(k), ', '.join(map(str, lines))))
    return rows


def link(k, up='../../'):
    path, name = k.split('#')
    return '[%s](%sprograms/%s)' % (name, up, path)


def programs(d):
    rows = []
    for k in sorted(d.pred):
        r = d.pred[k]
        if not r:
            rows.append((link(k), 'open', d.library[k]['open'], '', '', '', ''))
            continue
        waits = collections.OrderedDict()
        for w in r['waits']:
            if d.bites(k, w):
                for x in w['who']:
                    waits.setdefault(x, set()).add(w['line'])
        who = '; '.join('%s: %s' % (NAMES[x], ', '.join(map(str, sorted(v)))) for x, v in waits.items())
        dead = []
        for t, name in (('take1', 'send'), ('take2', 'send, two ahead'), ('give2', 'read')):
            hit = [x for x in r['deadlines'] if x['table'] == t]
            if hit:
                m = min(hit, key=lambda x: x['clocks'])
                dead.append('%s %s' % (name, num(m['clocks'])))
        c = collections.Counter(w['protocol'] for w in r['waits'] if 'host' in w['who'])
        ans = [a for a in r['answers'] if a['most'] is not None]
        m = d.right(k)
        total = len(r['deadlines'])
        rows.append((link(k), num(d.library[k]['states']), who or 'nobody', ', '.join(dead) or 'none',
                     ', '.join('%d %s' % (c[x], x) for x in ('allowed', 'broken', 'unknown') if c[x]) or '',
                     '%d to %d' % (min(a['least'] for a in ans), max(a['most'] for a in ans)) if ans else '',
                     '%d of %d' % (m['right'], total) if total else ''))
    return table(['Program', 'States', 'Who can hold up an edge or lose a word, and at which line', 'Shortest deadlines, clocks',
                  'Late host', 'Answer, clocks', 'Right'], rows)


def faults_found(d, kind='fault'):
    rows = [(p(r['program']), r['line'], r['what'], r['seen_late'], r['told']) for r in d.late if r['class'] == kind]
    return table(['Program', 'Line', 'What a late host does' if kind == 'fault' else 'What happens', 'Seen on the model', 'The host is told'], rows)


def p(path):
    """A link for 'folder/name'."""
    return '[%s](../../programs/%s.cham)' % (path.split('/')[1], path)


def late_summary(d):
    c = collections.Counter(r['class'] for r in d.late)
    return table(['A late host, tried on the model', 'Cases'], [
        ('The program does something wrong that its README did not say on 2027-01-01', c['fault']),
        ('The program does what its README, or the instruction set, says', c['documented limit']),
        ('I had suspected a fault, and there is none', c['not so'])])


def without(d):
    rows = [(p(r['program']), r['line'], r['what'], r['seen_before_the_repair'], r['seen_late'],
             '[%s](../../docs/firmware-verification.md#a-late-host)' % r['repaired'])
            for r in d.late if r['class'] == 'fault without a late host']
    return table(['Program', 'Line', 'What happened', 'Seen on the model before the repair', 'Seen now', 'Repaired'], rows)


def faults(d):
    c = d.faults['summary']
    more = c['tool_missed'].get('in another table', 0)
    return table(['Planted', 'Who looks', 'Noticed'], [
        ('%d changed programs' % c['programs'], 'the explorer, by the four tables of the rules', c['tool_noticed'] + c['tool_refused']),
        ('the same', 'the explorer, with its two other tables of times too', c['tool_noticed'] + c['tool_refused'] + more),
        ('the same', 'the checker, with the certificate of the old program', c['checker_noticed']),
        ('%d changed certificates' % c['certificates'], 'the checker', c['certificates_noticed'])])


WHY = {
    'only data changes': ('the program sends other data at the same times', 'no'),
    'in another table': ('a time changes in `since_last` or `arrive`, which the rules did not count', 'yes'),
    'waits for the other level': ('the program waits for a 1 in place of a 0, at the same place and for the same device', 'yes'),
    'equivalent': ('no run showed any difference', 'no'),
    'inside a range': ('the new time lies between the shortest and the longest of the table', 'yes'),
    'other order of the same times': ('two ways swap their times, so the table stays the same', 'yes'),
    'not reached': ('no random run came to the changed line. This stays open', 'not known'),
    'no table for it': ('only the moment of a lane command changes', 'yes'),
    'never executed': ('no state of the explorer reaches the line', 'no'),
    'MISSED': ('the model contradicts a table: a fault of the tool', 'yes')}


def fault_misses(d):
    c = d.faults['summary']['tool_missed']
    rows = [(k[0].upper() + k[1:], c[k], *WHY[k]) for k in sorted(c, key=lambda k: -c[k])]
    return table(['Why the explorer did not notice', 'Programs', 'What it is', 'A time changes'], rows)


def fault_certificates(d):
    c = d.faults['summary']['certificate_kinds']
    return table(['Change in the certificate', 'Planted', 'Rejected'], [(k[0].upper() + k[1:], *c[k]) for k in sorted(c)])


def random_count(d):
    res = raw('random_results.json')
    old = raw('random_first_results.json')['count']
    c, rows = res['count'], [r for r in res['rows'].values() if 'refused' not in r]
    done = [r for r in rows if 'open' not in r['sender'] and 'open' not in r['receiver']]
    order = sorted(c, key=lambda k: -c[k])
    out = [(k[0].upper() + k[1:], num(c[k])) for k in order]
    out.append(('The host can be late between frames only, in the first run', num(old['the host can be late between frames only'])))
    ok = [r for r in done if r['sender']['checker'] == r['receiver']['checker'] == 'accept']
    out.append(('Both certificates accepted by the checker', num(len(ok))))
    if done:
        out.append(('Least time for the next word, over all senders', '%s clocks' % num(min(r['sender']['deadline'] for r in done if r['sender']['deadline'] is not None))))
        out.append(('Least time to read a word, over all receivers', '%s clocks' % num(min(r['receiver']['deadline'] for r in done if r['receiver']['deadline'] is not None))))
    return table(['The 1,000 random protocols', 'Protocols'], out)


def link_named(d):
    say = {'fits': 'fits', 'open': 'open', 'does not fit': 'does not fit'}
    return table(['Set', 'Programs', 'One host'], [
        (n['name'], ', '.join(k.split('#')[1] for k in n['programs']),
         say[n['result']] + (': ' + n['why'] if n.get('why') else '')) for n in d.links['named']])


def link_sets(d):
    first = {x['set']: x for x in reversed(d.link_results['runs'])}
    rows = []
    for name, s in sorted(d.link_results['sets'].items(), key=lambda x: (x[1]['predicted'], x[0])):
        bad = '; '.join('%s: %s' % (w.split(' ', 1)[1], b[0].split(',')[0]) for w, b in first[name]['wrong'].items())
        rows.append((name.replace(' ', ', '), s['predicted'], '%d of %d' % (s['right'], s['phases']), bad or 'nothing'))
    return table(['Programs', 'Predicted', 'Runs as predicted', 'What went wrong at the first phase'], rows)


def rtl_count(d):
    done = [r for r in d.rtl['programs'].values() if r['result'] != 'not measured']
    c = collections.Counter(r['result'] for r in done)
    why = collections.Counter(reason(r) for r in d.rtl['programs'].values() if r['result'] == 'not measured')
    return table(['On the RTL', 'Programs', 'Detail'], [
        ('Measured, one deadline each', len(done), ', '.join('%d %s' % (n, k) for k, n in collections.Counter(r['seen']['kind'] for r in done).most_common())),
        ('Right to the clock', c['right'], 'in %d of all measured ones every output pad was equal to the golden model in every clock' % sum(r['like_the_model'] for r in done)),
        ('Held, with room to spare', c['later'], 'the shortest way was not found, or the real lane took longer'),
        ('Wrong', c['wrong'], ''),
        ('With a larger DIV than the test has', sum(r['div'] != r['own_div'] for r in done), 'the link is too slow for the words before the deadline, or the wait could not be seen'),
        ('Tried and not measured', sum(why.values()), '; '.join('%d: %s' % (n, k) for k, n in why.most_common()))])


def reason(r):
    texts = [w[1] for w in r['passed_over']]
    for t in ('needs a lane', 'no run from the start of the program found', 'no deadline'):
        if t in texts:
            return t
    return texts[0]


def rtl_table(d):
    rows = []
    for k, r in d.rtl['programs'].items():
        if r['result'] == 'not measured':
            rows.append((link(k), 'not measured: ' + reason(r), '', '', ''))
        else:
            rows.append((link(k), r['result'], 'line %d to %d, %s' % (r['from_line'], r['to_line'], r['table']), num(r['last_good']),
                         '%s, seen at the %s' % (r['seen']['kind'], r['seen']['seen_by'])))
    return table(['Program', 'Result', 'Deadline', 'Last clock that is on time', 'One clock later'], rows)


def link_pairs(d):
    keys = ('fits', 'does not fit', 'open', 'no room')
    rows = [(k[0].upper() + k[1:], *(num(d.links[k]['total'][x]) for x in keys), num(sum(d.links[k]['total'].values())))
            for k in d.links if k.startswith('pairs')]
    return table(['All pairs', 'Fits', 'Does not fit', 'Open', 'No room on the chip', 'Together'], rows)


PARTS = {'summary': summary, 'groups': group_table, 'programs': programs, 'engines': lambda d: table(['Program', 'Lines'], engines(d)),
         'faults_found': faults_found, 'late_summary': late_summary, 'without': without, 'link_named': link_named, 'faults': faults, 'random_count': random_count, 'link_sets': link_sets, 'rtl_count': rtl_count, 'rtl_table': rtl_table, 'fault_misses': fault_misses, 'fault_certificates': fault_certificates, 'link_pairs': link_pairs}


def fill(text, d):
    def part(m):
        return '<!-- %s -->\n%s\n<!-- end -->' % (m[1], PARTS[m[1]](d))
    return re.sub(r'<!-- (\w+) -->\n.*?<!-- end -->', part, text, flags=re.S)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    d = Data()
    for name in ('README.md', 'programs.md', 'rtl.md'):
        path = os.path.join(HERE, name)
        with open(path, encoding='utf-8') as f:
            old = f.read()
        new = fill(old, d)
        if a.check and new != old:
            sys.exit(name + ' is stale')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(new)


if __name__ == '__main__':
    main()
