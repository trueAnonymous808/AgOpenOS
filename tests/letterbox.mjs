// The letter box for fault data (reports/worker.js) on this computer, for the trials: node letterbox.mjs <port> <owner's public key>
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';

const code = readFileSync(new URL('../reports/worker.js', import.meta.url));
const worker = (await import('data:text/javascript;base64,' + code.toString('base64'))).default;
const kept = new Map();
const REPORTS = {
  async put(name, value, options) { kept.set(name, { value: Buffer.from(value), ...options }); },
  async get(name) { return kept.get(name)?.value ?? null; },
  async delete(name) { kept.delete(name); },
  async list({ prefix, cursor }) {        // three at a time, to try the going on
    const all = [...kept.keys()].filter(k => k.startsWith(prefix)).sort(), from = Number(cursor || 0), keys = all.slice(from, from + 3);
    return { keys: keys.map(name => ({ name, metadata: kept.get(name).metadata })), list_complete: from + 3 >= all.length, cursor: String(from + 3) };
  },
};
createServer(async (q, a) => {
  const parts = []; for await (const p of q) parts.push(p);
  const body = ['GET', 'HEAD'].includes(q.method) ? undefined : Buffer.concat(parts);
  const r = await worker.fetch(new Request(`http://box${q.url}`, { method: q.method, headers: q.headers, body }), { REPORTS, OWNER: process.argv[3] });
  const out = Buffer.from(await r.arrayBuffer());
  console.log(q.method, q.url.split('?')[0], r.status, body?.length ?? 0, [...kept.values()].at(-1)?.expirationTtl ?? '');
  a.writeHead(r.status, Object.fromEntries(r.headers)); a.end(out);
}).listen(Number(process.argv[2]), '0.0.0.0', () => console.log('open'));
