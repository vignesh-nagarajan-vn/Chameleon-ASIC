"""The score of an exam, from its raw lines. steps.py counts with it on the board, and results.py for the page."""

import re

KEYS = 'pid', 'line', 'stack'


def reason(miss):
    """Why a byte is a miss, in a few words."""
    if 'error' not in miss:
        return 'another process' if not miss['pid'] else 'another line' if not miss['line'] else 'a call is missing in the stack'
    code, said = miss.get('program'), miss.get('said', '')
    if code is not None and code < 0:
        return 'the program died (signal %d)' % -code
    if code == 3:
        return 'the driver gave the program an error'
    if 'no process is inside' in said:
        return 'GDB stopped, but no process was inside a transfer'
    if found := re.search(r'process \d+ \((.*)\)\.', said):
        return 'another process' if found[1] != 'program' else 'the program was gone when GDB came'
    return 'GDB did not stop'


def score(rows, missing=0):
    why = {}
    for miss in (m for r in rows for m in r['wrong']):
        why[reason(miss)] = why.get(reason(miss), 0) + 1
    if missing:
        why['not reached'] = missing
    return dict(bytes=sum(r['bytes'] for r in rows) + missing, **{k: sum(r[k] for r in rows) for k in KEYS}, misses=why)
