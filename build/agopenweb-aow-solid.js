// Added to AgOpenWeb's page by AgOpenOS (build/publish-app.sh): the tilted (3D) view with body. The
// machines stand on the field as solids with wheels, cab, tool and shadow instead of lying on it as flat
// pictures, they stand lower on the screen so that more is seen of what comes, and the field ends in a
// sky. Seen from straight above everything stays as AgOpenWeb draws it.
//
// The map is drawn by Skia, which knows no depth, so the order does it: a machine is made of convex
// pieces that do not reach into each other. Of two such pieces that some plane keeps apart the one on
// the eye's side is painted later; within a piece only the sides that face the eye are painted.
(() => {
  const FROM = 0.15, LOWER = 0.09, STEEPER = 70 / 65;       // radians of tilt; part of the height; 65° looks as 70°
  const LIGHT = [-0.42, -0.36, 0.83], SHADE = [0.5, 0.43];  // where the light comes from; where a shadow falls, for each metre of height
  const GREEN = [58, 146, 52], DARK = [44, 47, 51], TYRE = [34, 35, 37], LUG = [58, 59, 61], RIM = [214, 208, 190], ROOF = [226, 229, 226];
  const GLASS = [112, 156, 182], STEEL = [120, 126, 132], LAMP = [255, 244, 200], RED = [214, 40, 30], AMBER = [255, 150, 20], HOPPER = [196, 60, 44];
  const solid = () => pitch > FROM && !!perspM && !!perspMInv;

  // ---- the camera ----
  const matrix = buildScreenMatrix, ground = drawGroundTextureSk, toWorld = s2w;
  buildScreenMatrix = () => {
    const was = pitch;
    pitch = was * STEEPER;
    try {
      const m = matrix();
      return m && was > 0 ? CK.M44.multiply(CK.M44.translated([0, vh * LOWER * Math.min(1, was / 1.1), 0]), m) : m;
    } finally { pitch = was; }
  };
  // The ground goes on to the horizon (it is drawn as far as the screen is wide, at least 300 m).
  drawGroundTextureSk = canvas => {
    const was = pxPerM;
    if (solid()) pxPerM = Math.min(was, Math.max(vw, vh) / 3000);
    try { ground(canvas); } finally { pxPerM = was; }
  };
  // A finger on the sky is on no place of the field.
  s2w = (x, y) => { const p = toWorld(x, y); return p && pw(p.e, p.n) > 0 ? p : null; };

  let skyPaint = null, skyKey = '', skyShader = null;
  function sky(canvas) {
    if (!solid()) return;
    const l = Math.hypot(perspM[12], perspM[13]); if (l < 1e-6) return;
    const e = perspM[12] / l, n = perspM[13] / l, horizon = (perspM[4] * e + perspM[5] * n) / l;
    const far = Math.max(300, 4 * vh / pxPerM), haze = w2s(camE + e * far, camN + n * far)[1];
    if (haze <= 0) return;
    const key = [Math.round(horizon * 2), Math.round(haze * 2), mapIsDay].join();
    if (key !== skyKey) {
      skyKey = key;
      if (!skyPaint) skyPaint = new CK.Paint();
      if (skyShader) skyShader.delete();
      const [high, low] = mapIsDay ? [[74, 136, 196], [206, 224, 236]] : [[6, 10, 20], [38, 48, 64]];
      const top = Math.min(0, horizon - 1), at = y => (y - top) / (haze - top);
      skyShader = CK.Shader.MakeLinearGradient([0, top], [0, haze], [CK.Color(...high, 1), CK.Color(...low, 1), CK.Color(...low, 0)], [0, at(horizon), 1], CK.TileMode.Clamp);
      skyPaint.setShader(skyShader);
    }
    canvas.drawRect(CK.LTRBRect(0, 0, vw, haze), skyPaint);
  }

  // ---- pieces: { box: [x0, x1, y0, y1, z0, z1], faces: [{ at: [points], colour, on: [{ at, colour }] }] } ----
  // x to the right, y forward, z up, in metres. The points of a face go round it against the clock, seen from outside.
  // A block from the rectangle `b` at the height z0 to the rectangle `t` at z1 (both x0, x1, y0, y1).
  function block(b, t, z0, z1, colour, marks = {}) {
    const p = [[b[0], b[2], z0], [b[1], b[2], z0], [b[1], b[3], z0], [b[0], b[3], z0], [t[0], t[2], z1], [t[1], t[2], z1], [t[1], t[3], z1], [t[0], t[3], z1]];
    const sides = { back: [0, 1, 5, 4], right: [1, 2, 6, 5], front: [2, 3, 7, 6], left: [3, 0, 4, 7], top: [4, 5, 6, 7], under: [3, 2, 1, 0] };
    const faces = Object.entries(sides).map(([side, q]) => {
      const at = q.map(i => p[i]), own = marks[side] || (side === 'left' || side === 'right' ? marks.side : null) || [];
      // A mark: [from, to] across and [from, to] up, as parts of the side.
      const on = own.map(([u0, u1, v0, v1, c]) => ({ colour: c, at: [[u0, v0], [u1, v0], [u1, v1], [u0, v1]].map(([u, v]) => mix(mix(at[0], at[1], u), mix(at[3], at[2], u), v)) }));
      return { at, colour: marks[side + 'Colour'] || colour, on };
    });
    return { box: [Math.min(b[0], t[0]), Math.max(b[1], t[1]), Math.min(b[2], t[2]), Math.max(b[3], t[3]), z0, z1], faces };
  }
  const mix = (a, b, u) => a.map((v, i) => v + (b[i] - v) * u);
  const box = (x0, x1, y0, y1, z0, z1, colour, marks) => block([x0, x1, y0, y1], [x0, x1, y0, y1], z0, z1, colour, marks);
  // A bar between two points, `w` wide and high.
  function bar(p, q, w, colour) {
    const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, x = (q[1] - p[1]) / l * w / 2, y = -(q[0] - p[0]) / l * w / 2, h = w / 2;
    const at = [[p, -1, -1], [p, 1, -1], [q, 1, -1], [q, -1, -1], [p, -1, 1], [p, 1, 1], [q, 1, 1], [q, -1, 1]].map(([o, s, u]) => [o[0] + s * x, o[1] + s * y, o[2] + u * h]);
    const of = i => [Math.min(...at.map(a => a[i])), Math.max(...at.map(a => a[i]))];
    return { box: [...of(0), ...of(1), ...of(2)], faces: [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [4, 5, 6, 7]].map(f => ({ at: f.map(i => at[i]), colour, on: [] })) };
  }
  // A wheel on its axle at (x, y): `turned` in radians to the right, `rolled` in metres.
  const TEETH = 22;
  function wheel(x, y, r, w, turned = 0, rolled = 0) {
    const c = Math.cos(turned), s = Math.sin(turned), put = (u, v, z) => [x + u * c + v * s, y - u * s + v * c, z], h = w / 2, faces = [];
    const ring = (u, k, turn, count = TEETH) => Array.from({ length: count }, (_, i) => { const a = -(i / count) * 2 * Math.PI * turn - rolled / r; return put(u, Math.sin(a) * r * k, r + Math.cos(a) * r * k); });
    const out = ring(h, 1, 1), into = ring(-h, 1, 1), n = TEETH;
    for (let i = 0; i < n; i++) faces.push({ at: [out[i], out[(i + 1) % n], into[(i + 1) % n], into[i]], colour: i % 2 ? TYRE : LUG, on: [] });
    for (const side of [1, -1]) faces.push({ at: ring(side * h, 1, -side), colour: TYRE, on: [{ at: ring(side * h, 0.62, -side, 16), colour: RIM }, { at: ring(side * h, 0.24, -side, 6), colour: STEEL }] });
    const a = Math.abs(h * c) + Math.abs(r * s), b = Math.abs(h * s) + Math.abs(r * c);
    return { box: [x - a, x + a, y - b, y + b, 0, 2 * r], faces, round: true };
  }
  const windows = [[0.07, 0.93, 0.06, 0.94, GLASS]], pair = (f, ...a) => [f(-1, ...a), f(1, ...a)];
  const cab = (x, y0, y1, z0, z1, k) => [
    block([-x, x, y0, y1], [-x * 0.92, x * 0.92, y0 + 0.08 * k, y1 - 0.12 * k], z0, z1, DARK, { front: windows, back: windows, side: windows }),
    block([-x * 1.08, x * 1.08, y0 - 0.08 * k, y1 + 0.12 * k], [-x, x, y0, y1], z1, z1 + 0.2 * k, ROOF, { front: [[0.06, 0.2, 0.2, 0.8, LAMP], [0.8, 0.94, 0.2, 0.8, LAMP]], back: [[0.06, 0.2, 0.2, 0.8, LAMP], [0.8, 0.94, 0.2, 0.8, LAMP]] }),
    box(-x * 0.9, -x * 0.7, y0 + 0.1 * k, y0 + 0.26 * k, z1 + 0.2 * k, z1 + 0.38 * k, AMBER),
    box(-0.12 * k, 0.12 * k, (y0 + y1) / 2 - 0.12 * k, (y0 + y1) / 2 + 0.12 * k, z1 + 0.2 * k, z1 + 0.29 * k, [250, 250, 250])];
  const limit = (v, a, b) => Math.max(a, Math.min(b, v));

  // The pieces of a machine, in groups along its length: { pieces, y, turned } from front to back, each
  // turned about the machine's middle; between two of them is a plane across at y.
  function tractor(tw, wb, steer, rolled) {
    const k = limit(wb / 2.7, 0.6, 1.5), R = 0.93 * k, F = 0.66 * k, w = limit(tw * 0.29, 0.3, 0.8), x = limit((tw - w) / 2 / 0.68, 0.6 * k, 1.3 * k), nose = wb + 0.75 * k;
    return [{ pieces: [
      ...pair(s => wheel(s * tw / 2, 0, R, w, 0, rolled)), ...pair(s => wheel(s * tw / 2, wb, F, w * 0.8, steer, rolled)),
      box(-tw / 2 + w * 0.5, tw / 2 - w * 0.5, wb - 0.1 * k, wb + 0.1 * k, F - 0.12 * k, F + 0.05 * k, STEEL),
      box(-0.27 * x, 0.27 * x, -0.55 * k, nose - 0.05 * k, F + 0.06 * k, 0.98 * k, DARK),
      box(-0.33 * x, 0.33 * x, nose, nose + 0.28 * k, 0.55 * k, 1.02 * k, DARK),
      block([-0.44 * x, 0.44 * x, 0.76 * k, nose], [-0.37 * x, 0.37 * x, 0.76 * k, nose - 0.1 * k], 0.99 * k, 1.72 * k, GREEN,
        { front: [[0.2, 0.8, 0.08, 0.62, DARK], [0.06, 0.34, 0.68, 0.88, LAMP], [0.66, 0.94, 0.68, 0.88, LAMP]], side: [[0.3, 0.75, 0.2, 0.62, DARK]], top: [[0.44, 0.56, 0.05, 0.95, [46, 120, 42]]] }),
      box(0.4 * x, 0.5 * x, 0.92 * k, 1.04 * k, 1.73 * k, 2.6 * k, STEEL),
      box(-0.62 * x, 0.62 * x, -0.72 * k, 0.74 * k, 0.99 * k, 1.45 * k, GREEN, { back: [[0.3, 0.7, 0.1, 0.8, DARK]] }),
      ...cab(0.68 * x, -0.74 * k, 0.74 * k, 1.46 * k, 2.6 * k, k),
      ...pair(s => { const a = s * 0.7 * x, b = s * (tw + w) / 2, l = Math.min(a, b), r = Math.max(a, b); return block([l, r, -0.88 * R, 0.8 * R], [l, r, -0.6 * R, 0.62 * R], 2 * R + 0.03, 2 * R + 0.2 * k, GREEN, { back: [s < 0 ? [0.08, 0.42, 0.2, 0.85, RED] : [0.58, 0.92, 0.2, 0.85, RED]] }); }),
    ] }];
  }
  function harvester(tw, wb, steer, rolled) {
    const k = limit(wb / 3.6, 0.6, 1.4), R = 0.95 * k, r = 0.6 * k, w = limit(tw * 0.26, 0.35, 0.9), x = (tw - w) / 2 - 0.05, X = (tw + w) / 2, b = -wb - 1.3 * k;
    return [{ pieces: [
      ...pair(s => wheel(s * tw / 2, 0, R, w, 0, rolled)), ...pair(s => wheel(s * tw / 2 * 0.95, -wb, r, w * 0.65, -steer, rolled)),
      box(-tw / 2 + w * 0.3, tw / 2 - w * 0.3, -wb - 0.12 * k, -wb + 0.12 * k, r - 0.1 * k, r + 0.1 * k, STEEL),
      box(-x, x, -wb + r + 0.15, 0.9 * k, 0.6 * k, 1.95 * k, DARK),
      block([-0.8 * x, 0.8 * x, b, -wb + r], [-0.8 * x, 0.8 * x, b - 0.2 * k, -wb + r], 1.25 * k, 1.95 * k, DARK),
      block([-X, X, b + 0.1 * k, -0.35 * k], [-X, X, b + 0.35 * k, -0.35 * k], 1.96 * k, 3.05 * k, GREEN,
        { back: [[0.25, 0.75, 0.15, 0.75, DARK], [0.03, 0.12, 0.15, 0.45, RED], [0.88, 0.97, 0.15, 0.45, RED]], side: [[0.08, 0.55, 0.15, 0.7, [48, 124, 44]]] }),
      block([-0.62 * X, 0.7 * X, -0.68 * wb, -0.5 * k], [-0.8 * X, 0.88 * X, -0.74 * wb, -0.4 * k], 3.06 * k, 3.5 * k, DARK, { top: [[0.08, 0.92, 0.08, 0.92, [222, 178, 72]]] }),
      bar([-0.93 * X, -0.5 * k, 3.25 * k], [-0.93 * X, b + 0.1 * k, 3.25 * k], 0.34 * k, GREEN),
      box(-x, x, -0.33 * k, 1.4 * k, 1.96 * k, 2.1 * k, GREEN),
      ...cab(Math.min(0.85 * k, X), -0.2 * k, 1.35 * k, 2.11 * k, 3.35 * k, k),
    ] }];
  }
  function articulated(tw, wb, steer, rolled) {
    const k = limit(wb / 3.6, 0.6, 1.5), R = 0.95 * k, w = limit(tw * 0.27, 0.35, 0.75), a = wb / 2, x = limit((tw - w) / 2 / 0.68, 0.6 * k, 1.3 * k), nose = a + 1.75 * k;
    const wheels = y => [...pair(s => wheel(s * tw / 2, y, R, w, 0, rolled)), ...pair(s => wheel(s * (tw / 2 + w * 1.12), y, R, w, 0, rolled))];
    return [
      { turned: steer / 2, pieces: [...wheels(a),
        box(-0.4 * x, 0.4 * x, 0.1, nose - 0.1 * k, 0.7 * k, 1.2 * k, DARK),
        block([-0.52 * x, 0.52 * x, a - 0.05 * k, nose], [-0.45 * x, 0.45 * x, a - 0.05 * k, nose - 0.12 * k], 1.21 * k, 2.15 * k, GREEN,
          { front: [[0.15, 0.85, 0.08, 0.62, DARK], [0.06, 0.3, 0.68, 0.88, LAMP], [0.7, 0.94, 0.68, 0.88, LAMP]], side: [[0.35, 0.8, 0.2, 0.62, DARK]], top: [[0.44, 0.56, 0.05, 0.95, [46, 120, 42]]] }),
        box(0.5 * x, 0.6 * x, a + 0.1 * k, a + 0.24 * k, 2.16 * k, 3 * k, STEEL),
        box(-0.66 * x, 0.66 * x, 0.12, a - 0.06 * k, 1.21 * k, 1.75 * k, GREEN),
        ...cab(0.72 * x, 0.1, a - 0.08 * k, 1.76 * k, 2.95 * k, k)] },
      { y: 0, turned: -steer / 2, pieces: [...wheels(-a),
        box(-0.4 * x, 0.4 * x, -a - 1.1 * k, -0.1, 0.7 * k, 1.2 * k, DARK),
        block([-0.62 * x, 0.62 * x, -a - 0.95 * k, -0.25 * k], [-0.55 * x, 0.55 * x, -a - 0.8 * k, -0.3 * k], 1.21 * k, 1.9 * k, GREEN, { back: [[0.05, 0.2, 0.3, 0.7, RED], [0.8, 0.95, 0.3, 0.7, RED], [0.3, 0.7, 0.15, 0.85, DARK]] }),
        ...pair(s => { const l = s > 0 ? 0.68 * x : -tw / 2 - w * 1.6, r = s > 0 ? tw / 2 + w * 1.6 : -0.68 * x; return box(l, r, -a - 0.7 * R, -a + 0.7 * R, 2 * R + 0.03, 2 * R + 0.12 * k, GREEN); })] }];
  }

  // The tool: over each section a body in the colour of its state (the same places and colours as on the
  // flat map), on a frame that is held by the hitch. What kind of tool it is, the program does not know.
  function tool(mount, spans, colours, hitch, high, rolled) {
    const lo = Math.min(...spans.map(s => s.left)), hi = Math.max(...spans.map(s => s.right)), front = mount === 0, side = front ? -1 : 1, mid = (lo + hi) / 2;
    const span = (a, b) => side > 0 ? [a, b] : [-b, -a], [f0, f1] = span(0.15, 0.4), pieces = [];
    spans.forEach((s, i) => {
      const l = s.left + 0.04, r = s.right - 0.04, c = colours[i] || colours[-1];
      if (r - l < 0.02) return;
      const [y0, y1] = span(-1, 0.13), inset = Math.min(0.12, (r - l) / 4);
      const body = block([l, r, y0, y1], [l + inset / 2, r - inset / 2, y0 + 0.12, y1 - 0.12], 0.32, 0.78, c);
      // One piece with what it stands on: the eye is always higher, so the body comes last.
      const feet = [[y0 + 0.1, y0 + 0.35], [y1 - 0.4, y1 - 0.15]].flatMap(([a, b]) => box(l + inset, r - inset, a, b, 0, 0.31, STEEL).faces.slice(0, 4));
      pieces.push({ box: [l, r, y0, y1, 0, 0.78], faces: [...feet, ...body.faces.slice(0, 5)], bright: true });
    });
    pieces.push(box(lo, hi, f0, f1, 0.5, 0.75, DARK));
    const long = Math.hypot(hitch[0], hitch[1]);
    if (mount >= 2) {
      // Pulled: a tongue to the hitch, wheels, and a hopper where there is room for one.
      const room = long > 3 && hitch[1] > 2.8, half = Math.min((hi - lo) * 0.3, 1.5);
      pieces.push(bar([mid, room ? 2 : f1, 0.62], [hitch[0], hitch[1], 0.62], 0.18, DARK));
      if (room) {
        pieces.push(box(mid - half * 0.7, mid + half * 0.7, 0.42, 1.98, 0.62, 0.8, DARK), block([mid - half * 0.6, mid + half * 0.6, 0.6, 1.7], [mid - half, mid + half, 0.42, 1.9], 0.82, 1.75, HOPPER, { back: [[0.1, 0.9, 0.62, 0.8, ROOF]] }),
          block([mid - half, mid + half, 0.42, 1.9], [mid - half * 0.85, mid + half * 0.85, 0.6, 1.7], 1.76, 1.9, DARK),
          ...pair(s => wheel(mid + s * (half * 0.7 + 0.22), 1.2, 0.4, 0.3, 0, rolled)));
      }
    } else {
      for (const h of high) pieces.push(bar([mid + (h[0] < hitch[0] ? -0.4 : 0.4), side > 0 ? f1 : f0, 0.65], h, 0.12, STEEL));
      const [m0, m1] = span(0.17, 0.38); pieces.push(box(mid - 0.45, mid + 0.45, m0, m1, 0.76, 1.25, DARK));
    }
    return pieces;
  }

  // ---- painting ----
  // Behind first: a piece waits for all that some plane shows to be behind it.
  function sorted(pieces, eye) {
    const n = pieces.length, middle = pieces.map(p => { const b = p.box; return Math.hypot((b[0] + b[1]) / 2 - eye[0], (b[2] + b[3]) / 2 - eye[1], (b[4] + b[5]) / 2 - eye[2]); });
    const before = (a, b) => {       // a must be painted before b
      let yes = false;
      for (let i = 0; i < 3; i++) {
        const [a0, a1, b0, b1, x] = [a[i * 2], a[i * 2 + 1], b[i * 2], b[i * 2 + 1], eye[i]];
        if (a1 <= b0 + 1e-3) { if (x < a1) return false; if (x > b0) yes = true; else if (x >= a1) return false; }
        else if (b1 <= a0 + 1e-3) { if (x > a0) return false; if (x < b1) yes = true; else return false; }
      }
      return yes;
    };
    const rest = pieces.map((_, i) => i).sort((a, b) => middle[b] - middle[a]), out = [], state = new Uint8Array(n);
    const visit = i => { if (state[i]) return; state[i] = 1; for (const j of rest) if (!state[j] && before(pieces[j].box, pieces[i].box)) visit(j); out.push(pieces[i]); };
    rest.forEach(visit);
    return out;
  }
  // A place of its own on the field: from its metres to those round the camera, and back.
  function frame(e, n, heading) {
    const s = Math.sin(heading), c = Math.cos(heading), de = e - camE, dn = n - camN;
    return { put: p => [de + p[0] * c + p[1] * s, dn - p[0] * s + p[1] * c, p[2]], back: q => [(q[0] - de) * c - (q[1] - dn) * s, (q[0] - de) * s + (q[1] - dn) * c, q[2]] };
  }
  const screen = q => { const m = perspM, w = m[12] * q[0] + m[13] * q[1] + m[14] * q[2] + m[15]; return w < 1 ? null : [(m[0] * q[0] + m[1] * q[1] + m[2] * q[2] + m[3]) / w, (m[4] * q[0] + m[5] * q[1] + m[6] * q[2] + m[7]) / w]; };
  function hull(points) {
    points.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const half = list => { const h = []; for (const p of list) { while (h.length > 1 && (h[h.length - 1][0] - h[h.length - 2][0]) * (p[1] - h[h.length - 2][1]) - (h[h.length - 1][1] - h[h.length - 2][1]) * (p[0] - h[h.length - 2][0]) <= 0) h.pop(); h.push(p); } h.pop(); return h; };
    return [...half(points), ...half([...points].reverse())];
  }
  let shadow = null, colour = null;
  function shadows(canvas, groups) {
    const cmds = [];
    for (const g of groups) for (const { box: b } of g.pieces) {
      if (b[5] - b[4] < 0.15 && b[1] - b[0] < 0.4) continue;
      const at = [];
      for (const x of [b[0], b[1]]) for (const y of [b[2], b[3]]) for (const z of [b[4], b[5]]) { const q = g.frame.put([x, y, z]), s = screen([q[0] + SHADE[0] * z, q[1] + SHADE[1] * z, 0]); if (!s) return; at.push(s); }
      hull(at).forEach((s, i) => cmds.push(i ? CK.LINE_VERB : CK.MOVE_VERB, s[0], s[1])); cmds.push(CK.CLOSE_VERB);
    }
    const path = cmds.length && CK.Path.MakeFromCmds(cmds);
    if (!path) return;
    if (!shadow) { shadow = new CK.Paint(); shadow.setAntiAlias(true); shadow.setColor(CK.Color(0, 0, 0, 0.38)); }
    canvas.drawPath(path, shadow); path.delete();
  }
  function paint(canvas, groups, eye) {
    const xy = [], rgb = [], night = mapIsDay ? 1 : 0.86;
    const fan = (at, c, lit) => {
      const v = (0xff000000 | (Math.min(255, c[0] * lit) << 16) | (Math.min(255, c[1] * lit) << 8) | Math.min(255, c[2] * lit)) >>> 0;
      for (let i = 2; i < at.length; i++) { xy.push(...at[0], ...at[i - 1], ...at[i]); rgb.push(v, v, v); }
    };
    for (const g of groups) for (const piece of sorted(g.pieces, g.frame.back(eye))) for (const f of piece.faces) {
      const q = f.at.map(g.frame.put), [a, b, c] = q, d = q[q.length - 1];
      const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], v = [d[0] - a[0], d[1] - a[1], d[2] - a[2]], nn = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]], l = Math.hypot(...nn);
      if (!l || nn[0] * (eye[0] - a[0]) + nn[1] * (eye[1] - a[1]) + nn[2] * (eye[2] - a[2]) <= 0) continue;
      const light = Math.max(0, (nn[0] * LIGHT[0] + nn[1] * LIGHT[1] + nn[2] * LIGHT[2]) / l), lit = (piece.bright ? 0.78 + 0.26 * light : 0.62 + 0.48 * light) * night, at = q.map(screen);
      if (at.includes(null)) continue;
      fan(at, f.colour, lit);
      for (const m of f.on) { const on = m.at.map(p => screen(g.frame.put(p))); if (!on.includes(null)) fan(on, m.colour, m.colour === LAMP || m.colour === RED ? 1 : lit); }
    }
    if (!xy.length) return;
    if (!colour) { colour = new CK.Paint(); colour.setAntiAlias(true); }
    const mesh = CK.MakeVertices(CK.VertexMode.Triangles, xy, null, new Uint32Array(rgb), null, true);
    canvas.drawVertices(mesh, CK.BlendMode.Dst, colour); mesh.delete();
  }

  // How far each machine has gone, so that its wheels roll: the one nearest to where it was.
  let rolls = [];
  function rolled(p) {
    const now = performance.now();
    rolls = rolls.filter(r => now - r.at < 2000);
    let r = null, best = 3;
    for (const o of rolls) { const d = Math.hypot(o.e - p.e, o.n - p.n); if (d < best) { best = d; r = o; } }
    if (!r) rolls.push(r = { e: p.e, n: p.n, way: 0 });
    r.way = (r.way + (p.e - r.e) * Math.sin(p.heading) + (p.n - r.n) * Math.cos(p.heading)) % 1000;
    r.e = p.e; r.n = p.n; r.at = now;
    return r.way;
  }

  let tints = null;
  function machine(canvas, p) {
    const veh = config && config.vehicle, tw = veh && veh.trackWidth, wb = veh && veh.wheelbase;
    if (!(tw > 0.3 && wb > 0.5)) return false;
    const i = perspMInv, eye = [i[2] / i[14], i[6] / i[14], i[10] / i[14]], steer = (tick && tick.vehicleSteerAngle || 0) * Math.PI / 180, way = rolled(p);
    const own = frame(p.e, p.n, p.heading), at = own.back(eye), kind = [tractor, harvester, articulated][limit(veh.type | 0, 0, 2)];
    // Each group behind or before the next one, by the side of the plane between them on which the eye is.
    let groups = [];
    for (const g of kind(tw, wb, steer, way)) {
      const made = { pieces: g.pieces, frame: frame(p.e, p.n, p.heading + (g.turned || 0)) };
      if (g.y !== undefined && at[1] < g.y) groups.push(made); else groups.unshift(made);
    }
    const t = renderTool(), spans = scene && scene.toolSections;
    if (t && (t.e || t.n) && spans && spans.length) {
      if (!tints) { tints = SKP.sectionFill.map(f => [...f.getColor()].slice(0, 3).map(v => v * 255)); tints[-1] = tints[5]; }
      const mount = (config.tool && config.tool.type) | 0, place = frame(t.e, t.n, t.heading), local = (x, y, z) => place.back(own.put([x, y, z]));
      const end = mount === 0 ? (veh.type === 1 ? 0.95 : wb + 0.8) : veh.type === 1 ? -wb - 1 : veh.type === 2 ? -wb / 2 - 1.1 : -0.55;
      const told = tick && (tick.hitchE || tick.hitchN) ? place.back([tick.hitchE - camE, tick.hitchN - camN, 0]) : local(0, end, 0);
      const shades = (tick && tick.sections || []).map(s => tints[s] || tints[5]); shades[-1] = tints[5];
      const made = { pieces: tool(mount, spans, shades, told, [local(-tw * 0.22, end, 0.8), local(tw * 0.22, end, 0.8)], way), frame: place };
      if (at[1] < end === (mount !== 0)) groups.push(made); else groups.unshift(made);
    }
    shadows(canvas, groups);
    paint(canvas, groups, eye);
    return true;
  }

  // Trouble here never costs the map its picture: then it is drawn flat, as before.
  let given = false;
  const flat = [drawHitchSk, toolFootprintSk, vehicleSk, svennArrowSk], tram = drawTramLinesSk, shown = () => solid() && !given && config && config.vehicle && config.vehicle.trackWidth > 0.3 && config.vehicle.wheelbase > 0.5 && !!renderPose();
  const tried = (canvas, draw) => {
    const saves = canvas.getSaveCount();
    try { return draw(); } catch (e) { given = true; console.warn('solid', e); return false; }
    finally { canvas.restoreToCount(saves); }
  };
  drawTramLinesSk = canvas => { tram(canvas); if (!given) tried(canvas, () => sky(canvas)); };
  drawHitchSk = canvas => { if (!shown()) flat[0](canvas); };
  // The arrow in front lies on the field: the machine hides it, not the other way round.
  svennArrowSk = (canvas, p) => { if (!shown()) flat[3](canvas, p); };
  toolFootprintSk = canvas => { if (shown()) flat[3](canvas, renderPose()); else flat[1](canvas); };
  vehicleSk = (canvas, p) => { if (!shown() || !tried(canvas, () => machine(canvas, p))) flat[2](canvas, p); };
})();
