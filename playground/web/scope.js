// Render real pad samples. The time origin follows the selected frame.
import {color as theme, onTheme} from './theme.js';

const canvas = document.querySelector('#trace');
const ctx = canvas.getContext('2d');
const $ = id => document.getElementById(id);
let data, index, spi, hz, cursor, span, left, right, origin, step;

export function show(result, frame, hostMode, frequency) {
  data = result;
  index = frame;
  spi = hostMode;
  hz = frequency;
  origin = spi ? data.fifo : data.decoded[index].start;
  step = spi ? 96 : data.period;
  span = spi ? data.control - origin : Math.round(10 * step);
  cursor = null;
  $('signal').textContent = spi ? 'FIFO write · ui_in[7:5]' : 'TX · uo_out[' + data.pin + ']';
  $('scale').textContent = spi ? '5 MHz · Mode 0' : Number(data.baud).toLocaleString('en-US') + ' baud';
  $('window').textContent = span.toLocaleString('en-US') + ' clocks';
  draw();
}

const time = c => (c * 1e6 / hz).toFixed(2) + ' µs';

function draw() {
  if (!data) return;
  const {ink: green, muted: gray, hit: amber} = theme;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = w * ratio;
  canvas.height = h * ratio;
  ctx.scale(ratio, ratio);
  const small = w < 520;
  left = spi ? 59 : small ? 25 : 45;
  right = w - (small ? 13 : 26);
  const x = c => left + (right - left) * c / span;
  const text = (value, a, b, color = gray, size = 12, align = 'center') => {
    ctx.font = size + 'px Consolas, monospace';
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.textBaseline = 'middle';
    ctx.fillText(value, a, b);
  };
  function line(a,b,c,d,color) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(a,b);
    ctx.lineTo(c,d);
    ctx.stroke();
  }
  function wave(y, amplitude, samples, bit, color) {
    ctx.beginPath();
    let last;
    for (let c = 0; c < span; c++) {
      const v = (samples[origin+c] >> bit) & 1;
      const level = y + (1-v) * amplitude;
      if (!c) ctx.moveTo(x(c), level);
      else if (last !== level) {
        ctx.lineTo(x(c), last);
        ctx.lineTo(x(c), level);
      }
      last = level;
    }
    ctx.lineTo(right,last);
    ctx.strokeStyle = color;
    ctx.lineWidth = spi ? 1.3 : 2;
    ctx.lineJoin = 'round';
    ctx.stroke();
  }
  for (let y = 34; y < h-20; y += 22) line(left,y,right,y,theme.grid);
  if (spi) {
    const row = (h-47)/3;
    for (let k=0; k<3; k++) {
      const y = 29+k*row;
      const color = [amber,gray,green][k];
      text(['CS_N','SCK','MOSI'][k],left-9,y+row*.3,color,12,'right');
      wave(y,row*.6,data.inputs,7-k,color);
    }
    for (let c=6; c<span-18; c+=step) {
      line(x(c),22,x(c),h-22,theme.line);
      let byte = 0;
      for (let k=0; k<8; k++) byte = (byte<<1) | ((data.inputs[origin+c+k*12+6]>>5)&1);
      text(byte.toString(16).padStart(2,'0').toUpperCase(),x(c+48),10);
    }
  } else {
    const top = 48, bottom = h-71;
    for (let k=0; k<10; k++) {
      const a=x(k*step), b=x((k+1)*step), mid=(a+b)/2;
      const special = k === 0 || k === 9;
      const color = special ? amber : green;
      ctx.fillStyle = special ? theme.wash : k%2 ? theme.faint : theme.paper;
      ctx.fillRect(a,24,b-a,h-46);
      line(a,22,a,h-22,theme.line);
      for (let j=1; j<4; j++) line(a+(b-a)*j/4,24,a+(b-a)*j/4,h-22,theme.grid);
      const name = k===0 ? (small?'St':'Start') : k===9 ? (small?'Sp':'Stop') : 'D'+(k-1);
      text(name,mid,10,special?amber:gray,small?11:13);
      ctx.fillStyle = special ? theme.wash : theme.band;
      ctx.fillRect(a+2,h-54,b-a-4,26);
      text(data.decoded[index].bits[k],mid,h-41,color,14);
    }
    line(right,22,right,h-22,theme.line);
    for (const [v,y] of [[1,top],[0,bottom]]) {
      text(v,left-13,y);
      line(left,y,right,y,theme.line);
    }
    wave(top,bottom-top,data.tx,0,green);
    // The idle level just before the start edge is outside the window.
    if (data.tx[origin-1]) line(left,top,left,bottom,green);
  }
  const ticks = small ? 2 : 5;
  for (let k=0; k<=ticks; k++) {
    const c = span*k/ticks;
    text(time(c),x(c),h-8,gray,11,k===0?'left':k===ticks?'right':'center');
  }
  const caption = spi ? 'CS_N · SCK · MOSI' : 'Frame ' + (index+1) + ' · ' + time(span);
  if (cursor == null) {
    $('cursor').textContent = caption;
  } else {
    line(x(cursor),22,x(cursor),h-22,amber);
    const t = origin + cursor;
    const level = spi ? 'pins ' + (data.inputs[t]>>5).toString(2).padStart(3,'0') : 'TX ' + data.tx[t];
    $('cursor').textContent = '+' + cursor + ' clk · ' + time(cursor) + ' · ' + level;
  }
  canvas.setAttribute('aria-label', spi ? 'SPI write on CS_N, SCK and MOSI' :
    caption + ', TX start, data and stop bits ' + data.decoded[index].bits.join(' '));
}

function move(pos) {
  if (!data) return;
  cursor = pos == null ? null : Math.min(span-1, Math.max(0, Math.floor(pos)));
  draw();
}
canvas.onpointermove = e => move((e.offsetX-left)*span/(right-left));
canvas.onpointerleave = canvas.onblur = () => move(null);
canvas.onkeydown = e => {
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault();
    move((cursor ?? 0) + (e.key==='ArrowLeft' ? -1 : 1));
  }
};
onTheme(draw);
new ResizeObserver(() => requestAnimationFrame(draw)).observe(canvas);
