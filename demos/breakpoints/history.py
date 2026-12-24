"""The bytes that have passed on a bus, so that GDB can walk back through them.

An event is one byte on the wire, with
    address, value   where GDB sees it, and what was passed on
    original         what came, if GDB changed it
    write            it changes what is stored at `address`
    matches(address, directions)   does a watchpoint there stop on it
A place in the past is the number of an event. The byte still on the wire is not
in here; its number is `end`.

Nothing is lost silently. If bytes are missing, a Gap stands in their place, and
no value from before it is used after it.
"""

from bisect import bisect_left
from collections import deque

KEEP = 65536                            # bytes


class Gap:
    """Some bytes passed here and nobody knows how many."""
    address, write, original, value = 0, False, None, None

    def matches(self, address, directions):
        return False

    def __str__(self):
        return 'a gap: bytes were lost here, so nothing is known about them'


class Stream:
    """The past of a bus where every byte has its own address and keeps it. The
    bus has `past_events()`, how many have passed, and `past_event(n)`."""
    first = 0

    def __init__(self, bus):
        self.bus = bus

    @property
    def end(self):
        return self.bus.past_events()

    def event(self, n):
        return self.bus.past_event(n)

    def look(self, address, n, undone):
        return self.bus.look(address)

    def number(self, n):
        return n + 1

    def at(self, address):
        return [n for n in range(self.end) if self.event(n).address == address]


class History:
    def __init__(self, keep=KEEP):
        self.keep, self.first, self.events = keep, 0, deque()
        self.places = {}                # address: the numbers of its events
        self.oldest = {}                # address: its value before `first`
        self.gaps, self.gaps_gone = [], 0

    @property
    def end(self):
        return self.first + len(self.events)

    def add(self, event):
        if isinstance(event, Gap):
            self.gaps.append(self.end)
        else:
            self.places.setdefault(event.address, []).append(self.end)
        self.events.append(event)
        while len(self.events) > self.keep:
            old = self.events.popleft()
            if isinstance(old, Gap):
                self.gaps.pop(0)
                self.gaps_gone += 1
                self.oldest.clear()
            else:
                self.places[old.address].pop(0)
                self.oldest[old.address] = old.value
            self.first += 1

    def lost_since(self, n):
        """Bytes are missing somewhere after event n: keep none of those."""
        while self.end > max(n, self.first):
            event = self.events.pop()
            (self.gaps if isinstance(event, Gap) else self.places[event.address]).pop()
        self.add(Gap())

    def event(self, n):
        return self.events[n - self.first]

    def value(self, address, n):
        """The last byte seen at `address` before event n, or None."""
        places, gap = self.places.get(address, []), bisect_left(self.gaps, n)
        gap = self.gaps[gap - 1] if gap else -1
        k = bisect_left(places, n)
        if k:
            return self.event(places[k - 1]).value if places[k - 1] > gap else None
        return self.oldest.get(address) if gap < 0 else None

    def look(self, address, n, undone):
        """What GDB reads at `address` when it stands on event n. The byte on
        the wire shows at its own address, unless it was taken back."""
        here = self.event(n) if not undone and n < self.end else None
        if isinstance(here, Gap):
            return None
        if here and here.address == address:
            return here.value
        return self.value(address, n)

    def number(self, n):
        """How many bytes had come when event n did, itself included."""
        return n + 1 - self.gaps_gone - bisect_left(self.gaps, n)

    def at(self, address):
        """The numbers of all events at `address`."""
        return self.places.get(address, [])
