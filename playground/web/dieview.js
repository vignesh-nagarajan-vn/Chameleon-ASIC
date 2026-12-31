// Draws the layout: all routes, hardly visible, and on top the nets that switched, each in the color of the
// block that works. WebGL 2. Nothing here decides which net is lit: that comes from the recording (die.mjs).
const LINES = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
layout(location=0) in vec4 ends; layout(location=1) in uvec2 net_way; layout(location=2) in float layer;
uniform mat4 view; uniform vec2 pixels; uniform float width, soft, still;
uniform sampler2D light, tint;
out float side; out float bright; out vec3 color; out float reach; flat out float half_;
void main() {
  int n = int(net_way.x), v = gl_VertexID;
  ivec2 at = ivec2(n & 255, n >> 8);
  vec4 now = texelFetch(light, at, 0);
  bright = now.r;
  color = texelFetch(tint, at, 0).rgb;
  gl_Position = vec4(2., 2., 2., 1.);
  if (still < .5 && bright < .012) return;
  if (layer > 2.5) return;
  vec4 a = view * vec4(ends.xy, 0., 1.), b = view * vec4(ends.zw, 0., 1.);
  vec2 pa = a.xy / a.w * pixels * .5, pb = b.xy / b.w * pixels * .5, d = pb - pa;
  float l = length(d); d = l > .001 ? d / l : vec2(1., 0.);
  float e = float(v & 1), s = float(v >> 1) * 2. - 1.;
  float w = width * (1. + .28 * (layer - 1.)); half_ = w * .5; side = s * (half_ + soft);
  vec2 p = mix(pa, pb, e) + d * (e * 2. - 1.) * half_ + vec2(-d.y, d.x) * side;
  float um = (abs(ends.z - ends.x) * .24 + abs(ends.w - ends.y) * .21) * e;
  reach = now.g * 2550. - (float(net_way.y) + um);
  gl_Position = vec4(p / pixels * 2., 0., 1.);
}`;
const LIT = `#version 300 es
precision highp float;
in float side; in float bright; in vec3 color; in float reach; flat in float half_;
uniform float soft, front;
out vec4 o;
void main() {
  float edge = clamp((half_ + soft - abs(side)) / (2. * soft) , 0., 1.);
  float seen = front > .5 ? smoothstep(-6., 30., reach) : 1.;
  float tip = front > .5 ? exp(-max(reach, 0.) / 70.) * step(-6., reach) : 0.;
  float a = edge * seen * bright;
  o = vec4(mix(color, vec3(1.), .35 * tip) * a * (1. + .8 * tip), a);
}`;
const DIM = `#version 300 es
precision highp float;
in float side; in float bright; in vec3 color; in float reach; flat in float half_;
uniform float soft; uniform vec4 ink;
out vec4 o;
void main() { o = vec4(ink.rgb, 1.) * ink.a * clamp((half_ + soft - abs(side)) / (2. * soft), 0., 1.); }`;
const QUAD = `#version 300 es
out vec2 uv; void main() { uv = vec2(gl_VertexID & 1, gl_VertexID >> 1) ; gl_Position = vec4(uv * 2. - 1., 0., 1.); }`;
const BLUR = `#version 300 es
precision highp float; in vec2 uv; uniform sampler2D from; uniform vec2 step_; out vec4 o;
void main() {
  o = texture(from, uv) * .2270270;
  o += (texture(from, uv + step_ * 1.3846154) + texture(from, uv - step_ * 1.3846154)) * .3162162;
  o += (texture(from, uv + step_ * 3.2307692) + texture(from, uv - step_ * 3.2307692)) * .0702703;
}`;
const MIX = `#version 300 es
precision highp float; in vec2 uv; uniform sampler2D dim, lit, near, far; uniform vec3 ground; uniform vec4 gains; out vec4 o;
void main() {
  vec3 g = texture(near, uv).rgb * gains.y + texture(far, uv).rgb * gains.z;
  vec3 l = texture(lit, uv).rgb * gains.x + g;
  // Bright places get brighter, not whiter: the hue is what says who works.
  float m = max(max(l.r, l.g), max(l.b, 1e-4)), k = 1. - exp(-m * 1.35);
  l = mix(l / m, vec3(1.), .5 * smoothstep(1.2, 4., m)) * k;
  vec3 c = ground + texture(dim, uv).rgb * gains.w;
  o = vec4(c * (1. - .55 * k) + l, 1.);
}`;

const BOX = `#version 300 es
precision highp float; layout(location=0) in vec2 at; uniform mat4 view; void main() { gl_Position = view * vec4(at, 0., 1.); }`;
const FLAT = `#version 300 es
precision highp float; uniform vec4 ink; out vec4 o; void main() { o = vec4(ink.rgb, 1.) * ink.a; }`;

const hex = c => [1, 3, 5].map(k => parseInt(c.slice(k, k + 2), 16) / 255);

export class DieView {
  constructor(canvas, die, look = {}) {
    this.canvas = canvas; this.die = die;
    this.look = {ground: '#0a0d12', ink: '#7f93b5', inkAlpha: .05, width: 1, glow: [1.0, .75, .55], keep: .9, ...look};
    const gl = this.gl = canvas.getContext('webgl2', {alpha: false, antialias: false, powerPreference: 'low-power', preserveDrawingBuffer: !!look.keepBuffer});
    if (!gl) throw new Error('no WebGL 2');
    const {nets} = die;
    this.rows = Math.ceil(nets / 256);
    this.level = new Float32Array(nets);          // how bright a net is
    this.fresh = new Float32Array(nets).fill(1);  // 1: has been dark for a while, 0: switches all the time
    this.way = new Float32Array(nets).fill(1);    // how far the light has come along the wire, 1 is 2,550 um
    this.light = new Uint8Array(this.rows * 256 * 4); this.tint = new Uint8Array(this.rows * 256 * 4);
    this.lines = this.program(LINES, LIT); this.dim = this.program(LINES, DIM); this.blur = this.program(QUAD, BLUR); this.mix = this.program(QUAD, MIX); this.box = this.program(BOX, FLAT);
    this.wide = !!gl.getExtension('EXT_color_buffer_float') || !!gl.getExtension('EXT_color_buffer_half_float');
    gl.getExtension('OES_texture_float_linear');
    this.geometry();
    this.lightMap = this.map(); this.tintMap = this.map();
    this.view = {x: die.size[0] / 2, y: die.size[1] / 2, zoom: 0, tilt: 0};
    this.empty = gl.createVertexArray();
    this.sizes();
  }
  program(vertex, fragment) {
    const {gl} = this, p = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const s = gl.createShader(kind); gl.shaderSource(s, text); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(p));
    const at = {};
    for (let k = 0; k < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); k++) { const {name} = gl.getActiveUniform(p, k); at[name] = gl.getUniformLocation(p, name); }
    return {p, at};
  }
  // The longest pieces come first, so a view from far away can leave out the ones that it could not show.
  geometry() {
    const {gl, die} = this, {pieces, layer} = die, count = layer.length, [gx, gy] = die.grid;
    const run = new Float32Array(count), order = new Uint32Array(count);
    for (let k = 0; k < count; k++) { const j = k * 6; order[k] = k; run[k] = Math.abs(pieces[j] - pieces[j + 2]) * gx + Math.abs(pieces[j + 1] - pieces[j + 3]) * gy; }
    order.sort((a, b) => run[b] - run[a]);
    const data = new ArrayBuffer(count * 14), out = new DataView(data);
    order.forEach((k, to) => { for (let c = 0; c < 6; c++) out.setUint16(to * 14 + c * 2, pieces[k * 6 + c], true); out.setUint8(to * 14 + 12, layer[k]); });
    this.runs = Float32Array.from(order, k => run[k]);
    this.vertices = gl.createVertexArray(); gl.bindVertexArray(this.vertices);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.vertexAttribPointer(0, 4, gl.UNSIGNED_SHORT, false, 14, 0); gl.vertexAttribIPointer(1, 2, gl.UNSIGNED_SHORT, 14, 8); gl.vertexAttribPointer(2, 1, gl.UNSIGNED_BYTE, false, 14, 12);
    for (const k of [0, 1, 2]) { gl.enableVertexAttribArray(k); gl.vertexAttribDivisor(k, 1); }
    // The edge of the die, and the memory: one block that others made, so the routes stay out of it.
    const [w, h] = die.size, [a, b, c, d] = die.sram.map((v, k) => v / 1000 / (k & 1 ? gy : gx)), rows = [];
    for (let k = 1; k < 16; k++) { const y = b + (d - b) * k / 16; rows.push(a, y, c, y); }
    this.boxes = gl.createVertexArray(); gl.bindVertexArray(this.boxes);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, w, 0, w, h, 0, h, a, b, c, b, c, d, a, d, a, b, c, b, a, d, c, d, ...rows]), gl.STATIC_DRAW);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 8, 0); gl.enableVertexAttribArray(0);
    gl.bindVertexArray(null);
  }
  map() {
    const {gl} = this, t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 256, this.rows, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST);
    return t;
  }
  target(w, h) {
    const {gl} = this, t = gl.createTexture(), f = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, t);
    if (this.wide) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
    else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.LINEAR);
    for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    return {t, f, w, h};
  }
  sizes() {
    const {gl, canvas} = this, ratio = Math.min(this.look.ratio ?? window.devicePixelRatio ?? 1, 2.5);
    const w = Math.max(2, Math.round(canvas.clientWidth * ratio)), h = Math.max(2, Math.round(canvas.clientHeight * ratio));
    if (this.all && canvas.width === w && canvas.height === h) return false;
    canvas.width = w; canvas.height = h; this.ratio = ratio;
    for (const t of this.all ?? []) { gl.deleteTexture(t.t); gl.deleteFramebuffer(t.f); }
    const q = k => [Math.max(1, Math.ceil(w / k)), Math.max(1, Math.ceil(h / k))];
    this.base = this.target(w, h); this.lit = this.target(w, h);
    this.near = [this.target(...q(2)), this.target(...q(2))]; this.far = [this.target(...q(8)), this.target(...q(8))];
    this.all = [this.base, this.lit, ...this.near, ...this.far]; this.stale = true;
    return true;
  }
  // Where the corners of the leaning die are, for a place (X, Y) in um: x = X - cx, y = (Y - cy) cos, and
  // w = 1 + (Y - cy) sin / far makes the back smaller.
  outline(tilt) {
    const {die, view, look} = this, [gx, gy] = die.grid, c = Math.cos(tilt), s = Math.sin(tilt), far = look.far ?? 2600;
    let left = 1e9, right = -1e9, low = 1e9, high = -1e9;
    for (const X of [0, die.size[0]]) for (const Y of [0, die.size[1]]) {
      const v = (Y - view.y) * gy, w = 1 + v * s / far, x = (X - view.x) * gx / w, y = v * c / w;
      left = Math.min(left, x); right = Math.max(right, x); low = Math.min(low, y); high = Math.max(high, y);
    }
    return [left, right, low, high];
  }
  // The lean, up to `most`, at which the die fills the width of the canvas.
  leanToFill(most) {
    let tilt = 0;
    for (; tilt < most; tilt += .02) { const [l, r, b, t] = this.outline(tilt); if ((r - l) / (t - b) >= this.canvas.width / this.canvas.height) break; }
    return tilt;
  }
  // zoom 0 shows the whole die. tilt leans it back, for a flat picture. fit, if given, is in pixels for each um.
  matrix() {
    const {die, canvas, view, look} = this, [gx, gy] = die.grid, W = canvas.width, H = canvas.height;
    const c = Math.cos(view.tilt), s = Math.sin(view.tilt), far = look.far ?? 2600, cx = view.x * gx, cy = view.y * gy;
    const [left, right, low, high] = this.outline(view.tilt);
    const room = look.room ?? 1.03, k = (view.fit ?? Math.min(W / ((right - left) * room), H / ((high - low) * room))) * 2 ** view.zoom;
    this.perUm = k / this.ratio;
    const ex = 2 * k / W, ey = 2 * k / H, up = view.tilt ? (low + high) / 2 * ey : 0, w0 = 1 - cy * s / far;
    return new Float32Array([gx * ex, 0, 0, 0, 0, gy * c * ey - up * gy * s / far, 0, gy * s / far, 0, 0, 1, 0, -cx * ex, -cy * c * ey - up * w0, 0, w0]);
  }
  show(view) { Object.assign(this.view, view); this.stale = true; }
  // On the page, where is this place of the die (in steps of the grid)?
  toPage(x, y) { const m = this.matrix(), w = m[7] * y + m[15]; return [((m[0] * x + m[12]) / w + 1) / 2 * this.canvas.clientWidth, (1 - (m[5] * y + m[13]) / w) / 2 * this.canvas.clientHeight]; }
  toDie(px, py) {
    const m = this.matrix(), X = px / this.canvas.clientWidth * 2 - 1, Y = 1 - py / this.canvas.clientHeight * 2;
    const y = (m[13] - Y * m[15]) / (Y * m[7] - m[5]), w = m[7] * y + m[15];
    return [(X * w - m[12]) / m[0], y];
  }
  color(net, rgb) { this.tint.set(rgb, net * 4); }
  dark() { this.level.fill(0); this.fresh.fill(1); this.way.fill(1); }
  // `set` has a 1 for each net that switched. color(net) gives its color.
  switched(set, color) {
    const {level, fresh, way, tint} = this, {gain = .85, tire = .16, floor = .22} = this.look;
    for (let n = 0; n < set.length; n++) if (set[n]) {
      if (level[n] < .03) way[n] = 0;
      level[n] = Math.max(level[n], floor + (gain - floor) * fresh[n]);
      fresh[n] *= 1 - tire;
      const c = color(n); tint[n * 4] = c[0]; tint[n * 4 + 1] = c[1]; tint[n * 4 + 2] = c[2];
    }
  }
  // Time passes for the picture: lights fade, and the front of a new one moves along its wire.
  fade(ms) {
    const {level, fresh, way} = this, {trail = 260, rest = 900, speed = 5} = this.look;
    const f = Math.exp(-ms / trail), r = Math.exp(-ms / rest), go = ms * speed / 2550;
    for (let n = 0; n < level.length; n++) { level[n] *= f; fresh[n] = 1 - (1 - fresh[n]) * r; if (way[n] < 1) way[n] = Math.min(1, way[n] + go); }
  }
  bind(unit, texture, at) { const {gl} = this; gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, texture); gl.uniform1i(at, unit); }
  pass(program, to, set) {
    const {gl} = this; gl.useProgram(program.p); gl.bindFramebuffer(gl.FRAMEBUFFER, to?.f ?? null);
    gl.viewport(0, 0, to?.w ?? this.canvas.width, to?.h ?? this.canvas.height); set(program.at);
  }
  routes(program, to, still, width, more) {
    const {gl} = this, least = still ? .35 : .5, shortest = least * (this.coarse ?? 1) / (this.perUm * this.ratio);
    let count = this.runs.length;
    if (this.perUm * this.ratio < 6) { let a = 0, b = count; while (a < b) { const m = a + b >> 1; if (this.runs[m] > shortest) a = m + 1; else b = m; } count = a; }
    this.pass(program, to, at => {
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniformMatrix4fv(at.view, false, this.matrix()); gl.uniform2f(at.pixels, this.canvas.width, this.canvas.height);
      gl.uniform1f(at.width, width); gl.uniform1f(at.soft, .5); gl.uniform1f(at.still, +still);
      this.bind(0, this.lightMap, at.light); this.bind(1, this.tintMap, at.tint); more(at);
    });
    gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.bindVertexArray(this.vertices); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); gl.bindVertexArray(this.empty); gl.disable(gl.BLEND);
  }
  // Is the last picture still being drawn? Without a graphics card one takes a good part of a second. A page that sends
  // the next one too early fills a queue, and the whole browser waits behind it. So a loop asks here first, a slow machine
  // gets one pixel for each point and leaves out the shortest wires, and it rests between two pictures for as long as one took.
  busy() {
    const {gl} = this, now = performance.now();
    if (this.fence) {
      if (gl.clientWaitSync(this.fence, 0, 0) === gl.TIMEOUT_EXPIRED) return true;
      gl.deleteSync(this.fence); this.fence = null;
      const took = now - this.sent;
      this.late = took > 60 ? (this.late ?? 0) + 1 : 0;
      this.rest = took > 60 ? now + Math.min(took, 1000) : 0;
      if (this.late > 1) { this.late = 0; if (this.ratio > 1) this.look.ratio = 1; else this.coarse = Math.min(16, (this.coarse ?? 1) * 2); }
    }
    return now < (this.rest ?? 0);
  }
  draw() {
    const {gl, look, light, level, way} = this;
    if (gl.isContextLost()) return;
    this.sizes(); this.matrix();
    for (let n = 0, k = 0; n < level.length; n++, k += 4) { light[k] = level[n] * 255; light[k + 1] = way[n] * 255; }
    for (const [t, d] of [[this.lightMap, light], [this.tintMap, this.tint]]) {
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 256, this.rows, gl.RGBA, gl.UNSIGNED_BYTE, d);
    }
    // In nature a wire is 0.2 um wide. From far away it gets one pixel.
    const wide = Math.max(look.width * this.ratio, .28 * this.perUm * this.ratio);
    const quad = () => { gl.bindVertexArray(this.empty); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); };
    if (this.stale) {
      const a = Math.min(.55, look.inkAlpha * Math.max(1, this.perUm / .65) ** .9);
      this.routes(this.dim, this.base, true, wide * (look.inkWidth ?? .8), at => gl.uniform4f(at.ink, ...hex(look.ink), a));
      gl.useProgram(this.box.p); gl.uniformMatrix4fv(this.box.at.view, false, this.matrix()); gl.bindVertexArray(this.boxes);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      const ink = (mode, first, count, alpha) => { gl.uniform4f(this.box.at.ink, ...hex(look.ink), alpha); gl.drawArrays(mode, first, count); };
      ink(gl.TRIANGLE_STRIP, 8, 4, .1); ink(gl.LINES, 12, 30, .07); ink(gl.LINE_LOOP, 4, 4, .5); ink(gl.LINE_LOOP, 0, 4, .28);
      gl.disable(gl.BLEND); gl.bindVertexArray(this.empty);
      this.stale = false;
    }
    this.routes(this.lines, this.lit, false, wide, at => gl.uniform1f(at.front, 1));
    let from = this.lit;
    for (const pair of [this.near, this.far]) {
      for (let k = 0; k < (pair === this.far ? 3 : 1); k++) for (const [to, x, y] of [[pair[0], 1, 0], [pair[1], 0, 1]]) {
        this.pass(this.blur, to, at => { this.bind(0, from.t, at.from); gl.uniform2f(at.step_, x / to.w * (k + 1), y / to.h * (k + 1)); }); quad(); from = to;
      }
    }
    this.pass(this.mix, null, at => {
      this.bind(0, this.base.t, at.dim); this.bind(1, this.lit.t, at.lit); this.bind(2, this.near[1].t, at.near); this.bind(3, this.far[1].t, at.far);
      gl.uniform3f(at.ground, ...hex(look.ground)); gl.uniform4f(at.gains, ...look.glow, 1);
    });
    quad();
    if (this.fence) gl.deleteSync(this.fence);
    this.fence = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); this.sent = performance.now(); gl.flush();
  }
}
