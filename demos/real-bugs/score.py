"""Compares the code that a call stack names with the code that a fix changed.
The meaning of the results is fixed in list.md. Nothing in here knows a bug by name.

    python3 demos/real-bugs/score.py OLD.c LINE FIX.diff

prints the result for one line of the file before the fix.
"""

import bisect
import pathlib
import re
import sys
from dataclasses import dataclass, field

ORDER = ['Line', 'Function', 'Definition', 'Elsewhere']


@dataclass
class Change:
    """What a fix did to one file, in line numbers of the file before the fix."""
    lines: set = field(default_factory=set)     # changed or removed
    gaps: set = field(default_factory=set)      # n: lines were only added, after line n
    words: list = field(default_factory=list)   # the text that was removed or added

    def touches(self, first, last):
        return any(first <= n <= last for n in self.lines) or any(first <= n < last for n in self.gaps)


def read_diff(text):
    """{path before the fix: Change} from a unified diff."""
    changes, change, removed = {}, None, False
    for row in text.split('\n'):
        if row.startswith('--- '):
            path = row[4:].split('\t')[0].removeprefix('a/')
            change, left, right = changes.setdefault(path, Change()), 0, 0
        elif row.startswith('+++ ') and not (left or right):
            continue
        elif hunk := re.match(r'@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@', row):
            n, left, right = int(hunk[1]), int(hunk[2] or 1), int(hunk[3] or 1)
            n, removed = n + (left == 0), False
        elif change is not None and (left or right):
            if row.startswith('-'):
                change.lines.add(n)
                n, left, removed = n + 1, left - 1, True
            elif row.startswith('+'):
                right -= 1
                if not removed:         # nothing went away here, so the place is a gap
                    change.gaps.add(n - 1)
            elif not row.startswith('\\'):
                n, left, right, removed = n + 1, left - 1, right - 1, False
                continue
            change.words.append(row[1:])
    return changes


def blank(text):
    """The same text, with comments, strings and characters turned into spaces."""
    pattern = r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
    return re.sub(pattern, lambda m: re.sub(r'[^\n]', ' ', m[0]), text, flags=re.S)


class Source:
    def __init__(self, text):
        self.text = blank(text)
        self.starts = [0] + [m.end() for m in re.finditer('\n', self.text)]
        self.macros, code = {}, self.text
        for m in re.finditer(r'^[ \t]*#(?:[^\n]*\\\n)*[^\n]*', self.text, re.M):
            name = re.match(r'\s*#\s*define\s+(\w+)', m[0])
            if name:
                span = (self.line(m.start()), self.line(m.end()))
                self.macros.setdefault(name[1], []).append((span, m[0][name.end():]))
            code = code[:m.start()] + re.sub(r'[^\n]', ' ', m[0]) + code[m.end():]
        self.code = code                # without the preprocessor's lines
        self.cuts, self.functions, self.tables = self.scan()

    def line(self, offset):
        return bisect.bisect_right(self.starts, offset)

    def scan(self):
        """Where statements end, and the functions and tables of the file."""
        cuts, functions, tables, round_, depth, begin = [], [], {}, 0, 0, 0
        for i, c in enumerate(self.code):
            round_ += (c == '(') - (c == ')')
            if round_ or c not in ';{}':
                continue
            cuts.append(i)
            if c == '{':
                depth += 1
                if depth == 1:
                    opened = i
            elif c == '}':
                depth -= 1
                if depth == 0:
                    head = self.code[begin:opened]
                    span = (self.first(begin), self.line(i))
                    if head.rstrip().endswith(')'):
                        name = re.search(r'(\w+)\s*\(', head)
                        functions.append((name[1] if name else '?', span))
                        begin = i + 1
            elif depth == 0:
                name = re.search(r'(\w+)\s*(?:\[[^=]*\])?\s*=\s*\{?', self.code[begin:i])
                if name:
                    tables[name[1]] = (self.first(begin), self.line(i))
                begin = i + 1
        return cuts, functions, tables

    def first(self, offset):
        """The line of the first code at or after an offset."""
        m = re.compile(r'\S').search(self.code, offset)
        return self.line(m.start() if m else offset)

    def statement(self, n):
        """(first line, last line, text) of the statement that line n belongs to."""
        start = self.starts[n - 1]
        at = start + len(self.code[start:].split('\n')[0]) - len(self.code[start:].split('\n')[0].lstrip())
        k = bisect.bisect_left(self.cuts, at)
        before = self.cuts[k - 1] + 1 if k else 0
        end = self.cuts[k] if k < len(self.cuts) else len(self.code)
        return self.first(before), self.line(end), self.code[before:end]

    def function(self, n):
        return next(((name, span) for name, span in self.functions if span[0] <= n <= span[1]), None)


def score(named, n, files, changes):
    """Line, Function, Definition or Elsewhere for line n of the file `named`.
    files: {path: text before the fix}, the driver's file and every header the fix changed."""
    sources = {path: Source(text) for path, text in files.items()}
    source, change = sources[named], changes.get(named, Change())
    first, last, statement = source.statement(n)
    if change.touches(first, last):
        return 'Line'
    function = source.function(n)
    if function and change.touches(*function[1]):
        return 'Function'
    todo, seen = re.findall(r'\w+', statement), set()
    while todo:
        word = todo.pop()
        if word in seen:
            continue
        seen.add(word)
        for path, other in sources.items():
            for span, body in other.macros.get(word, []):
                if changes.get(path, Change()).touches(*span):
                    return 'Definition'
                todo += re.findall(r'\w+', body)
            if word in other.tables and changes.get(path, Change()).touches(*other.tables[word]):
                return 'Definition'
    return 'Elsewhere'


def best(results):
    """(result, frames above the innermost one) for the best result of a call stack."""
    k = min(range(len(results)), key=lambda i: ORDER.index(results[i]))
    return results[k], k


if __name__ == '__main__':
    old, n, diff = sys.argv[1:]
    changes = read_diff(pathlib.Path(diff).read_text())
    path = next(p for p in changes if p.endswith(pathlib.Path(old).name))
    print(score(path, int(n), {path: pathlib.Path(old).read_text()}, changes))
