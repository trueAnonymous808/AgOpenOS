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
  // The usual colours and lines of each make; drawn here from simple shapes, without anybody's sign. nose: how
  // far the bonnet falls to the front; front: the front wheel against the rear one; low: the bonnet's height.
  const make = (body, rim, roof, more = {}) => ({ body, rim, roof, nose: 0.1, low: 1, front: 0.71, stripe: null, combine: body, ...more });
  const WHITE = [232, 233, 230], BLACK = [40, 42, 46], SILVER = [176, 180, 184], YELLOW = [255, 214, 0];
  const MAKES = {
    aog: make(GREEN, RIM, ROOF),
    case: make([186, 26, 34], SILVER, [186, 26, 34], { stripe: BLACK, nose: 0.05, low: 1.04 }),
    challenger: make([240, 178, 0], SILVER, [240, 178, 0], { stripe: BLACK, nose: 0.2 }),
    claas: make([184, 200, 30], WHITE, WHITE, { stripe: [205, 36, 40], nose: 0.24 }),
    deutz: make([104, 176, 44], SILVER, BLACK, { nose: 0.3, low: 0.96 }),
    fendt: make([70, 112, 58], [184, 32, 36], [128, 136, 130], { stripe: BLACK, nose: 0.26, low: 1.03 }),
    holder: make([232, 108, 26], WHITE, WHITE, { nose: 0.12, front: 0.95 }),
    jcb: make([250, 178, 22], WHITE, BLACK, { stripe: BLACK, nose: 0.34, front: 0.93 }),
    johndeere: make([48, 118, 40], YELLOW, [48, 118, 40], { stripe: YELLOW, nose: 0.18 }),
    kubota: make([238, 92, 30], SILVER, BLACK, { stripe: BLACK, nose: 0.3, low: 0.95 }),
    massey: make([200, 26, 32], SILVER, [196, 199, 202], { stripe: [150, 154, 158], nose: 0.22 }),
    newholland: make([20, 82, 166], WHITE, WHITE, { nose: 0.32, combine: [250, 200, 20] }),
    same: make([208, 34, 38], WHITE, BLACK, { stripe: WHITE, nose: 0.28 }),
    steyr: make([204, 24, 44], WHITE, [204, 24, 44], { stripe: WHITE, nose: 0.06 }),
    ursus: make([188, 44, 40], YELLOW, WHITE, { nose: 0, low: 0.94 }),
    valtra: make([172, 26, 40], BLACK, BLACK, { stripe: SILVER, nose: 0.14, low: 1.02 }) };
  const shade = (c, k) => c.map(v => v * k);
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
    const p = [[b[0], b[2], z0], [b[1], b[2], z0], [b[1], b[3], z0], [b[0], b[3], z0], [t[0], t[2], z1], [t[1], t[2], z1], [t[1], t[3], z1 - (marks.fall || 0)], [t[0], t[3], z1 - (marks.fall || 0)]];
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
  // A bar between two points, `w` wide and `high`.
  function bar(p, q, w, colour, high = w) {
    const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, x = (q[1] - p[1]) / l * w / 2, y = -(q[0] - p[0]) / l * w / 2, h = high / 2;
    const at = [[p, -1, -1], [p, 1, -1], [q, 1, -1], [q, -1, -1], [p, -1, 1], [p, 1, 1], [q, 1, 1], [q, -1, 1]].map(([o, s, u]) => [o[0] + s * x, o[1] + s * y, o[2] + u * h]);
    const of = i => [Math.min(...at.map(a => a[i])), Math.max(...at.map(a => a[i]))];
    return { box: [...of(0), ...of(1), ...of(2)], faces: [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [4, 5, 6, 7]].map(f => ({ at: f.map(i => at[i]), colour, on: [] })) };
  }
  // A wheel on its axle at (x, y): `turned` in radians to the right, `rolled` in metres. Discs, rollers and reels are wheels too.
  function wheel(x, y, r, w, turned = 0, rolled = 0, { rim = RIM, teeth = 22, z = r, tread = [LUG, TYRE], face = TYRE } = {}) {
    const c = Math.cos(turned), s = Math.sin(turned), put = (u, v, z) => [x + u * c + v * s, y - u * s + v * c, z], h = w / 2, faces = [];
    const ring = (u, k, turn, count = teeth) => Array.from({ length: count }, (_, i) => { const a = (i / count) * 2 * Math.PI * turn + rolled / r; return put(u, Math.sin(a) * r * k, z + Math.cos(a) * r * k); });
    const out = ring(h, 1, 1), into = ring(-h, 1, 1), n = teeth;
    for (let i = 0; i < n; i++) faces.push({ at: [out[i], out[(i + 1) % n], into[(i + 1) % n], into[i]], colour: tread[i % 2], on: [] });
    for (const side of [1, -1]) faces.push({ at: ring(side * h, 1, -side), colour: face, on: rim ? [{ at: ring(side * h, 0.62, -side, 16), colour: rim }, { at: ring(side * h, 0.24, -side, 6), colour: STEEL }] : [] });
    const a = Math.abs(h * c) + Math.abs(r * s), b = Math.abs(h * s) + Math.abs(r * c);
    return { box: [x - a, x + a, y - b, y + b, z - r, z + r], faces, round: true };
  }
  const windows = [[0.07, 0.93, 0.06, 0.94, GLASS]], pair = (f, ...a) => [f(-1, ...a), f(1, ...a)];
  const cab = (x, y0, y1, z0, z1, k, roof) => [
    block([-x, x, y0, y1], [-x * 0.92, x * 0.92, y0 + 0.08 * k, y1 - 0.12 * k], z0, z1, DARK, { front: windows, back: windows, side: windows }),
    block([-x * 1.08, x * 1.08, y0 - 0.08 * k, y1 + 0.12 * k], [-x, x, y0, y1], z1, z1 + 0.2 * k, roof, { front: [[0.06, 0.2, 0.2, 0.8, LAMP], [0.8, 0.94, 0.2, 0.8, LAMP]], back: [[0.06, 0.2, 0.2, 0.8, LAMP], [0.8, 0.94, 0.2, 0.8, LAMP]] }),
    box(-x * 0.9, -x * 0.7, y0 + 0.1 * k, y0 + 0.26 * k, z1 + 0.2 * k, z1 + 0.38 * k, AMBER),
    box(-0.12 * k, 0.12 * k, (y0 + y1) / 2 - 0.12 * k, (y0 + y1) / 2 + 0.12 * k, z1 + 0.2 * k, z1 + 0.29 * k, [250, 250, 250])];
  const limit = (v, a, b) => Math.max(a, Math.min(b, v));

  // The pieces of a machine, in groups along its length: { pieces, y, turned } from front to back, each
  // turned about the machine's middle; between two of them is a plane across at y.
  function tractor(tw, wb, steer, rolled, m = MAKES.aog) {
    const k = limit(wb / 2.7, 0.6, 1.5), R = 0.93 * k, F = R * m.front, rim = { rim: m.rim }, w = limit(tw * 0.29, 0.3, 0.8), x = limit((tw - w) / 2 / 0.68, 0.6 * k, 1.3 * k), nose = wb + 0.75 * k, deck = Math.max(0.98 * k, F + 0.3 * k), top = Math.max(1.72 * k * m.low, deck + 0.6 * k), side = m.stripe ? [[0.02, 0.98, 0.02, 0.14, m.stripe]] : [];
    return [{ pieces: [
      ...pair(s => wheel(s * tw / 2, 0, R, w, 0, rolled, rim)), ...pair(s => wheel(s * tw / 2, wb, F, w * 0.8, steer, rolled, rim)),
      box(-tw / 2 + w * 0.5, tw / 2 - w * 0.5, wb - 0.1 * k, wb + 0.1 * k, F - 0.12 * k, F + 0.05 * k, STEEL),
      box(-0.27 * x, 0.27 * x, -0.55 * k, nose - 0.05 * k, F + 0.06 * k, deck, DARK),
      box(-0.33 * x, 0.33 * x, nose, nose + 0.28 * k, 0.55 * k, 1.02 * k, DARK),
      block([-0.44 * x, 0.44 * x, 0.76 * k, nose], [-0.37 * x, 0.37 * x, 0.76 * k, nose - 0.1 * k], deck + 0.01, top, m.body,
        { fall: m.nose * k, front: [[0.2, 0.8, 0.08, 0.62, DARK], [0.06, 0.34, 0.68, 0.88, LAMP], [0.66, 0.94, 0.68, 0.88, LAMP]], side: [[0.3, 0.75, 0.24, 0.62, DARK], ...side], top: [[0.44, 0.56, 0.05, 0.95, shade(m.body, 0.8)]] }),
      box(0.4 * x, 0.5 * x, 0.92 * k, 1.04 * k, top + 0.01, 2.6 * k, STEEL),
      box(-0.62 * x, 0.62 * x, -0.72 * k, 0.74 * k, deck + 0.01, 1.45 * k, m.body, { back: [[0.3, 0.7, 0.1, 0.8, DARK]] }),
      ...cab(0.68 * x, -0.74 * k, 0.74 * k, 1.46 * k, 2.6 * k, k, m.roof),
      ...pair(s => { const a = s * 0.7 * x, b = s * (tw + w) / 2, l = Math.min(a, b), r = Math.max(a, b); return block([l, r, -0.88 * R, 0.8 * R], [l, r, -0.6 * R, 0.62 * R], 2 * R + 0.03, 2 * R + 0.2 * k, m.body, { back: [s < 0 ? [0.08, 0.42, 0.2, 0.85, RED] : [0.58, 0.92, 0.2, 0.85, RED]] }); }),
    ] }];
  }
  function harvester(tw, wb, steer, rolled, m = MAKES.aog) {
    const rim = { rim: m.rim }, green = m.combine, stripe = m.stripe ? [[0.02, 0.98, 0.76, 0.88, m.stripe]] : [];
    const k = limit(wb / 3.6, 0.6, 1.4), R = 0.95 * k, r = 0.6 * k, w = limit(tw * 0.26, 0.35, 0.9), x = (tw - w) / 2 - 0.05, X = (tw + w) / 2, b = -wb - 1.3 * k;
    return [{ pieces: [
      ...pair(s => wheel(s * tw / 2, 0, R, w, 0, rolled, rim)), ...pair(s => wheel(s * tw / 2 * 0.95, -wb, r, w * 0.65, -steer, rolled, rim)),
      box(-tw / 2 + w * 0.3, tw / 2 - w * 0.3, -wb - 0.12 * k, -wb + 0.12 * k, r - 0.1 * k, r + 0.1 * k, STEEL),
      box(-x, x, -wb + r + 0.15, 0.9 * k, 0.6 * k, 1.95 * k, DARK),
      block([-0.8 * x, 0.8 * x, b, -wb + r], [-0.8 * x, 0.8 * x, b - 0.2 * k, -wb + r], 1.25 * k, 1.95 * k, DARK),
      block([-X, X, b + 0.1 * k, -0.35 * k], [-X, X, b + 0.35 * k, -0.35 * k], 1.96 * k, 3.05 * k, green,
        { back: [[0.25, 0.75, 0.15, 0.75, DARK], [0.03, 0.12, 0.15, 0.45, RED], [0.88, 0.97, 0.15, 0.45, RED]], side: [[0.08, 0.55, 0.15, 0.7, shade(green, 0.84)], ...stripe] }),
      block([-0.62 * X, 0.7 * X, -0.68 * wb, -0.5 * k], [-0.8 * X, 0.88 * X, -0.74 * wb, -0.4 * k], 3.06 * k, 3.5 * k, DARK, { top: [[0.08, 0.92, 0.08, 0.92, [222, 178, 72]]] }),
      bar([-0.93 * X, -0.5 * k, 3.25 * k], [-0.93 * X, b + 0.1 * k, 3.25 * k], 0.34 * k, green),
      box(-x, x, -0.33 * k, 1.4 * k, 1.96 * k, 2.1 * k, green),
      ...cab(Math.min(0.85 * k, X), -0.2 * k, 1.35 * k, 2.11 * k, 3.35 * k, k, m.roof),
    ] }];
  }
  function articulated(tw, wb, steer, rolled, m = MAKES.aog) {
    const rim = { rim: m.rim }, side = m.stripe ? [[0.02, 0.98, 0.02, 0.14, m.stripe]] : [];
    const k = limit(wb / 3.6, 0.6, 1.5), R = 0.95 * k, w = limit(tw * 0.27, 0.35, 0.75), a = wb / 2, x = limit((tw - w) / 2 / 0.68, 0.6 * k, 1.3 * k), nose = a + 1.75 * k;
    const wheels = y => [...pair(s => wheel(s * tw / 2, y, R, w, 0, rolled, rim)), ...pair(s => wheel(s * (tw / 2 + w * 1.12), y, R, w, 0, rolled, rim))];
    return [
      { turned: steer / 2, pieces: [...wheels(a),
        box(-0.4 * x, 0.4 * x, 0.1, nose - 0.1 * k, 0.7 * k, 1.2 * k, DARK),
        block([-0.52 * x, 0.52 * x, a - 0.05 * k, nose], [-0.45 * x, 0.45 * x, a - 0.05 * k, nose - 0.12 * k], 1.21 * k, 2.15 * k, m.body,
          { fall: m.nose * k, front: [[0.15, 0.85, 0.08, 0.62, DARK], [0.06, 0.3, 0.68, 0.88, LAMP], [0.7, 0.94, 0.68, 0.88, LAMP]], side: [[0.35, 0.8, 0.24, 0.62, DARK], ...side], top: [[0.44, 0.56, 0.05, 0.95, shade(m.body, 0.8)]] }),
        box(0.5 * x, 0.6 * x, a + 0.1 * k, a + 0.24 * k, 2.16 * k, 3 * k, STEEL),
        box(-0.66 * x, 0.66 * x, 0.12, a - 0.06 * k, 1.21 * k, 1.75 * k, m.body),
        ...cab(0.72 * x, 0.1, a - 0.08 * k, 1.76 * k, 2.95 * k, k, m.roof)] },
      { y: 0, turned: -steer / 2, pieces: [...wheels(-a),
        box(-0.4 * x, 0.4 * x, -a - 1.1 * k, -0.1, 0.7 * k, 1.2 * k, DARK),
        block([-0.62 * x, 0.62 * x, -a - 0.95 * k, -0.25 * k], [-0.55 * x, 0.55 * x, -a - 0.8 * k, -0.3 * k], 1.21 * k, 1.9 * k, m.body, { back: [[0.05, 0.2, 0.3, 0.7, RED], [0.8, 0.95, 0.3, 0.7, RED], [0.3, 0.7, 0.15, 0.85, DARK]] }),
        ...pair(s => { const l = s > 0 ? 0.68 * x : -tw / 2 - w * 1.6, r = s > 0 ? tw / 2 + w * 1.6 : -0.68 * x; return box(l, r, -a - 0.7 * R, -a + 0.7 * R, 2 * R + 0.03, 2 * R + 0.12 * k, m.body); })] }];
  }

  // The tool, held by the hitch. Whatever kind it is, each section's part has the colour of its state, at the
  // place it has on the flat map (which reaches a metre before and behind the tool's own point).
  const KINDS = ['general', 'seeder', 'planter', 'sprayer', 'plough', 'cultivator', 'disc', 'spreader', 'mower', 'header'];
  function tool(mount, spans, colours, hitch, high, rolled, kind = 'general') {
    const lo = Math.min(...spans.map(s => s.left)), hi = Math.max(...spans.map(s => s.right)), wide = hi - lo, mid = (lo + hi) / 2;
    // Written for a tool behind the machine; before it, front and back change places.
    const side = mount === 0 ? -1 : 1, span = (a, b) => side > 0 ? [a, b] : [-b, -a], pieces = [], add = (...p) => pieces.push(...p);
    const at = (x0, x1, y0, y1, z0, z1, c, marks) => box(x0, x1, ...span(y0, y1), z0, z1, c, marks);
    const bright = p => { p.bright = true; return p; };
    const parts = spans.map((s, i) => [s.left + 0.04, s.right - 0.04, colours[i] || colours[-1]]).filter(([l, r]) => r - l > 0.02);
    // Things in a row, about `each` metres apart but no more than `most` of them: [x, colour of the section there].
    const row = (each, most) => { const n = limit(Math.round(wide / each), 1, most); return Array.from({ length: n }, (_, i) => { const x = lo + (i + 0.5) * wide / n, s = parts.find(([l, r]) => x >= l - 0.05 && x <= r + 0.05); return [x, s ? s[2] : colours[-1], wide / n]; }); };
    // What stands on its feet, as one piece: the eye is always higher, so the body comes last.
    const stands = (l, r, y0, y1, z0, z1, c, slope, feet = [[0.1, 0.35], [-0.4, -0.15]]) => {
      const inset = Math.min(0.12, (r - l) / 4), [a, b] = span(y0, y1), body = block([l, r, a, b], [l + inset / 2, r - inset / 2, a + slope, b - slope], z0, z1, c);
      const under = feet.flatMap(([u, v]) => box(l + inset, r - inset, ...(u < 0 ? [b + u, b + v] : [a + u, a + v]), 0, z0 - 0.01, STEEL).faces.slice(0, 4));
      return { box: [l, r, a, b, 0, z1], faces: [...under, ...body.faces.slice(0, 5)], bright: true };
    };
    const roller = y => add(wheel(mid, side * y, 0.24, wide * 0.98, 0, rolled, { rim: null, teeth: 12, tread: [STEEL, DARK], face: DARK }));
    const long = Math.hypot(hitch[0], hitch[1]), pulled = mount >= 2, room = pulled && long > 3 && hitch[1] > 2.8, half = Math.min(wide * 0.3, 1.5);
    let frame = 0.15, height = 0.62, box0 = kind === 'general' || kind === 'seeder';      // where the frame is; whether it carries a hopper

    if (kind === 'planter') {
      // A unit for each row, with its seed box and its wheel.
      for (const [x, c, each] of row(0.75, 24)) { const w = Math.min(0.2, each * 0.34); add(bright(at(x - w, x + w, -0.42, 0.1, 0.5, 0.98, c)), at(x - w * 0.5, x + w * 0.5, -0.4, 0.05, 0.12, 0.49, DARK), wheel(x, side * -0.72, 0.24, w * 0.8, 0, rolled, { rim: null, teeth: 10 })); }
    } else if (kind === 'sprayer') {
      // A boom at the height of the crop, with its nozzles.
      frame = 0.2; height = 0.8;
      for (const [l, r, c] of parts) add(bright(at(l, r, -0.16, 0.12, 0.72, 0.92, c)));
      for (const [x] of row(1, 40)) add(at(x - 0.04, x + 0.04, -0.06, 0.02, 0.52, 0.71, DARK));
      add(at(lo * 0.94 + mid * 0.06, hi * 0.94 + mid * 0.06, -0.06, 0.02, 1.16, 1.24, STEEL), at(mid - 0.6, mid + 0.6, -0.1, 0.1, 1.25, 1.7, DARK));
      const [y0, y1] = room ? [0.62, 2.7] : [0.45, 1.2], w = room ? 0.95 : 0.8, z = room ? 0.95 : 0.8;
      if (room || !pulled) add(block([mid - w * 0.8, mid + w * 0.8, ...span(y0, y1)], [mid - w, mid + w, ...span(y0, y1)], z, z + 0.55, WHITE, { back: [[0.1, 0.9, 0.3, 0.5, [60, 130, 70]]], side: [[0.1, 0.9, 0.3, 0.5, [60, 130, 70]]] }),
        block([mid - w, mid + w, ...span(y0, y1)], [mid - w * 0.7, mid + w * 0.7, ...span(y0 + 0.1, y1 - 0.1)], z + 0.56, z + 0.95, WHITE), at(mid - 0.2, mid + 0.2, y0 + 0.3, y0 + 0.65, z + 0.96, z + 1.05, BLACK));
      if (room) add(...pair(s => wheel(mid + s * 1.2, 1.6, 0.72, 0.36, 0, rolled)), at(mid - 0.7, mid + 0.7, 0.62, 2.7, 0.7, 0.93, DARK));
    } else if (kind === 'plough') {
      // The bodies one behind the other along a slanting beam.
      const all = row(0.42, 9), n = all.length, deep = Math.min(0.62 * n, 4), y = i => 0.35 - deep * (n > 1 ? i / (n - 1) : 0);
      frame = 0.5;
      all.forEach(([x, c, each], i) => { const p = [x + each * 0.4, side * (y(i) + 0.1), 0.36], q = [x - each * 0.45, side * (y(i) - 0.42), 0.36]; add(bright(bar(p, q, 0.1, c, 0.7))); });
      add(bar([all[0][0], side * (y(0) + 0.2), 0.86], [all[n - 1][0], side * (y(n - 1) - 0.2), 0.86], 0.16, DARK), bar([mid, side * 0.62, 0.55], [all[0][0], side * (y(0) + 0.3), 0.72], 0.12, DARK), wheel(lo - 0.2, side * (y(n - 1) + 0.2), 0.32, 0.18, 0, rolled));
    } else if (kind === 'cultivator') {
      // Beams across with their tines, and a roller behind.
      for (const [l, r, c] of parts) add({ box: [l, r, ...span(-0.86, 0.02), 0.5, 0.66], bright: true, faces: [-0.05, -0.42, -0.79].flatMap(y => at(l, r, y - 0.07, y + 0.07, 0.5, 0.66, c).faces) });
      [-0.05, -0.42, -0.79].forEach((y, k) => { for (const [x, , each] of row(0.8, 14)) add(at(x + (k - 1) * each / 3 - 0.035, x + (k - 1) * each / 3 + 0.035, y - 0.05, y + 0.05, 0, 0.49, STEEL)); });
      roller(-1.2);
    } else if (kind === 'disc') {
      for (const [l, r, c] of parts) for (const y of [-0.05, -0.75]) add(bright(at(l, r, y - 0.1, y + 0.1, 0.62, 0.78, c)));
      [[-0.05, 0.3], [-0.75, -0.3]].forEach(([y, turned]) => { for (const [x] of row(0.45, 16)) add(wheel(x, side * y, 0.3, 0.05, turned, rolled, { rim: null, teeth: 14, tread: [STEEL, STEEL], face: SILVER })); });
      roller(-1.3);
    } else if (kind === 'spreader') {
      // One hopper; what it throws is far wider: the sections lie on the ground.
      height = 0.55; const [a, b] = room ? [0.5, 2.3] : [0.2, 1.1], w = room ? 1.1 : 0.9;
      for (const [l, r, c] of parts) add(bright(at(l, r, -0.9, -0.1, 0.01, 0.06, c)));
      add(...pair(s => wheel(mid + s * 0.38, side * 0.05, 0.28, 0.02, 0, rolled, { rim: null, teeth: 10, z: 0.4, tread: [STEEL, STEEL], face: STEEL })), at(mid - 0.5, mid + 0.5, a, b, 0.65, 0.82, DARK),
        block([mid - w * 0.45, mid + w * 0.45, ...span(a + 0.2, b - 0.2)], [mid - w, mid + w, ...span(a, b)], 0.83, 1.6, [226, 120, 30], { back: [[0.15, 0.85, 0.6, 0.8, WHITE]] }), at(mid - w, mid + w, a, b, 1.61, 1.68, WHITE));
      if (room) add(...pair(s => wheel(mid + s * 0.95, 1.4, 0.4, 0.3, 0, rolled)));
    } else if (kind === 'mower') {
      for (const [l, r, c] of parts) add(bright(block([l, r, ...span(-0.95, 0.12)], [l + 0.05, r - 0.05, ...span(-0.7, -0.05)], 0.12, 0.52, c)));
      add(at(mid - 0.25, mid + 0.25, -0.55, -0.15, 0.53, 0.72, DARK), wheel(lo - 0.18, side * -0.5, 0.3, 0.2, 0, rolled));
      frame = 0.16;
    } else if (kind === 'header') {
      // The cutting table of a combine, with its reel before it and the dividers at both ends.
      for (const [l, r, c] of parts) add(bright(block([l, r, ...span(-1, 0.12)], [l, r, ...span(-0.15, 0.12)], 0.08, 0.6, c)));
      add(wheel(mid, side * -0.75, 0.42, wide * 0.94, 0, rolled, { rim: null, teeth: 8, z: 1.05, tread: [YELLOW, DARK], face: DARK }), at(lo, hi, -0.1, 0.12, 0.61, 1.15, DARK),
        ...pair(s => { const x = s < 0 ? lo - 0.1 : hi + 0.1; return block([x - 0.07, x + 0.07, ...span(-1.6, 0.12)], [x - 0.04, x + 0.04, ...span(-0.6, 0.12)], 0.05, 0.85, STEEL); }));
    } else for (const [l, r, c] of parts) add(kind === 'seeder' ? stands(l, r, -0.75, 0.13, 0.3, 0.55, c, 0.08) : stands(l, r, -1, 0.13, 0.32, 0.78, c, 0.12));

    if (kind === 'seeder') {
      for (const [l, r] of parts) add(at(l, r, -1, -0.92, 0.02, 0.4, DARK));     // the harrow behind
      if (!room) { add(block([lo + wide * 0.06, hi - wide * 0.06, ...span(-0.42, 0.02)], [lo + wide * 0.03, hi - wide * 0.03, ...span(-0.6, 0.12)], 0.6, 1.2, HOPPER, { back: [[0.05, 0.95, 0.55, 0.75, WHITE]], front: [[0.05, 0.95, 0.55, 0.75, WHITE]] }), at(lo + wide * 0.03, hi - wide * 0.03, -0.6, 0.12, 1.21, 1.28, DARK)); }
    }
    const [f0, f1] = span(frame, frame + 0.25), slim = kind === 'plough' || kind === 'spreader' || kind === 'sprayer';
    if (slim) add(box(mid - 0.45, mid + 0.45, f0, f1, height - 0.12, height + 0.02, DARK)); else add(box(lo, hi, f0, f1, 0.5, 0.75, DARK));
    if (pulled) {
      // Pulled: a tongue to the hitch, and wheels and a hopper where there is room for them.
      add(bar([mid, room ? (kind === 'sprayer' ? 2.75 : kind === 'spreader' ? 2.35 : 2) : f1, 0.6], [hitch[0], hitch[1], 0.6], 0.18, DARK));
      if (room && !slim) {
        add(box(mid - half * 0.7, mid + half * 0.7, 0.42, 1.98, 0.62, 0.8, DARK), ...pair(s => wheel(mid + s * (half * 0.7 + 0.22), 1.2, 0.4, 0.3, 0, rolled)));
        if (box0) add(block([mid - half * 0.6, mid + half * 0.6, 0.6, 1.7], [mid - half, mid + half, 0.42, 1.9], 0.82, 1.75, HOPPER, { back: [[0.1, 0.9, 0.62, 0.8, ROOF]] }), block([mid - half, mid + half, 0.42, 1.9], [mid - half * 0.85, mid + half * 0.85, 0.6, 1.7], 1.76, 1.9, DARK));
      }
      if (room && kind === 'plough') add(bar([mid, 2, 0.6], [mid, f1, 0.6], 0.18, DARK));
    } else {
      for (const h of high) add(bar([mid + (h[0] < hitch[0] ? -0.4 : 0.4), side > 0 ? f1 : f0, 0.65], h, 0.12, STEEL));
      if (!slim && !(kind === 'seeder') && kind !== 'header') { const [m0, m1] = span(frame + 0.02, frame + 0.23); add(box(mid - 0.45, mid + 0.45, m0, m1, 0.76, 1.25, DARK)); }
    }
    return pieces;
  }

  // ---- which make and which kind of tool ----
  // Chosen on AgOpenOS's page for each vehicle and tool of the program, or read from the names they have.
  const WORDS = { case: /\bcase|magnum|puma\b|optum|maxxum|quadtrac|steiger/, challenger: /challenger/, claas: /claas|arion|axion|lexion|xerion/, deutz: /deutz|agrotron/, fendt: /fendt|vario/, holder: /\bholder\b/, jcb: /jcb|fastrac/,
    johndeere: /john ?deere|\bjd\b|\bdeere/, kubota: /kubota/, massey: /massey|ferguson|\bmf\b/, newholland: /new ?holland|\bnh\b/, same: /\bsame\b/, steyr: /steyr/, ursus: /ursus/, valtra: /valtra|valmet/ };
  const TOOLS = { sprayer: /spray|permetez|spritze|pulv[eé]ris|pulveriz|opryskiwacz|post[rř]ikova/, planter: /planter|szemenk|kukoric|einzelkorn|monosem|optima|tempo/, spreader: /spread|m[uű]tr[aá]gya|streuer|[eé]pandeur|rozsiewacz/, seeder: /seed|drill|vet[oő]|s[aä]e?mas|semoir|siewnik|sembrad|semin/,
    plough: /plou?gh?\b|plow|\beke|pflug|charrue|p[lł]ug|arado|aratro/, disc: /\bdis[ck]|t[aá]rcs|scheiben|disque|talerz/, cultivator: /cultiv|kultiv|grubber|chisel|g?ruber|lazit/, mower: /mow|kasza|m[aä]h|fauch|kosiark/, header: /header|v[aá]g[oó]asztal|schneidwerk/ };
  const named = (words, name) => Object.keys(words).find(k => words[k].test(String(name || '').toLowerCase().replace(/_/g, ' ')));
  let chosen = { vehicle: {}, tool: {} }, looks = ['aog', 'general'], said = '', auto = looks;
  function choose() {
    const p = typeof profiles !== 'undefined' && profiles || {}, vehicle = String(p.activeVehicle || ''), tool = String(p.activeTool || ''), type = config && config.vehicle ? config.vehicle.type | 0 : 0;
    const of = (list, key, all) => all.includes(list && Object.hasOwn(list, key) ? list[key] : '') ? list[key] : null;
    auto = [named(WORDS, vehicle) || 'aog', named(TOOLS, tool) || (type === 1 && config.tool && !(config.tool.type | 0) ? 'header' : 'general')];
    looks = [of(chosen.vehicle, vehicle, Object.keys(MAKES)) || auto[0], of(chosen.tool, tool, KINDS) || auto[1]];
    // AgOpenOS's page shows it, and gives it to the machines that work together with this one.
    const text = JSON.stringify([vehicle, tool, looks]);
    if (parent !== window && vehicle && text !== said) { said = text; menu(); parent.postMessage({ machine: { vehicle, tool, look: looks } }, 'http://localhost:5180'); }
  }
  // The choice stands under the pictures of the views, where 3D is switched on. AgOpenOS keeps it, and gives the words.
  let words = null;
  const boxes = [];
  function menu() {
    if (!words) return;
    if (!boxes.length) for (const id of ['viewmenu', 'screenalerts']) {
      const panel = document.getElementById(id); if (!panel) continue;
      const box = panel.appendChild(document.createElement('div'));
      box.style.cssText = 'display:grid;gap:4px;margin-top:12px;font-size:13px'; boxes.push(box);
    }
    const names = { vehicle: String(profiles && profiles.activeVehicle || ''), tool: String(profiles && profiles.activeTool || '') };
    for (const box of boxes) box.replaceChildren(...['vehicle', 'tool'].filter(part => names[part]).map(part => {
      const [title, list] = words[part], label = document.createElement('label'), select = document.createElement('select');
      label.textContent = title; label.title = names[part];
      select.style.cssText = 'display:block;width:100%;height:44px;margin:3px 0 4px;padding:0 6px;font-size:15px;color:var(--text);background:var(--btn, var(--win, #222630));border:1px solid var(--btn-line, #4e5260);border-radius:4px';
      select.append(new Option('Auto: ' + (list.find(([v]) => v === auto[part === 'tool' ? 1 : 0]) || ['', ''])[1], ''), ...list.map(([v, l]) => new Option(l, v)));
      select.value = chosen[part] && Object.hasOwn(chosen[part], names[part]) ? chosen[part][names[part]] : '';
      select.onkeydown = e => e.stopPropagation();     // a letter that looks for a make is no hotkey of the program
      select.onchange = () => parent.postMessage({ pick: { part, name: names[part], look: select.value } }, 'http://localhost:5180');
      label.append(select); return label;
    }));
  }
  if (parent !== window) {
    addEventListener('message', e => {
      if (e.origin !== 'http://localhost:5180' || e.source !== parent || !e.data || !e.data.machines) return;
      chosen = e.data.machines; words = e.data.words || null; choose(); menu();
    });
    parent.postMessage({ machine: null }, 'http://localhost:5180');       // tell me what is chosen
  }
  setInterval(choose, 1000);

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
    const [brand, sort] = config.look || looks;
    const own = frame(p.e, p.n, p.heading), at = own.back(eye), kind = [tractor, harvester, articulated][limit(veh.type | 0, 0, 2)];
    // Each group behind or before the next one, by the side of the plane between them on which the eye is.
    let groups = [];
    for (const g of kind(tw, wb, steer, way, MAKES[brand] || MAKES.aog)) {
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
      const made = { pieces: tool(mount, spans, shades, told, [local(-tw * 0.22, end, 0.8), local(tw * 0.22, end, 0.8)], way, KINDS.includes(sort) ? sort : 'general'), frame: place };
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
