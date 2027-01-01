"""Nobody knows which byte is wrong, only that something is. Where should somebody look?

    python3 demos/suspect/suspect.py learn GOOD.json trace.json trace.json...
    python3 demos/suspect/suspect.py good   GOOD.json trace.json      against runs that were right
    python3 demos/suspect/suspect.py sheet  sheets/lp5562.txt trace.json [lines.txt]      against the data sheet
    python3 demos/suspect/suspect.py bus    lines.txt [PROGRAM.elf]   against the rules of the bus

Each one prints every suspicious place, the earliest first. The first two also work live, in the
debugger of ../wire-to-code, where the chip holds the wire at the suspicious byte:

    (gdb) monitor suspect GOOD.json
    (gdb) monitor suspect sheets/lp5562.txt
"""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import goodrun      # noqa: E402
import sheet        # noqa: E402


def watch(path):
    """The thing that looks at every byte: feed(event) gives a Suspicion or None. It is made from the
    file of `learn` or from a sheet."""
    text = pathlib.Path(path).read_text()
    if text.lstrip().startswith('{'):
        data = json.loads(text)
        if data.get('kind') != 'good runs':
            raise ValueError('%s is no file of "suspect.py learn"' % path)
        return goodrun.Watch(goodrun.Picture([[tuple(e) for e in run] for run in data['runs']]))
    return sheet.Watch(sheet.Sheet(text))


def look(watcher, events):
    """Everything suspicious in a run that is over, the earliest first."""
    found = [s for s in map(watcher.feed, events) if s]
    last = watcher.end()
    return found + [last] if last else found


class Live:
    """For the debugger: looks at each byte once, while the chip holds it."""

    def __init__(self, path):
        self.watcher, self.seen, self.found, self.noted = watch(path), 0, None, 0

    def byte(self, events):
        """events: every byte so far, and the last one is on the wire now. What is suspicious about it, as text."""
        if events is None:
            return 'Some bytes of the past are gone, so nobody can say what belongs here.'
        if len(events) > self.seen:
            for event in events[self.seen:]:
                found = self.watcher.feed(tuple(event))
            self.seen = len(events)
            notes = ''.join('\nBefore this, byte %d was an answer that no good run had: %s. They had 0x%02X.' % (
                n, goodrun.name(event), had) for n, event, had in self.watcher.notes[self.noted:][-3:])
            self.found = found and 'Suspicious: %s%s' % (found, notes)
            self.noted = len(self.watcher.notes) if found else self.noted
        return self.found

    def state(self, events):
        """Where the run is now, for a person who types `monitor suspect`."""
        for event in (events or [])[self.seen:]:
            self.watcher.feed(tuple(event))
        self.seen = max(self.seen, len(events or []))
        left = self.watcher.end()
        return '%d bytes compared.%s\n' % (self.seen, ' If this is the end: %s' % left.text if left else '')


def main(args):
    if len(args) < 2:
        raise SystemExit(__doc__)
    mode, rest = args[0], args[1:]
    if mode == 'learn':
        runs = [json.loads(pathlib.Path(name).read_text()) for name in rest[1:]]
        if len(runs) < 2:
            raise SystemExit('two good runs at least: one says nothing about what may vary')
        pathlib.Path(rest[0]).write_text(json.dumps({'kind': 'good runs', 'runs': runs}) + '\n')
        picture = goodrun.Picture([[tuple(e) for e in run] for run in runs])
        print('%d runs. In %d of %d bytes to a device nobody can say what belongs there.' % (len(runs), *picture.unchecked()))
        return 0
    if mode == 'bus':
        import busrules
        found = busrules.look(rest[0], rest[1] if len(rest) > 1 else None)
    elif mode in ('good', 'sheet'):
        watcher = watch(rest[0])
        found = look(watcher, [tuple(e) for e in json.loads(pathlib.Path(rest[1]).read_text())])
        if mode == 'sheet' and len(rest) > 2:
            found += watcher.sheet.times(rest[2])
    else:
        raise SystemExit(__doc__)
    for one in found:
        print(one)
    print('%d suspicious' % len(found) if found else 'nothing suspicious')
    return bool(found)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
