"""The learner with the chip: record, learn, speak. Needs Verilator."""
import copy
import os
import random
import shutil

import pytest

from chameleon.learn import bench, hear, record, traffic
from chameleon.protogen import draw, sheet as sheets, wire

pytestmark = pytest.mark.skipif(not shutil.which('verilator'), reason='needs Verilator')
KEY = 'dev-learn-1'


@pytest.fixture(scope='module')
def paths():
    return bench.simulators()


@pytest.fixture(scope='module')
def learned(paths):
    """Two protocols of the development key: (sheet, seed, takes, row, learned sheet)."""
    out, recorder = {}, record.Wire(paths[0])
    for index in 5, 32:
        truth, _ = draw.draw(KEY, index)
        seed = '%s/%d/learn' % (KEY, index)
        out[index] = truth, seed, *bench.learned(recorder, truth, seed)
    recorder.close()
    return out


def test_recorder_keeps_every_edge(paths):
    recorder = record.Wire(paths[0])
    assert record.limit(recorder, 15, 1500)[0] == 0         # the fastest line of the family
    assert record.limit(recorder, 8, 1500)[0] > 0           # and one that is too fast
    # Frames longer than the memory: the host stops in time, and what it has is right
    edges = [(n * 15 + 1000 + n // 3000 * 500000, n % 2) for n in range(6000)]
    takes = record.record(recorder, [(0, 1)] + edges)
    assert any(full for _, _, _, full in takes) and sum(len(t[2]) for t in takes) > 1000
    for _, _, stamps, _ in takes:
        assert all(12 <= b - a <= 16 or b - a > 100000 for a, b in zip(stamps, stamps[1:]))
    recorder.close()


@pytest.mark.parametrize('index', (5, 32))
def test_learned_sheet_passes_the_exam(paths, learned, index):
    truth, seed, row, mine = learned[index]
    assert mine and row['frames'] >= 20
    got = bench.exam(bench.bench.Chip(paths[1]), truth, mine, seed)
    assert got['result'] == 'learned', got
    assert len(got['spoken']) == traffic.SAID and 0 < got['refuses'] <= got['damaged']
    assert bench.damaged(truth, got, random.Random(1))[0] == traffic.SAID


def test_exam_notices_wrong_sheets(paths, learned):
    truth, seed, _, mine = learned[5]
    row = bench.control(bench.bench.Chip(paths[1]), truth, mine, learned[32][3], seed)
    assert row['changed'] == row['other'] == 'caught', row


def test_wire_judge_says_no():
    truth, _ = draw.draw(KEY, 5)
    chip, idle = 60e6 / truth['chip_rate'], truth['idle']
    text = wire.send(truth, *bench.bench.values(truth, random.Random(3)))
    edges, level = [(0, idle)], idle
    for n, c in enumerate(text + str(idle)):
        if int(c) != level:
            level = int(c)
            edges.append((1000 + round(n * chip), level))
    assert bench.said(truth, edges) == ([text.rstrip(str(idle))], None)
    bent = copy.deepcopy(edges)
    bent[4] = bent[4][0] + round(.4 * chip), bent[4][1]
    assert bench.said(truth, bent)[1]
    assert bench.said(truth, [(0, 1 - idle)] + edges[1:])[1]
