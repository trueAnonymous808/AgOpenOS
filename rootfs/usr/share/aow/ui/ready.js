'use strict';
/* "Before work": judges what the program and the machine tell. Nothing here touches the page, so
   tests/test_unit.py can run it. A row: [name, level, text, values, page that helps]. */
function readyRows(p, s, net) {
  const rows = [], steady = s.app && p;
  const num = v => Number.isFinite(v) ? v : 0;
  if (!s.app) rows.push(['tab-program', 'bad', 'starting', {}, 'program']);
  if (steady) {
    // 4 is RTK fixed, the only one that is exact to the centimetre.
    if (p.sim) rows.push(['cc-gps', 'bad', 'rd-sim', {}, 'program']);
    else if (p.lost || !num(p.fix)) rows.push(['cc-gps', 'bad', 'rd-none', {}, 'wired']);
    else rows.push(['cc-gps', p.fix === 4 ? 'good' : 'warn', '', { text: String(p.text) + ' · ' + num(p.sats) + ' sat' }, 'program']);
    if (p.ntrip) rows.push(['rd-ntrip', p.data ? 'good' : 'bad', p.data ? 'net-ok' : 'rd-ntrip-none', {}, net === false ? 'wifi' : 'program']);
    const all = ['steer', 'machine', 'imu'].filter(k => p.modules && p.modules[k] !== undefined), silent = all.filter(k => !p.modules[k]);
    if (all.length) rows.push(['rd-modules', silent.length ? 'bad' : 'good', silent.length ? 'rd-silent' : 'net-ok', { names: silent.map(k => 'cc-' + k) }, 'wired']);
  }
  if (net !== undefined) rows.push(['net-title', net ? 'good' : 'warn', net ? 'net-ok' : 'net-none', {}, 'wifi']);
  const b = s.battery;
  if (b) rows.push(['rd-power', b.charging ? 'good' : b.percent < 20 ? 'bad' : 'warn', b.charging ? 'rd-plugged' : 'rd-battery', { percent: b.percent }, 'power']);
  const full = s.warn.includes('full');
  if (full) rows.push(['ma-disk', 'bad', 'warn-full', {}, 'fields']);
  if (s.warn.includes('hot')) rows.push(['ma-temp', 'bad', 'warn-hot', {}, 'service']);
  return { rows, ready: !!steady && net !== undefined && rows.every(r => r[1] === 'good') };
}
/* Which links work, for the log of what went wrong. Empty when nobody can say. */
function linksOf(p) {
  if (!p || p.sim) return {};
  const gps = !p.lost && p.fix > 0, out = { gps };
  if (gps) out.rtk = p.fix === 4;
  if (p.ntrip) out.ntrip = !!p.data;
  for (const k of ['steer', 'machine', 'imu']) if (p.modules && p.modules[k] !== undefined) out[k] = !!p.modules[k];
  return out;
}
if (typeof module !== 'undefined') module.exports = { readyRows, linksOf };
