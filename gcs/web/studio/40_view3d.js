// ---------- 3D flight preview: a small perspective renderer on a 2D canvas (no WebGL, no library) ----------
// World = the map frame: x, y on the floor (metres), z up. The floor is the marker plane (map z).
const v3 = $('view3d'), g3 = v3.getContext('2d');
const cam3 = { mode: 'free', az: -2.25, el: 0.62, dist: null, target: null, fov: 50 * Math.PI / 180, user: false };
const ARM = 0.226, ROTOR_R = 0.19;            // 20EC model 1:1: motor axes ±0.2262 m, 15" props
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const crs = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const nrm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
function floorRGB() {                         // the floor colour as [r, g, b] (a #rrggbb or rgb() CSS value)
  const v = css('--floor').trim(), m = v.match(/^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i);
  if (m) return [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)];
  const n = v.match(/\d+(\.\d+)?/g); return n && n.length >= 3 ? n.slice(0, 3).map(Number) : [43, 42, 40];
}
function floorZ() { return Number.isFinite(+state.map.z) ? +state.map.z : -0.32; }
function sceneBounds() {
  const ms = state.map.markers;
  if (!ms.length) return [-1, -1, 1, 1];
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const m of ms) for (const [x, y] of corners(m)) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  return [x0, y0, x1, y1];
}
function camBasis() {
  const [bx0, by0, bx1, by1] = sceneBounds();
  const span = Math.max(bx1 - bx0, by1 - by0, 1.5);
  if (!cam3.target || !cam3.user) cam3.target = [(bx0 + bx1) / 2, (by0 + by1) / 2, floorZ() + 0.4];
  if (!cam3.dist || !cam3.user) cam3.dist = span * 1.25 + 1.2;
  let az = cam3.az, el = cam3.el, dist = cam3.dist, target = cam3.target;
  if (cam3.mode === 'top') { az = -Math.PI / 2; el = 1.5607; }
  else if (cam3.mode === 'side') { az = -Math.PI / 2; el = 0.10; }
  else if (cam3.mode === 'follow') {
    const p = state.sim ? sampleAt(state.t) : null, yaw = state.sim ? state.sim.yaw : 0;
    if (p) target = [p[1], p[2], p[3]];
    az = yaw + Math.PI; el = 0.42; dist = 2.4;
  }
  const eye = [target[0] + dist * Math.cos(el) * Math.cos(az), target[1] + dist * Math.cos(el) * Math.sin(az), target[2] + dist * Math.sin(el)];
  const f = nrm(sub(target, eye)), r = nrm(crs(f, [0, 0, 1])), u = crs(r, f);
  return { eye, f, r, u };
}
let B = null, W3 = 0, H3 = 0, F3 = 1;
const NEAR = 0.05;
function toCam(p) { const d = sub(p, B.eye); return [dot(d, B.r), dot(d, B.u), dot(d, B.f)]; }
function scr(c) { return [W3 / 2 + F3 * c[0] / c[2], H3 / 2 - F3 * c[1] / c[2], c[2]]; }
function proj(p) { const c = toCam(p); return c[2] < NEAR ? null : scr(c); }
function seg(p0, p1) {                       // a segment clipped at the near plane
  let a = toCam(p0), b = toCam(p1);
  if (a[2] < NEAR && b[2] < NEAR) return null;
  if (a[2] < NEAR) { const k = (NEAR - a[2]) / (b[2] - a[2]); a = [a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]), NEAR]; }
  if (b[2] < NEAR) { const k = (NEAR - b[2]) / (a[2] - b[2]); b = [b[0] + k * (a[0] - b[0]), b[1] + k * (a[1] - b[1]), NEAR]; }
  return [scr(a), scr(b)];
}
function line3(p0, p1) { const s = seg(p0, p1); if (!s) return; g3.beginPath(); g3.moveTo(s[0][0], s[0][1]); g3.lineTo(s[1][0], s[1][1]); g3.stroke(); }
function poly3(pts, fill, stroke) {
  // clip the polygon at the near plane in camera space (Sutherland–Hodgman), so a floor or a
  // rotor that reaches behind the camera is cut, not dropped (review 24.11, m7)
  const cs = pts.map(toCam), inside = [];
  for (let i = 0; i < cs.length; i++) {
    const a = cs[i], b = cs[(i + 1) % cs.length], ain = a[2] >= NEAR, bin = b[2] >= NEAR;
    if (ain) inside.push(a);
    if (ain !== bin) { const k = (NEAR - a[2]) / (b[2] - a[2]); inside.push([a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]), NEAR]); }
  }
  if (inside.length < 3) return null;
  const q = inside.map(scr);
  g3.beginPath(); q.forEach((v, i) => i ? g3.lineTo(v[0], v[1]) : g3.moveTo(v[0], v[1])); g3.closePath();
  if (fill) { g3.fillStyle = fill; g3.fill(); }
  if (stroke) { g3.strokeStyle = stroke; g3.stroke(); }
  return q;
}
function circle3(cx, cy, cz, r, n) { const out = []; for (let i = 0; i < n; i++) { const a = 2 * Math.PI * i / n; out.push([cx + r * Math.cos(a), cy + r * Math.sin(a), cz]); } return out; }
function render3d() {
  state.pins = [];   // review 2, m2: no clickable problem pins once the simulation is gone; rebuilt below when it is shown
  const dpr = window.devicePixelRatio || 1; W3 = v3.clientWidth; H3 = v3.clientHeight;
  if (W3 < 10 || H3 < 10) return;
  if (v3.width !== Math.round(W3 * dpr) || v3.height !== Math.round(H3 * dpr)) { v3.width = Math.round(W3 * dpr); v3.height = Math.round(H3 * dpr); }
  g3.setTransform(dpr, 0, 0, dpr, 0, 0);
  const sky = g3.createLinearGradient(0, 0, 0, H3); sky.addColorStop(0, css('--sky-top')); sky.addColorStop(1, css('--sky-bot'));
  g3.fillStyle = sky; g3.fillRect(0, 0, W3, H3);
  B = camBasis(); F3 = (H3 / 2) / Math.tan(cam3.fov / 2);
  if (GL3) GL3.clear();                                  // the drone layer is redrawn with the scene
  const zf = floorZ(), [bx0, by0, bx1, by1] = sceneBounds();
  // floor: a plate under the field and a 0.5 m grid
  const gx0 = Math.floor((bx0 - 1.0) * 2) / 2, gx1 = Math.ceil((bx1 + 1.0) * 2) / 2, gy0 = Math.floor((by0 - 1.0) * 2) / 2, gy1 = Math.ceil((by1 + 1.0) * 2) / 2;
  if ((gx1 - gx0) > 120 || (gy1 - gy0) > 120) {
    g3.fillStyle = css('--muted'); g3.font = '13px system-ui'; g3.textAlign = 'center';
    g3.fillText('The map is larger than 120 m: check the units of the marker positions (metres).', W3 / 2, H3 / 2); g3.textAlign = 'start';
    return;
  }
  g3.lineWidth = 1;
  poly3([[gx0, gy0, zf], [gx1, gy0, zf], [gx1, gy1, zf], [gx0, gy1, zf]], css('--floor'), null);
  // the heat map on the floor (11.12), same colours as the Map tab, mixed with the floor colour here and drawn
  // opaque, so the slightly overlapping cells leave no seams; the floor grid lines are drawn over it
  const hg = state.grid;
  if (hg && $('heat') && $('heat').checked) {
    const fl = floorRGB(), e = hg.step / 2 + 0.003, zh = zf + 0.0005;
    for (let j = 0; j < hg.ny; j++) for (let i = 0; i < hg.nx; i++) {
      const cx = hg.x0 + i * hg.step, cy = hg.y0 + j * hg.step, c = heatRGBA(hg.counts[j][i]), a = c[3];
      const rgb = [0, 1, 2].map(k => Math.round(fl[k] * (1 - a) + c[k] * a));
      poly3([[cx - e, cy - e, zh], [cx + e, cy - e, zh], [cx + e, cy + e, zh], [cx - e, cy + e, zh]], 'rgb(' + rgb.join(',') + ')', null);
    }
  }
  for (let x = gx0; x <= gx1 + 1e-9; x += 0.5) { g3.strokeStyle = Math.abs(x - Math.round(x)) < 1e-6 ? css('--floor-line') : css('--grid'); line3([x, gy0, zf], [x, gy1, zf]); }
  for (let y = gy0; y <= gy1 + 1e-9; y += 0.5) { g3.strokeStyle = Math.abs(y - Math.round(y)) < 1e-6 ? css('--floor-line') : css('--grid'); line3([gx0, y, zf], [gx1, y, zf]); }
  // axes from the map origin
  g3.lineWidth = 2; g3.strokeStyle = '#ff3b30'; line3([0, 0, zf], [0.5, 0, zf]); g3.strokeStyle = '#34c759'; line3([0, 0, zf], [0, 0.5, zf]); g3.strokeStyle = css('--path'); line3([0, 0, zf], [0, 0, zf + 0.5]);
  g3.font = '11px system-ui'; g3.fillStyle = css('--muted');
  for (let x = Math.ceil(gx0); x <= gx1; x++) { const p = proj([x, gy0, zf]); if (p) g3.fillText(x + ' m', p[0] + 2, p[1] - 3); }
  for (let y = Math.ceil(gy0); y <= gy1; y++) { const p = proj([gx0, y, zf]); if (p) g3.fillText(y + ' m', p[0] + 2, p[1] - 3); }
  // guard border: the map + margin; beyond it the guard lands the drone
  if (state.map.markers.length) {
    const mg = (state.sim && state.sim.limits && state.sim.limits.field_margin) || 0.30;
    g3.setLineDash([6, 5]); g3.lineWidth = 1.5;
    poly3([[bx0 - mg, by0 - mg, zf], [bx1 + mg, by0 - mg, zf], [bx1 + mg, by1 + mg, zf], [bx0 - mg, by1 + mg, zf]], null, css('--err'));
    g3.setLineDash([]);
  }
  // markers (11.12): a white frame, the real ArUco pattern (DICT_4X4_100), the ID on a small tag beside it
  for (const m of state.map.markers) {
    const z = zf + 0.002, big = Object.assign({}, m, { length: m.length * 1.28 }), sel = m.id === state.sel;
    poly3(corners(big).map(([x, y]) => [x, y, z]), '#ffffff', sel ? css('--accent') : css('--floor-line'));
    poly3(corners(m).map(([x, y]) => [x, y, z]), '#111111', null);
    const cells = arucoCells(m);
    if (cells) for (const q of cells) poly3(q.map(([x, y]) => [x, y, z + 0.0005]), '#ffffff', null);
    if (sel) { g3.lineWidth = 3; poly3(corners(big).map(([x, y]) => [x, y, z + 0.001]), null, css('--accent')); g3.lineWidth = 1; }
    const off = m.length * 0.64 * Math.SQRT2 + 0.06, tp = proj([m.x, m.y - off, z]);   // beside the frame (map −y), never on it
    if (tp) {
      const fs = Math.max(9, Math.min(16, F3 * m.length * 0.30 / tp[2])); g3.font = '600 ' + fs.toFixed(0) + 'px system-ui';
      const t = String(m.id), w = g3.measureText(t).width + 8;
      g3.fillStyle = 'rgba(0, 0, 0, 0.55)'; g3.fillRect(tp[0] - w / 2, tp[1] - fs * 0.65, w, fs * 1.3);
      g3.fillStyle = '#ffffff'; g3.textAlign = 'center'; g3.textBaseline = 'middle'; g3.fillText(t, tp[0], tp[1]); g3.textAlign = 'start'; g3.textBaseline = 'alphabetic';
    }
  }
  const r = state.sim, p = r ? sampleAt(state.t) : null;
  $('viewempty').hidden = !!(r && r.trace && r.trace.length);
  if (r && r.trace && r.trace.length) {
    const tr = r.trace;
    // camera frame and detection circle on the floor
    const fp = p ? cameraFrame(r, p) : null;
    if (fp) {
      poly3(fp.rect.map(([x, y]) => [x, y, zf + 0.003]), 'rgba(0, 113, 227, 0.08)', css('--path'));
      if (fp.cone) { g3.setLineDash([4, 4]); poly3(circle3(fp.cone[0], fp.cone[1], zf + 0.003, fp.cone[2], 36), 'rgba(0, 113, 227, 0.10)', css('--path')); g3.setLineDash([]); }
    }
    // shadow of the path on the floor, then the path coloured by markers in view
    g3.lineWidth = 2.5; g3.strokeStyle = 'rgba(70, 70, 80, 0.55)';     // the path's shadow: where it is over the floor (review 24.11, d1)
    for (let k = 1; k < tr.length; k++) if (tr[k][5] || tr[k - 1][5]) line3([tr[k - 1][1], tr[k - 1][2], zf + 0.004], [tr[k][1], tr[k][2], zf + 0.004]);
    g3.lineWidth = 3;
    for (let k = 1; k < tr.length; k++) {
      if (!tr[k][5] && !tr[k - 1][5]) continue;
      g3.strokeStyle = levelColor(tr[k][4]); g3.globalAlpha = tr[k][0] <= state.t ? 1 : 0.35;
      line3([tr[k - 1][1], tr[k - 1][2], tr[k - 1][3]], [tr[k][1], tr[k][2], tr[k][3]]);
    }
    g3.globalAlpha = 1;
    // problems on the path: click one to jump there
    for (const f of (r.preflight ? r.preflight.findings : [])) {
      if (f.t === null || f.t === undefined || f.level === 'info') continue;
      const q = sampleAt(f.t); if (!q) continue;
      const s = proj([q[1], q[2], q[3]]); if (!s) continue;
      g3.fillStyle = f.level === 'error' ? css('--err') : css('--warn');
      g3.beginPath(); g3.arc(s[0], s[1], 6, 0, 2 * Math.PI); g3.fill(); g3.strokeStyle = '#ffffff'; g3.lineWidth = 2; g3.stroke();
      state.pins.push({ x: s[0], y: s[1], f });
    }
    if (p) drawDrone3(p, r.yaw);
  }
  // the real drone, live from the mission server
  if (drone.trail.length > 1) {
    g3.strokeStyle = '#ff9500'; g3.lineWidth = 2;
    for (let k = 1; k < drone.trail.length; k++) { const a = drone.trail[k - 1], b = drone.trail[k]; line3([a.x, a.y, a.z], [b.x, b.y, b.z]); }
  }
  updateViewInfo(p);
}
// ---------- the Shmel model (11.12.2026): the Gazebo mesh at 1:1 (35_shmel_mesh.js), one blue colour, flat shading, WebGL ----------
// Props are drawn here so they can spin: motors at ±0.2262 m, 15" props (ЭТАЛОН_РАЗМЕРОВ_20EC.md).
// Body frame: f forward, l left, u up, origin = centre B (base_link, the point the simulation moves).
const SH = { motor: 0.2262, motorU: 0.016, propR: 0.19, propU: 0.046, legU: -0.217, skidL: 0.177, rpsArmed: 7.3 };
function shBox(f0, f1, l0, l1, u0, u1, tone) {
  const v = [[f0, l0, u0], [f1, l0, u0], [f1, l1, u0], [f0, l1, u0], [f0, l0, u1], [f1, l0, u1], [f1, l1, u1], [f0, l1, u1]];
  return [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]].map(ix => ({ pts: ix.map(i => v[i]), tone }));
}
function shProps(t, spinning) {                           // two-blade props; a blurred disc while they spin
  const F = [];
  for (const [sf, sl, dir] of [[1, 1, 1], [-1, -1, 1], [1, -1, -1], [-1, 1, -1]]) {
    const cf = sf * SH.motor, cl = sl * SH.motor, u = SH.propU;
    const play = Math.max(1, parseFloat(($('speed') || {}).value) || 1);    // same on-screen spin at ×5 and ×20 (no wagon-wheel flicker)
    const a0 = (spinning ? dir * 2 * Math.PI * SH.rpsArmed * t / play : 0) + (sf * sl > 0 ? 0.3 : 1.2);
    if (spinning) {
      const disc = []; for (let i = 0; i < 24; i++) { const a = 2 * Math.PI * i / 24; disc.push([cf + SH.propR * Math.cos(a), cl + SH.propR * Math.sin(a), u]); }
      F.push({ pts: disc, tone: -2 });
    }
    for (const k of [0, Math.PI]) {
      const a = a0 + k, ca = Math.cos(a), sa = Math.sin(a), w = 0.016;
      const tip = [cf + SH.propR * ca, cl + SH.propR * sa], nx = -sa * w, ny = ca * w;
      F.push({ pts: [[cf + nx * 0.6, cl + ny * 0.6, u], [tip[0] + nx * 0.4, tip[1] + ny * 0.4, u], [tip[0] - nx * 0.4, tip[1] - ny * 0.4, u], [cf - nx * 0.6, cl - ny * 0.6, u]], tone: -3 });
    }
  }
  return F;
}
// tilt from the motion, as a multirotor does: thrust leans along (horizontal acceleration + drag) / g.
// At the tested 0.10 m/s this is 1-3 degrees, as in Gazebo; the turns of the route are stops, the nose keeps its heading.
function droneTilt(t) {
  const h = 0.4, a = sampleAt(t - h), b = sampleAt(t), c = sampleAt(t + h);
  if (!a || !b || !c || !b[5]) return [0, 0, 1];
  const vx = (c[1] - a[1]) / (2 * h), vy = (c[2] - a[2]) / (2 * h);
  const ax = (c[1] - 2 * b[1] + a[1]) / (h * h), ay = (c[2] - 2 * b[2] + a[2]) / (h * h);
  const zr = (state.sim.trace[0] || b)[3];
  if (b[3] - zr < 0.03) return [0, 0, 1];                // on the floor: no lean
  const DRAG = 2.0, G = 9.81;                             // 1/s: a light 1:1 multirotor at low speed
  let tx = ax + DRAG * vx, ty = ay + DRAG * vy;
  const lim = G * Math.tan(15 * Math.PI / 180), m = Math.hypot(tx, ty);
  if (m > lim) { tx *= lim / m; ty *= lim / m; }
  return nrm([tx, ty, G]);
}
// ---------- WebGL layer for the drone: a transparent canvas over #view3d with the same camera (depth-tested) ----------
const GL3 = (() => {
  const c = document.createElement('canvas');
  c.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none;';
  v3.parentElement.insertBefore(c, v3.nextSibling);
  const gl = c.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: true });
  if (!gl) { c.remove(); return null; }
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); return o; };
  const pr = gl.createProgram();
  gl.attachShader(pr, sh(gl.VERTEX_SHADER, 'attribute vec3 aP; attribute vec3 aN; uniform mat4 uVP; uniform mat4 uM; uniform vec3 uL; varying float vL;' +
    'void main(){ vec3 n = normalize(mat3(uM) * aN); vL = 0.40 + 0.60 * abs(dot(n, uL)); gl_Position = uVP * uM * vec4(aP, 1.0); }'));
  gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, 'precision mediump float; varying float vL; uniform vec4 uC;' +
    'void main(){ gl_FragColor = vec4(uC.rgb * vL * uC.a, uC.a); }'));
  gl.linkProgram(pr);
  if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) { c.remove(); return null; }
  const loc = { P: gl.getAttribLocation(pr, 'aP'), N: gl.getAttribLocation(pr, 'aN'), VP: gl.getUniformLocation(pr, 'uVP'), M: gl.getUniformLocation(pr, 'uM'), L: gl.getUniformLocation(pr, 'uL'), C: gl.getUniformLocation(pr, 'uC') };
  // flat-shaded triangle soup: every triangle gets its own normal
  function soup(tris) {                    // tris: array of [a, b, c] points
    const P = new Float32Array(tris.length * 9), N = new Float32Array(tris.length * 9);
    tris.forEach((t, i) => { const n = nrm(crs(sub(t[1], t[0]), sub(t[2], t[0]))); for (let j = 0; j < 3; j++) { P.set(t[j], i * 9 + j * 3); N.set(n, i * 9 + j * 3); } });
    return { P, N, n: tris.length * 3 };
  }
  const b64 = (str) => { const s2 = atob(str), u8 = new Uint8Array(s2.length); for (let i = 0; i < s2.length; i++) u8[i] = s2.charCodeAt(i); return u8.buffer; };
  const vi = new Int16Array(b64(SHMEL_MESH.v)), fi = new Uint16Array(b64(SHMEL_MESH.f)), k = 0.5 / 32767;
  const V = (i) => [vi[3 * i] * k, vi[3 * i + 1] * k, vi[3 * i + 2] * k], mesh = [];
  for (let i = 0; i < fi.length; i += 3) mesh.push([V(fi[i]), V(fi[i + 1]), V(fi[i + 2])]);
  const mk = (data) => { const bp = gl.createBuffer(), bn = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, bp); gl.bufferData(gl.ARRAY_BUFFER, data.P, gl.STATIC_DRAW); gl.bindBuffer(gl.ARRAY_BUFFER, bn); gl.bufferData(gl.ARRAY_BUFFER, data.N, gl.STATIC_DRAW); return { bp, bn, n: data.n }; };
  // a white arrowhead on the lid (top of the body at u = +0.030) pointing forward (+f), so the heading is seen
  const AU = 0.033, arrow = [[[-0.02, -0.05, AU], [0.035, 0, AU], [-0.02, 0.05, AU]]];   // just the head, no shaft, ~85 deg tip (owner)
  const arrowB = mk(soup(arrow));
  const body = mk(soup(mesh)), dyn = { bp: gl.createBuffer(), bn: gl.createBuffer(), n: 0 };
  function draw(buf, rgba, M) {
    gl.uniformMatrix4fv(loc.M, false, M); gl.uniform4fv(loc.C, rgba);
    gl.bindBuffer(gl.ARRAY_BUFFER, buf.bp); gl.enableVertexAttribArray(loc.P); gl.vertexAttribPointer(loc.P, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, buf.bn); gl.enableVertexAttribArray(loc.N); gl.vertexAttribPointer(loc.N, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, buf.n);
  }
  function setDyn(tris) { const d = soup(tris); gl.bindBuffer(gl.ARRAY_BUFFER, dyn.bp); gl.bufferData(gl.ARRAY_BUFFER, d.P, gl.DYNAMIC_DRAW); gl.bindBuffer(gl.ARRAY_BUFFER, dyn.bn); gl.bufferData(gl.ARRAY_BUFFER, d.N, gl.DYNAMIC_DRAW); dyn.n = d.n; return dyn; }
  return {
    clear() {
      const dpr = window.devicePixelRatio || 1, w = Math.round(W3 * dpr), h = Math.round(H3 * dpr);
      c.style.left = v3.offsetLeft + 'px'; c.style.top = v3.offsetTop + 'px'; c.style.width = W3 + 'px'; c.style.height = H3 + 'px';
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
      gl.viewport(0, 0, c.width, c.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    },
    drone(pos, R, t, spinning) {           // R: body -> world, columns; the camera B, F3, W3, H3 as the 2D view
      const near = 0.02, far = 200, A = (far + near) / (far - near), Bz = -2 * far * near / (far - near), sx = 2 * F3 / W3, sy = 2 * F3 / H3;
      const r = B.r, u = B.u, f = B.f, e = B.eye, de = (v) => -dot(v, e);
      const VP = new Float32Array([sx * r[0], sy * u[0], A * f[0], f[0], sx * r[1], sy * u[1], A * f[1], f[1], sx * r[2], sy * u[2], A * f[2], f[2], sx * de(r), sy * de(u), A * de(f) + Bz, de(f)]);
      const M = new Float32Array([R[0][0], R[0][1], R[0][2], 0, R[1][0], R[1][1], R[1][2], 0, R[2][0], R[2][1], R[2][2], 0, pos[0], pos[1], pos[2], 1]);
      gl.useProgram(pr); gl.uniformMatrix4fv(loc.VP, false, VP); gl.uniform3fv(loc.L, nrm([-0.35, -0.45, 0.82]));
      gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
      draw(body, [0.0, 0.44, 0.89, 1], M);
      draw(arrowB, [1, 1, 1, 1], M);
      const pr2 = shProps(t, spinning), blades = [], discs = [];
      for (const fc of pr2) { const q = fc.pts, out = fc.tone === -2 ? discs : blades; for (let i = 1; i + 1 < q.length; i++) out.push([q[0], q[i], q[i + 1]]); }
      draw(setDyn(blades), [0.04, 0.16, 0.36, 1], M);
      if (discs.length) { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); draw(setDyn(discs), [0.0, 0.44, 0.89, 0.18], M); gl.depthMask(true); }
    },
  };
})();
function drawDrone3(p, yaw) {
  const [x, y, z] = [p[1], p[2], p[3]], zf = floorZ();
  g3.setLineDash([3, 4]); g3.strokeStyle = css('--muted'); g3.lineWidth = 1; line3([x, y, z + SH.legU], [x, y, zf]); g3.setLineDash([]);
  poly3(circle3(x, y, zf + 0.004, 0.24, 24), 'rgba(0, 0, 0, 0.14)', null);       // shadow
  const up = droneTilt(p[0]), axis = crs([0, 0, 1], up), sn = Math.hypot(axis[0], axis[1], axis[2]), cs = up[2];
  const k = sn > 1e-9 ? [axis[0] / sn, axis[1] / sn, axis[2] / sn] : [0, 0, 1];
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const rot = (v) => {                                    // body -> yaw -> tilt (Rodrigues) -> world
    const w = [cy * v[0] - sy * v[1], sy * v[0] + cy * v[1], v[2]];
    if (sn < 1e-9) return w;
    const kx = crs(k, w), kd = dot(k, w);
    return [w[0] * cs + kx[0] * sn + k[0] * kd * (1 - cs), w[1] * cs + kx[1] * sn + k[1] * kd * (1 - cs), w[2] * cs + kx[2] * sn + k[2] * kd * (1 - cs)];
  };
  if (GL3) { GL3.drone([x, y, z], [rot([1, 0, 0]), rot([0, 1, 0]), rot([0, 0, 1])], p[0], !!p[5]); return; }
  // no WebGL: the simple drawing of GCS 1.4.1
  for (let i = 0; i < 4; i++) {
    const a = yaw + Math.PI / 4 + i * Math.PI / 2, mx = x + ARM * Math.cos(a), my = y + ARM * Math.sin(a);
    g3.strokeStyle = css('--drone'); g3.lineWidth = 3; line3([x, y, z], [mx, my, z]);
    poly3(circle3(mx, my, z + 0.02, ROTOR_R, 22), css('--rotor'), css('--path'));
  }
  g3.strokeStyle = '#ff9500'; g3.lineWidth = 3; line3([x, y, z + 0.04], [x + cy * 0.32, y + sy * 0.32, z + 0.04]);
}
function updateViewInfo(p) {
  const box = $('viewinfo'); box.textContent = '';
  const add = (k, v) => { const d = document.createElement('div'); d.append(document.createTextNode(k + ' '), Object.assign(document.createElement('b'), { textContent: v })); box.appendChild(d); };
  if (!p) { add('map', '“' + (state.map.name || '') + '”, ' + state.map.markers.length + ' markers'); return; }
  const r = state.sim, zr = (r.trace[0] || p)[3];
  add('t', fmt(p[0], 1) + ' s');
  add('x, y', fmt(p[1], 2) + ', ' + fmt(p[2], 2) + ' m');
  add('above the floor', fmt(p[3] - zr, 2) + ' m');
  add('markers in view', fmt(p[4], 1));
  add('', p[5] ? (p[3] - zr < 0.03 ? 'motors on, on the ground' : 'in the air') : 'on the ground');
}
// ---------- mouse: rotate, pan, zoom; click a problem pin ----------
let drag3 = null;
v3.addEventListener('pointerdown', (e) => {
  const rect = v3.getBoundingClientRect(), px = e.clientX - rect.left, py = e.clientY - rect.top;
  const pin = (state.pins || []).find(q => Math.hypot(q.x - px, q.y - py) < 9);
  if (pin) { seek(pin.f.t); highlightFinding(pin.f); return; }
  drag3 = { x: e.clientX, y: e.clientY, pan: e.button === 2 || e.shiftKey };
  v3.setPointerCapture(e.pointerId); v3.classList.add('drag');
});
v3.addEventListener('pointermove', (e) => {
  if (!drag3) return;
  const dx = e.clientX - drag3.x, dy = e.clientY - drag3.y; drag3.x = e.clientX; drag3.y = e.clientY;
  if (cam3.mode !== 'free') setView('free');
  cam3.user = true; camBasis();
  if (drag3.pan) {
    const k = cam3.dist / F3;
    const rx = B.r[0], ry = B.r[1], fx = B.f[0], fy = B.f[1], fl = Math.hypot(fx, fy) || 1;
    cam3.target = [cam3.target[0] - (rx * dx - fx / fl * dy) * k, cam3.target[1] - (ry * dx - fy / fl * dy) * k, cam3.target[2]];
  } else { cam3.az -= dx * 0.008; cam3.el = Math.max(0.05, Math.min(1.55, cam3.el + dy * 0.008)); }
  render3d();
});
const end3 = () => { drag3 = null; v3.classList.remove('drag'); };
v3.addEventListener('pointerup', end3); v3.addEventListener('pointercancel', end3);
v3.addEventListener('contextmenu', (e) => e.preventDefault());
v3.addEventListener('wheel', (e) => { e.preventDefault(); camBasis(); cam3.user = true; cam3.dist = Math.max(0.6, Math.min(80, cam3.dist * Math.pow(1.0015, e.deltaY))); render3d(); }, { passive: false });
v3.addEventListener('dblclick', () => { cam3.user = false; cam3.az = -2.25; cam3.el = 0.62; render3d(); });
v3.tabIndex = 0;
v3.addEventListener('keydown', (e) => { if (e.key === ' ') { e.preventDefault(); $('play').click(); } });
function setView(mode) {
  cam3.mode = mode;
  for (const b of document.querySelectorAll('#views button')) b.setAttribute('aria-pressed', String(b.dataset.view === mode));
  store.set('view', mode); render3d();
}
for (const b of document.querySelectorAll('#views button')) b.onclick = () => setView(b.dataset.view);

// ---------- player and chart ----------
function seek(t) {
  if (!state.sim) return;
  state.t = Math.max(0, Math.min(state.sim.duration_s, t));
  $('tslider').value = state.t; $('tnow').textContent = state.t.toFixed(1) + ' s';
  if (state.tab === 'map') draw();
  render3d(); drawChart();
}
const ch = $('chart'); const cctx = ch.getContext('2d');
function drawChart() {
  const dpr = window.devicePixelRatio || 1; const W = ch.clientWidth, H = ch.clientHeight;
  if (W < 10 || H < 10) return;
  ch.width = Math.round(W * dpr); ch.height = Math.round(H * dpr); cctx.setTransform(dpr, 0, 0, dpr, 0, 0); cctx.clearRect(0, 0, W, H);
  const r = state.sim; if (!r) { cctx.fillStyle = css('--muted'); cctx.font = '12px system-ui'; cctx.fillText('height and markers in view over time', 12, H / 2 + 4); return; }
  const T = Math.max(1, r.duration_s), tr = r.trace, z0 = tr.length ? tr[0][3] : 0; const zx = (t) => 34 + (W - 44) * t / T;
  const zmin = -0.1, zmax = 1.5, cmax = 6;
  const zy = (z) => H - 16 - (H - 26) * (z - zmin) / (zmax - zmin), cy = (c) => H - 16 - (H - 26) * Math.min(c, cmax) / cmax;
  cctx.strokeStyle = css('--grid'); cctx.fillStyle = css('--muted'); cctx.font = '10px system-ui';
  for (const z of [0, 0.5, 1.0]) { cctx.beginPath(); cctx.moveTo(34, zy(z)); cctx.lineTo(W - 10, zy(z)); cctx.stroke(); cctx.fillText(z.toFixed(1) + ' m', 2, zy(z) + 3); }
  for (const f of (r.preflight ? r.preflight.findings : [])) if (f.t !== null && f.t !== undefined && f.level !== 'info') {
    cctx.fillStyle = f.level === 'error' ? css('--err') : css('--warn'); cctx.fillRect(zx(f.t) - 1, 4, 2, H - 20);
  }
  cctx.lineWidth = 2; cctx.strokeStyle = css('--path'); cctx.beginPath(); tr.forEach((p, i) => i ? cctx.lineTo(zx(p[0]), zy(p[3] - z0)) : cctx.moveTo(zx(p[0]), zy(p[3] - z0))); cctx.stroke();
  cctx.lineWidth = 1.5; cctx.strokeStyle = '#ff9500'; cctx.beginPath(); tr.forEach((p, i) => i ? cctx.lineTo(zx(p[0]), cy(p[4])) : cctx.moveTo(zx(p[0]), cy(p[4]))); cctx.stroke();
  cctx.strokeStyle = css('--ink'); cctx.lineWidth = 1; cctx.beginPath(); cctx.moveTo(zx(state.t), 4); cctx.lineTo(zx(state.t), H - 12); cctx.stroke();
  cctx.fillStyle = css('--muted'); cctx.fillText('0', 34, H - 3); cctx.fillText(T.toFixed(0) + ' s', W - 34, H - 3);
}
ch.addEventListener('pointerdown', (e) => { if (!state.sim) return; const r = ch.getBoundingClientRect(); seek((e.clientX - r.left - 34) / (r.width - 44) * Math.max(1, state.sim.duration_s)); });
let last = null;
function frame(ts) {
  if (!state.playing || !state.sim) { last = null; return; }
  if (last !== null) { state.t += (ts - last) / 1000 * parseFloat($('speed').value); }
  last = ts;
  if (state.t >= state.sim.duration_s) { state.t = state.sim.duration_s; state.playing = false; $('play').textContent = '▶'; }
  seek(state.t);
  requestAnimationFrame(frame);
}
$('play').onclick = () => { if (!state.sim) return; state.playing = !state.playing; $('play').textContent = state.playing ? '❚❚' : '▶'; if (state.playing) { if (state.t >= state.sim.duration_s) state.t = 0; requestAnimationFrame(frame); } };
$('tslider').oninput = () => seek(parseFloat($('tslider').value));
function relayout() { state.view = null; draw(); drawChart(); render3d(); }
window.addEventListener('resize', relayout);
document.addEventListener('visibilitychange', relayout);
if (window.ResizeObserver) { const ro = new ResizeObserver(relayout); ro.observe(cv); ro.observe(v3); }
