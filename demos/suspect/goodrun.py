"""The first way: what did the good runs do, and where does this run leave them?

Two or more good runs become one picture, a graph of messages. A message is everything after
one START: device, direction, register, bytes. While it is built, three things are learned.

    what repeats    a message or a short row of messages with a read in it, again and again:
                    a poll or a sampling loop. How often does not matter
    what may vary   a byte that is another one in each good run. A byte from a device may
                    always vary. A byte to a device is a suspect, except when
                    - its bits follow what the device said before about the same register
                      (read, change, write back), or
                    - the good runs differ there themselves. Then the picture does not know
                      what belongs there, and says how many such bytes it has
    what may come   the messages that followed each other in any good run

`Watch` compares a run with the picture, byte by byte. It is the same code for a saved trace
and for the live bus (../wire-to-code/debugger.py).
"""

from dataclasses import dataclass, field

LONGEST = 8                 # messages in one turn of a loop
MANY = 100                  # the same read so often without a change in any good run: it hangs
BEGIN, END = -1, -2         # of the graph


@dataclass
class Suspicion:
    byte: int               # the number of the byte, from 1. One more than the last one: the run ended
    event: tuple            # (device, read, register, index, value), or None at the end
    kind: str               # value, message, missing, end, hang, rule
    text: str
    expected: list = field(default_factory=list)        # [(device, read, register, index, value or None)]

    def __str__(self):
        return ('byte %d, %s: ' % (self.byte, name(self.event)) if self.event else 'the end, after byte %d: ' % (self.byte - 1)) + self.text


def name(event):
    device, read, register, index, value = event
    return '%s, device 0x%02X, register %s%s%s' % (
        'read' if read else 'write', device, '--' if register is None else '0x%02X' % register,
        ', byte %d' % index if index else '', '' if value is None else ', value 0x%02X' % value)


@dataclass
class Message:
    key: tuple              # (device, read, register, how many bytes)
    values: tuple
    last: tuple             # for each byte: what the device said last about this register, or None


def address(event):
    """Registers count up behind the pointer, in nearly all devices."""
    return event[0], None if event[2] is None else event[2] + event[3]


def messages(events):
    rows, said = [], {}
    for event in events:
        device, read, register, index, value = event
        if not rows or index == 0 or rows[-1][0] != (device, read, register) or index != len(rows[-1][1]):
            rows.append(((device, read, register), [], []))
        rows[-1][1].append(value)
        rows[-1][2].append(said.get(address(event)))
        if read:
            said[address(event)] = value
    return [Message((*key, len(values)), tuple(values), tuple(last)) for key, values, last in rows]


class Node:
    def __init__(self, message):
        self.key, self.seen = message.key, [message]

    def same(self, message, strict):
        return self.key == message.key and (self.key[1] or not strict or self.seen[-1].values == message.values)


def fold(rows):
    """A loop goes round in the same nodes. Only with a read in it, and with the same writes each time."""
    nodes, path, i = [], [], 0
    while i < len(rows):
        for p in range(1, LONGEST + 1):
            block = rows[i:i + p]
            if len(block) == p <= len(path) and any(m.key[1] for m in block) and all(
                    nodes[path[k - p]].same(m, True) for k, m in enumerate(block)):
                for k, m in enumerate(block):
                    nodes[path[-p]].seen.append(m)
                    path.append(path[-p])
                i += p
                break
        else:
            path.append(len(nodes))
            nodes.append(Node(rows[i]))
            i += 1
    return nodes, path


def align(a, b):
    """The pairs (i, j) of nodes that are the same step of the program. The same bytes count more."""
    score = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    def worth(i, j):
        if a[i].key != b[j].key:
            return 0
        return 3 if a[i].seen[-1].values == b[j].seen[-1].values else 2
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            w = worth(i, j)
            score[i][j] = max(score[i + 1][j], score[i][j + 1], w and w + score[i + 1][j + 1])
    i = j = 0
    while i < len(a) and j < len(b):
        w = worth(i, j)
        if w and score[i][j] == w + score[i + 1][j + 1]:
            yield i, j
            i, j = i + 1, j + 1
        elif score[i][j] == score[i + 1][j]:
            i += 1
        else:
            j += 1


class Picture:
    def __init__(self, runs):
        self.runs = len(runs)
        self.nodes, self.follows = [], {}           # node: those that came after it in some run
        self.most = {}                              # a read: how often in a row at most
        order = []                                  # the nodes of all runs so far, in one row
        for events in runs:
            rows = messages(events)
            self.count(rows)
            nodes, path = fold(rows)
            pairs = dict((j, i) for i, j in align([self.nodes[n] for n in order], nodes))
            number, merged, k = {}, [], 0
            for j, node in enumerate(nodes):
                if j in pairs:
                    merged += order[k:pairs[j] + 1]
                    k = pairs[j] + 1
                    number[j] = order[pairs[j]]
                    self.nodes[number[j]].seen += node.seen
                else:
                    number[j] = len(self.nodes)
                    self.nodes.append(node)
                    merged.append(number[j])
            order = merged + order[k:]
            for a, b in zip([BEGIN] + [number[j] for j in path], [number[j] for j in path] + [END]):
                self.follows.setdefault(a, set()).add(b)
        for n, node in enumerate(self.nodes):
            if node.key[1]:
                self.follows[n].add(n)              # a read may always be a poll
        self.rules = [[None] * node.key[3] if node.key[1] else [self.rule(node, k) for k in range(node.key[3])] for node in self.nodes]

    def count(self, rows):
        n, before = 0, None
        for m in rows:
            n = n + 1 if m.key == before else 1
            before = m.key
            self.most[m.key] = max(n, self.most.get(m.key, 0))

    @staticmethod
    def rule(node, k):
        """What the good runs say about byte k of a write: (bits that are always the same, their value,
        bits that follow the device), or None if nobody can say."""
        seen = [(m.values[k], m.last[k]) for m in node.seen]
        first = seen[0][0]
        vary = 0
        for value, _ in seen:
            vary |= value ^ first
        for value, last in seen:
            if vary and (last is None or (value ^ last) & vary):
                return None                         # it varies and does not follow the register
        return 0xFF & ~vary, first & ~vary, vary

    def judge(self, n, k, value, last):
        """Is `value` fine for byte k of node n? `last`: what the device said about this register."""
        rule = self.rules[n][k]
        if rule is None:
            return True
        same, want, follow = rule
        if follow and (last is None or (value ^ last) & follow):
            return any(m.values[k] == value for m in self.nodes[n].seen)
        wrong = (value ^ want) & same
        if not wrong:
            return True
        # A bit that the driver keeps as it is differs only because the device said something else
        return last is not None and all(m.last[k] is not None and (m.last[k] ^ last) & wrong == wrong
                                        and not (m.last[k] ^ m.values[k]) & wrong for m in self.nodes[n].seen) and not (value ^ last) & wrong

    def wanted(self, n, k, last):
        rule = self.rules[n][k]
        if rule is None:
            return None
        same, want, follow = rule
        return want | (last or 0) & follow

    def unchecked(self):
        """(bytes to a device about which the good runs say nothing, all bytes to a device)"""
        rules = [r for node, rules in zip(self.nodes, self.rules) if not node.key[1] for r in rules]
        return sum(r is None for r in rules), len(rules)


def what(event):
    """One thing that the good runs did instead."""
    return name(event) if event else 'the end of the program'


class Watch:
    """Follows one run. feed(event) gives a Suspicion or None. After a suspicion it goes on, so that
    a person can let the byte go and look for the next one."""

    def __init__(self, picture):
        self.picture = picture
        self.states = {(BEGIN, 0)}                  # (node, how many of its bytes have passed)
        self.said, self.number = {}, 0
        self.skip = None                            # a message that is in no good run: (device, read, register)
        self.repeat, self.before, self.hung = 0, None, False
        self.notes = []                             # answers of a device that no good run had

    def size(self, n):
        return 0 if n == BEGIN else self.picture.nodes[n].key[3]

    def next(self, states):
        """The places for a byte that begins a message."""
        return {(m, 0) for n, k in states if k == self.size(n) for m in self.picture.follows[n]}

    def expected(self, places):
        rows = []
        for n, k in sorted(places):
            if n == END:
                rows.append(None)
                continue
            device, read, register, _ = self.picture.nodes[n].key
            last = self.said.get(address((device, read, register, k, 0)))
            rows.append((device, read, register, k, None if read else self.picture.wanted(n, k, last)))
        return list(dict.fromkeys(rows))

    def look(self, event):
        """The verdict about the next byte, without going on."""
        return self.step(event)[0]

    def feed(self, event):
        suspicion, states, skip = self.step(event)
        device, read, register, index, value = event
        self.states, self.skip = states, skip
        self.number += 1
        if index == 0:
            key = device, read, register
            self.repeat = self.repeat + 1 if key == self.before else 1
            self.before = key
        if suspicion and suspicion.kind == 'hang':
            self.hung = True
        if read:
            self.note(event)
            self.said[address(event)] = value
        return suspicion

    def note(self, event):
        seen = {m.values[k - 1] for n, k in self.states if k and n not in (BEGIN, END) for m in self.picture.nodes[n].seen}
        if len(seen) == 1 and event[4] not in seen and self.skip is None:
            self.notes.append((self.number, event, seen.pop()))

    def step(self, event):
        device, read, register, index, value = event
        picture, here = self.picture, self.number + 1
        last = self.said.get(address(event))
        if self.skip and index and self.skip == (device, read, register):
            return None, self.states, self.skip     # the rest of a message that was named already
        places = self.next(self.states) if index == 0 else {
            (n, k) for n, k in self.states if n != BEGIN and k == index < self.size(n)}
        fit = {(n, k) for n, k in places if n != END and picture.nodes[n].key[:3] == (device, read, register)}
        if index == 0:                              # lengths are only known at the end of a message
            pass
        if fit:
            good = {(n, k) for n, k in fit if read or picture.judge(n, k, value, last)}
            on = {(n, k + 1) for n, k in good or fit}
            if good:
                most = picture.most.get(picture.nodes[next(iter(good))[0]].key, 1)
                if index == 0 and read and not self.hung and self.before == (device, read, register) and self.repeat >= max(MANY, 10 * most):
                    return Suspicion(here, event, 'hang', 'the same read for the %dth time in a row. The good runs had at most %d.' % (
                        self.repeat + 1, most), []), on, None
                return None, on, None
            rows = self.expected(fit)
            return Suspicion(here, event, 'value', 'the good runs had %s here.' % ' or '.join(
                '0x%02X' % r[4] for r in rows), rows), on, None
        short = index == 0 and any(0 < k < self.size(n) for n, k in self.states) and not any(
            k == self.size(n) for n, k in self.states)
        rows = self.expected({(n, k) for n, k in self.states if 0 < k < self.size(n)} if short else places or self.next(self.states))
        found, left = self.ahead(event, places if not short else
                                 {(m, 0) for n, k in self.states for m in picture.follows[n]}) if index == 0 else (None, [])
        if index:
            text = 'in the good runs this message had ended.'
        elif short:
            text = 'the message before ended too early. In the good runs it went on with: %s.' % '; or '.join(map(what, rows[:3]))
        else:
            text = 'the good runs went on with: %s.' % '; or '.join(map(what, rows[:3]))
        if found is not None:
            if left and not short:
                text += ' %d message%s left out.' % (len(left), 's were' if len(left) > 1 else ' was')
            return Suspicion(here, event, 'missing', text, rows), found, None
        return Suspicion(here, event, 'message', text, rows), self.states, (device, read, register)

    def ahead(self, event, places):
        """The same message further on in the good runs: (states after this byte, what was left out)."""
        seen, ring, left = set(places), list(places), []
        while ring:
            fit = [(n, k) for n, k in ring if n != END and self.picture.nodes[n].key[:3] == event[:3]]
            if fit:
                last = self.said.get(address(event))
                good = [(n, k) for n, k in fit if event[1] or self.picture.judge(n, 0, event[4], last)]
                return {(n, 1) for n, _ in good or fit}, left
            left.append([n for n, _ in ring])
            ring = [(m, 0) for n, _ in ring if n != END for m in self.picture.follows[n]]
            ring = [r for r in dict.fromkeys(ring) if r not in seen]
            seen |= set(ring)
        return None, []

    def end(self):
        """The program is done. Is that where the good runs ended?"""
        if any(k == self.size(n) and END in self.picture.follows[n] for n, k in self.states):
            return None
        places = self.next(self.states) or {(n, k) for n, k in self.states if n != BEGIN}
        rows = self.expected(places)
        return Suspicion(self.number + 1, None, 'end', 'the good runs went on with: %s.' % '; or '.join(map(what, rows[:3])), rows)
