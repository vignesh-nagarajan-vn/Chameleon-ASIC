"""The scoring of demos/real-bugs, on a small file where the answers are plain."""

import difflib
import importlib.util
import json
import pathlib
import re
import subprocess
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


def test_the_table_of_the_page_is_the_one_from_the_results():
    pytest.importorskip('sigrokdecode')
    spec = importlib.util.spec_from_file_location('real_bugs_judge', HERE / 'judge.py')    # another demo has a judge too
    judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(judge)
    results = json.loads((HERE / 'results.json').read_text())
    text = (HERE / 'README.md').read_text()
    assert text == judge.paged(text, results)
    other = json.loads(json.dumps(results))
    other['pcf8563']['score'] = 'Elsewhere'
    assert text != judge.paged(text, other)


def test_every_result_is_on_the_list():
    results = json.loads((HERE / 'results.json').read_text())
    names = [bug['name'] for file in ('bugs.toml', 'riot.toml') for bug in tomllib.loads((HERE / file).read_text())['bug']]
    assert list(results) == names
    for name, r in results.items():
        assert all(r['checks'].values()), name


@pytest.mark.parametrize('path', sorted((HERE / 'web').glob('*.json')), ids=lambda p: p.stem)
def test_the_file_for_the_website_tells_the_same_as_the_results(path):
    page, r = json.loads(path.read_text()), json.loads((HERE / 'results.json').read_text())[path.stem]
    assert (page['score'], page['best'], page['up'], page['wrong']) == (r['score'], r['best'], r['up'], r['value'])
    assert [[p['function'], p['file'], p['line'], p['result']] for p in page['excerpts']] == r['named']
    for run, wanted in ('bug', page['wrong']), ('fixed', page['right']):
        data = [part for part in page['runs'][run]['parts'] if part[2] == 'data']
        assert data[page['runs'][run]['at'] - 1][3] == wanted
        assert all(0 <= first <= last < len(page['runs'][run]['edges'])
                   for first, last, _, _ in page['runs'][run]['parts'])
    for piece in page['excerpts']:
        rows = piece['source'].split('\n')
        assert 0 <= piece['line'] - piece['first'] < len(rows)


def test_the_table_of_the_blind_readers_is_current():
    run = subprocess.run([sys.executable, str(HERE / 'blind.py'), '--check'], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr


def test_a_blind_answer_needs_the_very_line():
    import blind
    fixed = {'x': {'fixed': {'a/x.c': [[7, 9], [3]]}}}
    for answer, good in (('a/x.c:7', True), ('a/x.c:8', False), ('a/x.c:3', False), ('a/y.c:7', False)):
        assert blind.right({'name': 'x', 'answer': answer}, fixed) == good, answer
