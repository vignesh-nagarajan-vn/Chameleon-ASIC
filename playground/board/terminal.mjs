// As much of a terminal as MicroPython's prompt uses: carriage return, new line, backspace,
// "clear to the end of the line" and "so many to the left". Colours are left out.
export class Terminal {
  constructor(most = 500) { this.lines = ['']; this.column = 0; this.most = most; this.rest = ''; }
  write(text) {
    text = this.rest + text;
    this.rest = '';
    for (let k = 0; k < text.length; k++) {
      const c = text[k];
      const last = this.lines.length - 1;
      if (c === '\x1b') {
        const code = /^\x1b\[([\d;]*)([A-Za-z])/.exec(text.slice(k, k + 12));
        if (!code) {
          if (text.length - k < 12) { this.rest = text.slice(k); return; }      // the other half comes later
          continue;
        }
        if (code[2] === 'K') this.lines[last] = this.lines[last].slice(0, this.column);
        else if (code[2] === 'D') this.column = Math.max(0, this.column - (+code[1] || 1));
        k += code[0].length - 1;
      } else if (c === '\r') this.column = 0;
      else if (c === '\n') { this.lines.push(''); this.column = 0; if (this.lines.length > this.most) this.lines.shift(); }
      else if (c === '\b') this.column = Math.max(0, this.column - 1);
      else if (c >= ' ') {
        const line = this.lines[last];
        this.lines[last] = line.slice(0, this.column) + c + line.slice(this.column + 1);
        this.column++;
      }
    }
  }
}
