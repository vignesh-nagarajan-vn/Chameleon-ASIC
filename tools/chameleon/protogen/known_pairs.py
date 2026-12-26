"""Ten translations between protocols that exist. sigrok reads what the chip says.

    python3 -m chameleon.protogen.known_pairs [SOURCE...]      # from tools/: on the chip's RTL

The data sheets are those of known.py, at their real rates. Each protocol is heard once.
The targets are the ones whose fields may hold any bits: a NEC frame, for example, has to
repeat its address inverted, and a translation of bits does not do that. The meaning of a
message does not come along: a lamp gets the bits of the remote control's key, not a
command that it knows.
"""
import argparse
import concurrent.futures
import os

from . import bench, known, translate

PAIRS = dict(ir_nec='dali', ir_sirc='dmx512', ir_rc5='dsi', dali='ir_sirc', dsi='ir_rc5', lin='dmx512',
             dmx512='sbus_futaba', sbus_futaba='dmx512', cec='dali', qi='dsi')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('names', nargs='*', default=list(PAIRS))
    p.add_argument('--jobs', type=int, default=os.cpu_count())
    p.add_argument('--build', default=os.path.join(bench.HERE, 'build'))
    o = p.parse_args()
    exe = bench.verilate(o.build)

    def one(name):
        a, values, _, _ = known.ALL[name]()
        b = known.ALL[PAIRS[name]]()[0]
        return translate.trial(bench.Chip(exe), a, b, name, values=lambda s, rng: values(rng),
                               look=lambda wave, frames: known.judge(
                                   PAIRS[name], known.sampled(wave, b['chip_rate']), frames))

    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        rows = dict(zip(o.names, pool.map(one, o.names)))
    for name, row in rows.items():
        print('%-11s to %-11s %-7s %s' % (name, PAIRS[name], row['result'], row.get('why') or
              '%d words, %d frames heard, %d spoken' % (row['words'], row['heard'], row['spoken'])))
    return any(r['result'] != 'pass' for r in rows.values())


if __name__ == '__main__':
    raise SystemExit(main())
