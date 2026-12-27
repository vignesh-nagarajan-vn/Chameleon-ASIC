"""Five recordings of real devices for the page: the wires, what the host writes
into the chip, and the words that the RTL gives back.

    PYTHONPATH=tools python3 playground/devices.py            # writes devices.json
    PYTHONPATH=tools python3 playground/devices.py --check    # compares

The recordings are public domain, from the sigrok project (docs/recordings.md).
They are cut to one message or a few and played by test/recordings/run.py into
the Verilated RTL. The page plays the same edges into the chip in JavaScript
(devices.mjs), and test_devices.mjs compares the words. Needs Verilator and
test/requirements.txt; the first run downloads the recordings."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'test' / 'recordings'), str(ROOT / 'test' / 'realrate')]

import run  # noqa: E402

OUT = ROOT / 'playground' / 'devices.json'
MHZ = 60
# id: the function of run.py, the recording, from and to in us (None: all), how
# much faster it plays, and the names of its wires
DEVICES = {
    'charger': ('usb_power_delivery', 'usb_power_delivery/thinkpad_yoga_370/thinkpad_yoga_370-aukey_45w.sr',
                None, 1, ['CC']),
    'caliper': ('caliper', 'caliper/caliper123.45mm.sr', (0, 44e3), 10, ['CLK', 'DATA']),
    'fob': ('em4100', 'rfid/em4100/rdm630/em4100_3b00344ce7_keyfob.sr', (0, 101e3), 20, ['DATA']),
    'remote': ('ir_nec', 'ir/nec/hama_8in1/tv_matsui_0001/tv_matsui_0001_button_power_hold_3x.sr', (0, 170e3), 20, ['IR']),
    'tv': ('cec', 'cec/tv_sony_amp_yamaha_switch_off_seq.sr', None, 20, ['CEC']),
}


class Tape(run.Player):
    """A Player that keeps what goes in and what comes out."""

    def __init__(self, lines):
        _, _, window, speed, _ = DEVICES[Tape.now]
        if window:
            lines = run.cut(lines, *window)
        super().__init__(lines, speed)
        Tape.last, self.writes, self.words, self.paths = self, [], {}, []
        straight = self.b.write

        def write(addr, words):
            if not self.words:
                self.writes.append([addr, [int(w) for w in words]])
            return straight(addr, words)
        self.b.write = write

    def load(self, engine, path, tick_us, **cfg):
        prog = super().load(engine, path, tick_us, **cfg)
        self.paths.append([path, prog.base])
        return prog

    def run(self, engines, idle_us, poll_us=20, first=(), lead_us=0, each=None, idle=None):
        def keep(e):
            def one(word):
                self.words.setdefault(e, []).append(word)
                return each(word) if each else word
            return one
        return super().run(engines, idle_us, poll_us / self.speed, first, lead_us,
                           {e: keep(e) for e in engines}, idle)


def device(name):
    kind, file, window, speed, wires = DEVICES[name]
    Tape.now, run.Player = name, Tape
    _, chip, sigrok = run.RUNS[kind][0](file)
    t = Tape.last
    lines = [{'name': n, 'first': x.first,
              'edges': [round(b * MHZ / speed) - round(a * MHZ / speed)
                        for a, b in zip([0] + x.edges, x.edges)]}
             for n, x in zip(wires, t.lines)]
    return {'file': file, 'speed': speed, 'programs': t.paths, 'writes': t.writes, 'wires': lines,
            'clocks': round(max(x.length for x in t.lines) * MHZ / speed),
            'memory': kind == 'usb_power_delivery', 'words': t.words[0], 'chip': chip, 'sigrok': sigrok}


def main():
    check = '--check' in sys.argv
    run.build()
    new = {name: device(name) for name in DEVICES}
    for name, d in new.items():
        sigrok = d.pop('sigrok')
        assert d['chip'] and d['chip'] == sigrok[:len(d['chip'])], (name, d['chip'], sigrok)
        print(name, d['clocks'], 'clocks,', len(d['words']), 'words:', *d['chip'][:3])
    text = '{\n' + ',\n'.join(f' {json.dumps(n)}: {json.dumps(d)}' for n, d in new.items()) + '\n}\n'
    if check:
        if OUT.read_text() != text:
            sys.exit('playground/devices.json is stale: run playground/devices.py')
    else:
        OUT.write_text(text, newline='\n')


if __name__ == '__main__':
    main()
