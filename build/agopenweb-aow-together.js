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
    if (!fill) { fill = new CK.Paint(); fill.setStyle(CK.PaintStyle.Fill); fill.setAntiAlias(true); }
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
  }

  function machines(canvas) {
    const now = performance.now(), shown = new Set();
    friends.forEach(f => {
      const m = f.machine, k = kept.get(f.id);
      if (!m || !k) return;
      let [e, n, heading, speed, te, tn, th, width, track, base, , on] = m;
      // Between two messages it goes on as it went, for a moment.
      const age = f.age + (now - at) / 1000, go = Math.min(age, 2) * speed, old = age > 10;
      e += Math.sin(heading) * go; n += Math.cos(heading) * go; te += Math.sin(th) * go; tn += Math.cos(th) * go;
      if (pw(e, n) < 1 || pw(te, tn) < 1) return;
      if (!line) { line = new CK.Paint(); line.setStyle(CK.PaintStyle.Stroke); line.setAntiAlias(true); line.setStrokeCap(CK.StrokeCap.Round); }
      const [x0, y0] = w2s(te - Math.cos(th) * width / 2, tn + Math.sin(th) * width / 2), [x1, y1] = w2s(te + Math.cos(th) * width / 2, tn - Math.sin(th) * width / 2);
      for (const [w, c] of [[8, [0, 0, 0]], [5, on ? k.colour : [150, 150, 150]]]) { line.setStrokeWidth(w); line.setColor(CK.Color(...c, old ? 0.4 : 1)); canvas.drawLine(x0, y0, x1, y1, line); }
      // An arrow, at least as large as a finger can point at.
      const size = Math.max(14, Math.max(track, base) * pxPerM * 0.8), [x, y] = w2s(e, n), [fx, fy] = w2s(e + Math.sin(heading) * 2, n + Math.cos(heading) * 2);
      const a = Math.atan2(fy - y, fx - x), at2 = (r, d) => [x + Math.cos(a + d) * r, y + Math.sin(a + d) * r];
      const path = CK.Path.MakeFromCmds([CK.MOVE_VERB, ...at2(size, 0), CK.LINE_VERB, ...at2(size * 0.85, 2.5), CK.LINE_VERB, ...at2(size * 0.4, Math.PI), CK.LINE_VERB, ...at2(size * 0.85, -2.5), CK.CLOSE_VERB]);
      if (path) {
        fill.setColor(CK.Color(...k.colour, old ? 0.4 : 1)); canvas.drawPath(path, fill);
        line.setStrokeWidth(2); line.setColor(CK.Color(0, 0, 0, old ? 0.4 : 1)); canvas.drawPath(path, line); path.delete();
      }
      const l = label(f.id); shown.add(f.id);
      if (l.textContent !== f.name) l.textContent = f.name;
      l.style.transform = `translate(${x}px,${y + size + 4}px) translateX(-50%)`; l.style.opacity = old ? 0.5 : 1;
    });
    for (const l of labels.children) l.hidden = !shown.has(l.dataset.id);
  }
  function label(id) {
    for (const l of labels.children) if (l.dataset.id === id) return l;
    const l = document.createElement('div'); l.dataset.id = id; l.dir = 'auto';
    l.style.cssText = 'position:absolute;left:0;top:0;padding:2px 8px;border-radius:6px;background:rgba(10,14,20,.8);color:#fff;font:600 15px sans-serif;white-space:nowrap';
    labels.append(l); return l;
  }

  // The strips under the lines, the machines over them. Trouble here never costs the map its picture.
  const after = (draw, then) => canvas => {
    draw(canvas);
    const saves = canvas.getSaveCount();
    try { then(canvas); } catch (e) { console.warn('together', e); }
    finally { canvas.restoreToCount(saves); }
  };
  drawCoverageEdgeSk = after(drawCoverageEdgeSk, strips);
  toolFootprintSk = after(toolFootprintSk, machines);
})();
