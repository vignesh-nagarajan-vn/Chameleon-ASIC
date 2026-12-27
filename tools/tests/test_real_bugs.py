"""The scoring of demos/real-bugs, on a small file where the answers are plain."""

import difflib
import pathlib
import re
import sys
import tomllib

import pytest

HERE = pathlib.Path(__file__).resolve().parents[2] / 'demos/real-bugs'
sys.path.insert(0, str(HERE))
import score  # noqa: E402

OLD = '''\
#define SHIFT 5
#define FIELD(x) \\
\t((x) << SHIFT)
#define OTHER 1

static const int table[] = {
\t1, 2,
\t3,
};

static int put(int reg, int value)
{
\t/* put(1, 2); { */
\treturn bus(reg, value);
}

static int set(const struct device *dev,
\t       int value)
{
\tint ret;

\tif (value > 3) {
\t\treturn -1;
\t}
\tret = put(1,
\t\t  FIELD(value));
\tif (ret < 0) {
\t\treturn ret;
\t}
\treturn put(2, table[value]);
}
'''


def result(line, old, new):
    fixed = OLD.replace(old, new, 1)
    assert fixed != OLD
    diff = '\n'.join(difflib.unified_diff(OLD.split('\n'), fixed.split('\n'), 'a/x.c', 'b/x.c', lineterm='', n=1))
    return score.score('x.c', line, {'x.c': OLD}, score.read_diff(diff))


def at(text):
    return next(n for n, row in enumerate(OLD.split('\n'), 1) if text in row)


@pytest.mark.parametrize('line, old, new, want', [
    ('ret = put(1', 'ret = put(1,', 'ret = put(3,', 'Line'),
    ('ret = put(1', 'FIELD(value));', 'FIELD(value + 1));', 'Line'),        # the second half of the statement
    ('FIELD(value));', 'ret = put(1,', 'ret = put(3,', 'Line'),
    ('ret = put(1', 'value > 3', 'value > 4', 'Function'),
    ('ret = put(1', '\tif (ret < 0)', '\tvalue = 0;\n\tif (ret < 0)', 'Function'),       # only adds lines
    ('ret = put(1', '\tret = put', '\tvalue &= 7;\n\tret = put', 'Function'),
    ('ret = put(1', 'SHIFT 5', 'SHIFT 4', 'Definition'),                    # through another macro
    ('ret = put(1', 'OTHER 1', 'OTHER 2', 'Elsewhere'),
    ('ret = put(1', '\t3,', '\t4,', 'Elsewhere'),
    ('return put(2', '\t3,', '\t4,', 'Definition'),
    ('return put(2', '\t3,\n', '\t3,\n\t4,\n', 'Definition'),
    ('return bus', 'ret = put(1,', 'ret = put(3,', 'Elsewhere'),
    ('return bus', '/* put(1, 2); { */', '/* nothing */', 'Function'),
])
def test_score(line, old, new, want):
    assert result(at(line), old, new) == want


def test_best_result_of_a_stack():
    assert score.best(['Elsewhere', 'Function', 'Line']) == ('Line', 2)
    assert score.best(['Elsewhere', 'Elsewhere']) == ('Elsewhere', 0)


def test_list_and_data_agree():
    bugs = tomllib.loads((HERE / 'bugs.toml').read_text())['bug']
    page = re.findall(r'^\| (\d+) \| \[`\w+`\]\(\S+/commit/(\w{40})\).*? \| `(\w+)` \|.*`0x(\w\w)`, register `0x(\w\w)`'
                      r'(?:, byte (\d+))? \| `0x(\w\w)` \| `0x(\w\w)`', (HERE / 'list.md').read_text(), re.M)
    assert len(bugs) == 20 and [int(b['n']) for b in bugs] == sorted(b['n'] for b in bugs)
    assert [(int(n), commit, name, [int(a, 16), int(r, 16), int(i or 0)], int(wrong, 16), int(right, 16))
            for n, commit, name, a, r, i, wrong, right in page] == \
        [(b['n'], b['commit'], b['name'], b['at'], b['wrong'], b['right']) for b in bugs]
    assert all(b['right'] != b['wrong'] and b['from'] in ('start', 'call') for b in bugs)
