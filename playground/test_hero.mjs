// The recording on the page must decode to the edit it claims to show.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {decode, layout} from './web/hero.js';

const run = JSON.parse(readFileSync(new URL('../scripts/figures/breakpoint.json', import.meta.url)));
const values = side => decode(run, side).bytes.map(b => b.value);
// Address and register, then the address again and two bytes of temperature.
assert.deepEqual(values(0), [0x90, 0, 0x91, 91, 0]);
assert.deepEqual(values(2), [0x90, 0, 0x91, 21, 0]);

const view = layout(run);
assert.equal(view.stops.length, 2);
assert.ok(view.stops.every(s => s.ms > 1));
// The sensor's byte is on its wires before the stop, and on Linux's after it.
const [stop] = view.stops;
assert.ok(view.sensor[1].x < stop.x && view.linux[1].x >= stop.end - 1);
console.log('hero: 21 on the sensor side, 91 on the Linux side, 2 stops');
