// Added to AgOpenWeb's page by AgOpenOS (build/publish-app.sh): draws the machines that work together with
// this one, and their strips. Our own page around it gives both, once a second. See docs/TOGETHER.md.
(() => {
  const SYSTEM = 'http://localhost:5180', COLOURS = [[47, 139, 255], [255, 138, 31], [192, 77, 255], [0, 200, 180], [255, 92, 138], [230, 214, 40], [150, 110, 80], [160, 170, 185]];
  const CHUNK = 1500;
  if (parent === window) return;
  const kept = new Map();       // friend: { key, rows, chunks, open, live, paint … }
  let friends = [], at = 0;
  const labels = document.createElement('div');
  labels.style.cssText = 'position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:5';
  document.body.append(labels);

  addEventListener('message', e => {
    if (e.origin !== SYSTEM || e.source !== parent || !e.data || !e.data.together) return;
    friends = e.data.together; at = performance.now();
    friends.forEach((f, i) => {
      let k = kept.get(f.id);
      if (!k) kept.set(f.id, k = { rows: [], chunks: [], from: 0 });
      k.colour = COLOURS[i % COLOURS.length];
      told(k, f, at);
      const l = String(f.line || '');
      if (l !== k.lineText) { k.lineText = l; k.line = []; for (let j = 0; f.line && j < f.line.length; j += 2) k.line.push({ e: f.line[j], n: f.line[j + 1] }); k.line = extendAbLine(k.line); }
      if (!f.strips) { if (k.key) { drop(k); k.key = ''; k.rows = []; k.from = 0; } return; }
      if (k.key !== f.strips.key || f.strips.from < k.rows.length / 6) { drop(k); k.key = f.strips.key; k.rows = []; k.from = 0; }
      if (f.strips.from === k.rows.length / 6 && f.strips.rows.length) { for (const v of f.strips.rows) k.rows.push(v); k.changed = true; }
    });
    for (const [id, k] of kept) if (!friends.some(f => f.id === id)) { drop(k); kept.delete(id); }
    const seen = {};
    for (const [id, k] of kept) if (k.key) seen[id] = [k.key, k.rows.length / 6];
    parent.postMessage({ seen }, SYSTEM);
  });
  const drop = k => { for (const p of k.chunks) p.delete(); k.chunks = []; if (k.live) k.live.delete(); k.live = null; };

  // Each span as one outline: along its left edge and back along the right one.
  function outline(rows, from, to) {
    const spans = new Map(), cmds = [];
    const end = s => {
      if (s.length < 2) return;
      s.forEach((r, i) => cmds.push(i ? CK.LINE_VERB : CK.MOVE_VERB, rows[r + 2], rows[r + 3]));
      for (let i = s.length - 1; i >= 0; i--) cmds.push(CK.LINE_VERB, rows[s[i] + 4], rows[s[i] + 5]);
      cmds.push(CK.CLOSE_VERB);
    };
    // What is open at the beginning of this piece goes on from its last place.
    const last = new Map();
    for (let r = Math.max(0, from - 200) * 6; r < from * 6; r += 6) last.set(rows[r], r);
    for (let r = from * 6; r < to * 6; r += 6) {
      const id = rows[r];
      if (rows[r + 1] === 0 || !spans.has(id)) {
        if (spans.has(id)) end(spans.get(id));
        spans.set(id, rows[r + 1] === 0 || !last.has(id) ? [] : [last.get(id)]);
      }
      spans.get(id).push(r);
    }
    for (const s of spans.values()) end(s);
    return cmds.length ? CK.Path.MakeFromCmds(cmds) : null;
  }

  let fill = null, line = null;
  function strips(canvas) {
    if (!kept.size || !perspM) return;
    if (!fill) {
      fill = new CK.Paint(); fill.setStyle(CK.PaintStyle.Fill); fill.setAntiAlias(true);
      line = new CK.Paint(); line.setStyle(CK.PaintStyle.Stroke); line.setAntiAlias(true); line.setStrokeCap(CK.StrokeCap.Round);
    }
    canvas.save();
    canvas.concat(perspM);
    canvas.translate(-camE, -camN);
    for (const k of kept.values()) {
      if (k.changed) {
        k.changed = false;
        const n = k.rows.length / 6;
        for (; n - k.from > CHUNK; k.from += CHUNK) { const p = outline(k.rows, k.from, k.from + CHUNK); if (p) k.chunks.push(p); }
        if (k.live) k.live.delete();
        k.live = outline(k.rows, k.from, n);
      }
      fill.setColor(CK.Color(...k.colour, 0.55));
      for (const p of k.chunks) canvas.drawPath(p, fill);
      if (k.live) canvas.drawPath(k.live, fill);
    }
    canvas.restore();
    // The line each one follows, as wide as our own, in its colour.
    for (const k of kept.values()) if (k.m && k.line.length > 1) {
      for (const [w, c] of [[3, [0, 0, 0]], [1, k.colour]]) { line.setStrokeWidth(SKP.guidance.getStrokeWidth() * w); line.setColor(CK.Color(...c, 0.8)); strokeFixedPtsSk(canvas, k.line, false, line); }
    }
  }

  // Where a machine is now. It is told once a second: between two times it goes on as it went (turning,
  // too), and what that was wrong by is taken back softly, so it glides as our own one does.
  const turn = a => a - 2 * Math.PI * Math.round(a / (2 * Math.PI)), about = (x, y, a) => [x * Math.cos(a) + y * Math.sin(a), y * Math.cos(a) - x * Math.sin(a)];
  function goes(k, now) {
    const [e, n, heading, speed, te, tn, th, , , , , , , he, hn, mount] = k.m;
    const t = Math.max(0, Math.min((now - k.when) / 1000, 2)), by = k.yaw * t, left = Math.exp(-(now - k.since) / 300), h = heading + by / 2;
    const p = { e: e + Math.sin(h) * speed * t + k.off[0] * left, n: n + Math.cos(h) * speed * t + k.off[1] * left, heading: heading + by + k.off[2] * left };
    // What it pulls hangs on its hitch: a fixed tool turns with it, a trailed one in its own way.
    const hitch = about(he - e, hn - n, p.heading - heading), fixed = mount < 2, bend = fixed ? p.heading - heading : k.toolYaw * t + k.off[3] * left, tool = about(te - he, tn - hn, bend);
    return { ...p, hitchE: p.e + hitch[0], hitchN: p.n + hitch[1], tool: { e: p.e + hitch[0] + tool[0], n: p.n + hitch[1] + tool[1], heading: th + bend } };
  }
  function told(k, f, now) {
    if (!f.machine) { k.m = null; return; }
    const text = f.machine.join(), when = now - f.age * 1000;
    k.sections = f.sections; k.look = String(f.look || '').split(',');
    // The same message again, or a machine that stands: its age still counts.
    if (k.m && k.text === text) { k.when = when; if (!f.machine[3]) k.yaw = k.toolYaw = 0; return; }
    const was = k.m && goes(k, now), old = k.m, gap = (when - k.when) / 1000, rate = i => old && gap > 0.3 && gap < 3 ? Math.max(-1, Math.min(1, turn(f.machine[i] - old[i]) / gap)) : 0;
    [k.yaw, k.toolYaw] = [rate(2), rate(6)];
    Object.assign(k, { m: f.machine, text, when, since: now, off: [0, 0, 0, 0] });
    if (!was) return;
    const is = goes(k, now), off = [was.e - is.e, was.n - is.n, turn(was.heading - is.heading), turn(was.tool.heading - is.tool.heading)];
    if (Math.hypot(off[0], off[1]) < 10) k.off = off;
  }

  // Drawn by the program's own functions, which for that moment are given the other machine instead of
  // this one: so its kind, wheels, tool and sections look as they do on its own screen.
  let config0 = null;
  function asOwn(k, at, draw) {
    const mine = [config, tick, scene, renderPose, renderTool], [, , , , , , , , trackWidth, wheelbase, type, , steer, , , mount] = k.m;
    if (!config0) config0 = { vehicle: {}, tool: {} };
    Object.assign(config0.vehicle, { type, trackWidth, wheelbase }); config0.tool.type = mount; config0.look = k.look;
    const s = k.sections, toolSections = [], colours = [];
    for (let i = 0; i < s.length; i += 3) { toolSections.push({ left: s[i], right: s[i + 1] }); colours.push(s[i + 2]); }
    try {
      config = config0; tick = { vehicleSteerAngle: steer, hitchE: at.hitchE, hitchN: at.hitchN, sections: colours }; scene = { toolSections };
      renderPose = () => at; renderTool = () => at.tool;
      draw();
    } finally { [config, tick, scene, renderPose, renderTool] = mine; }
  }

  let faint = null;
  function machines(canvas) {
    const now = performance.now(), shown = new Set();
    // The far ones first, so that a near one stands before them.
    const deep = f => { const k = kept.get(f.id); return k && k.m ? pw(k.m[0], k.m[1]) : 0; };
    [...friends].sort((a, b) => deep(b) - deep(a)).forEach(f => {
      const k = kept.get(f.id);
      if (!k || !k.m) return;
      const p = goes(k, now), old = now - k.when > 10000, wheelbase = k.m[9], length = Math.max(wheelbase, 1) * 2 * pxPerM;
      if (pw(p.e, p.n) < 1 || pw(p.tool.e, p.tool.n) < 1) return;
      if (!faint) { faint = new CK.Paint(); faint.setAlphaf(0.4); }
      if (old) canvas.saveLayer(faint);
      const small = length < 18;
      asOwn(k, p, () => { drawHitchSk(canvas); footprint(canvas); if (!small) vehicleSk(canvas, p); });
      const [x, y] = w2s(p.e, p.n), size = 12;
      if (small) {
        // From far away the picture is too small to be seen: an arrow instead.
        const [fx, fy] = w2s(p.e + Math.sin(p.heading) * 2, p.n + Math.cos(p.heading) * 2), a = Math.atan2(fy - y, fx - x), to = (r, d) => [x + Math.cos(a + d) * r, y + Math.sin(a + d) * r];
        const path = CK.Path.MakeFromCmds([CK.MOVE_VERB, ...to(size, 0), CK.LINE_VERB, ...to(size * 0.85, 2.5), CK.LINE_VERB, ...to(size * 0.4, Math.PI), CK.LINE_VERB, ...to(size * 0.85, -2.5), CK.CLOSE_VERB]);
        if (path) {
          fill.setColor(CK.Color(...k.colour, 1)); canvas.drawPath(path, fill);
          line.setStrokeWidth(1.5); line.setColor(CK.Color(0, 0, 0, 1)); canvas.drawPath(path, line); path.delete();
        }
      }
      if (old) canvas.restore();
      const l = label(f.id); shown.add(f.id);
      if (l.textContent !== f.name) l.textContent = f.name;
      l.style.borderColor = `rgb(${k.colour})`;
      // Under the machine on the flat map, over its roof where it has body.
      const m = perspM, de = p.e - camE, dn = p.n - camN, z = 4.2, roof = (m[4] * de + m[5] * dn + m[6] * z + m[7]) / (m[12] * de + m[13] * dn + m[14] * z + m[15]);
      const under = pitch > 0.15 ? Math.min(roof, y - size) - 36 : y + Math.max(size, length * 0.6) + 6;
      l.style.transform = `translate(${x}px,${under}px) translateX(-50%)`; l.style.opacity = old ? 0.5 : 1;
    });
    for (const l of labels.children) l.hidden = !shown.has(l.dataset.id);
  }
  function label(id) {
    for (const l of labels.children) if (l.dataset.id === id) return l;
    const l = document.createElement('div'); l.dataset.id = id; l.dir = 'auto';
    l.style.cssText = 'position:absolute;left:0;top:0;padding:2px 8px;border:2px solid;border-radius:6px;background:rgba(10,14,20,.8);color:#fff;font:600 15px sans-serif;white-space:nowrap';
    labels.append(l); return l;
  }

  // The strips under the lines, the machines over them. Trouble here never costs the map its picture.
  const after = (draw, then) => canvas => {
    draw(canvas);
    const saves = canvas.getSaveCount();
    try { then(canvas); } catch (e) { console.warn('together', e); }
    finally { canvas.restoreToCount(saves); }
  };
  // Make and tool as the program draws them here, for the machines that see this one.
  let look = '';
  setInterval(() => { const now = Machines.looks().join(); if (config && now !== look) parent.postMessage({ look: look = now }, SYSTEM); }, 1000);
  const footprint = toolFootprintSk;
  drawCoverageEdgeSk = after(drawCoverageEdgeSk, strips);
  toolFootprintSk = after(toolFootprintSk, machines);
})();
