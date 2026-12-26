'use strict';
/* A QR code for up to 106 letters: version 3 or 5, level L, one fixed mask. Enough to join a WiFi and to open
   a page. Gives rows of 0 and 1 without the white border. */
function qrRows(text) {
  const bytes = [...new TextEncoder().encode(text)], [N, DATA, ECC] = bytes.length < 54 ? [29, 55, 15] : [37, 108, 26];
  if (bytes.length > DATA - 2) throw new Error('too long for this QR code');
  // The letters, padded, then the check bytes (Reed-Solomon over GF(256)).
  const bits = [], put = (v, n) => { for (let i = n - 1; i >= 0; i--) bits.push(v >> i & 1); };
  put(4, 4); put(bytes.length, 8); for (const b of bytes) put(b, 8);
  put(0, 4);
  const words = [];
  for (let i = 0; i < bits.length; i += 8) words.push(parseInt(bits.slice(i, i + 8).join('').padEnd(8, '0'), 2));
  for (let pad = 0xec; words.length < DATA; pad ^= 0xec ^ 0x11) words.push(pad);
  const mul = (a, b) => { let r = 0; for (; b; b >>= 1) { if (b & 1) r ^= a; a = a << 1 ^ (a & 128 ? 0x11d : 0); } return r; };
  let gen = [1];
  for (let i = 0, root = 1; i < ECC; i++, root = mul(root, 2)) {
    const next = [...gen, 0];
    gen.forEach((g, j) => { next[j + 1] ^= mul(g, root); });
    gen = next;
  }
  const rest = [...words, ...Array(ECC).fill(0)];
  for (let i = 0; i < DATA; i++) { const f = rest[i]; if (f) gen.forEach((g, j) => { rest[i + j] ^= mul(g, f); }); }
  const all = [...words, ...rest.slice(DATA)];
  // The fixed parts. null: still free for data.
  const m = Array.from({ length: N }, () => Array(N).fill(null));
  const eye = (r0, c0) => { for (let r = -1; r < 8; r++) for (let c = -1; c < 8; c++) if (m[r0 + r] && m[r0 + r][c0 + c] !== undefined) {
    const d = Math.max(Math.abs(r - 3), Math.abs(c - 3)); m[r0 + r][c0 + c] = d === 2 || d > 3 ? 0 : 1; } };
  eye(0, 0); eye(0, N - 7); eye(N - 7, 0);
  for (let i = 8; i < N - 8; i++) m[6][i] = m[i][6] = i % 2 ? 0 : 1;
  for (let r = -2; r < 3; r++) for (let c = -2; c < 3; c++) m[N - 7 + r][N - 7 + c] = Math.max(Math.abs(r), Math.abs(c)) === 1 ? 0 : 1;
  // Level L and mask 0, with their own check bits.
  let f = 1 << 3, e = f << 10;
  for (let i = 14; i >= 10; i--) if (e >> i & 1) e ^= 0x537 << i - 10;
  f = (f << 10 | e) ^ 0x5412;
  const F = i => f >> i & 1;
  for (let i = 0; i < 6; i++) m[i][8] = F(i);
  m[7][8] = F(6); m[8][8] = F(7); m[8][7] = F(8);
  for (let i = 9; i < 15; i++) m[8][14 - i] = F(i);
  for (let i = 0; i < 8; i++) m[8][N - 1 - i] = F(i);
  for (let i = 8; i < 15; i++) m[N - 15 + i][8] = F(i);
  m[N - 8][8] = 1;
  // The data, in columns of two from the right, up and down.
  let k = 0;
  for (let right = N - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right = 5;
    for (let i = 0; i < N; i++) for (const c of [right, right - 1]) {
      const r = up ? N - 1 - i : i;
      if (m[r][c] !== null) continue;
      const bit = k < all.length * 8 ? all[k >> 3] >> 7 - (k & 7) & 1 : 0;
      m[r][c] = bit ^ ((r + c) % 2 ? 0 : 1); k++;
    }
  }
  return m;
}
function qrPicture(text) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), path = document.createElementNS(ns, 'path');
  const rows = qrRows(text);
  svg.setAttribute('viewBox', `-4 -4 ${rows.length + 8} ${rows.length + 8}`); svg.setAttribute('class', 'qr'); svg.setAttribute('shape-rendering', 'crispEdges');
  path.setAttribute('d', rows.map((row, y) => row.map((v, x) => v ? `M${x} ${y}h1v1h-1z` : '').join('')).join(''));
  svg.append(path); return svg;
}
if (typeof module !== 'undefined') module.exports = { qrRows };
