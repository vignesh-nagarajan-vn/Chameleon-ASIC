import {readFileSync} from 'node:fs';
import {simulate} from './dist/simulate.mjs';

const image = JSON.parse(readFileSync(new URL('./dist/program.json', import.meta.url)));
const {tx, idle} = simulate(image, JSON.parse(process.argv[2]));
console.log(JSON.stringify({tx: [...tx], idle}));
