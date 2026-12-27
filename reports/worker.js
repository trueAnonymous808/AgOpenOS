// The letter box for fault data (docs/REPORTS.md), for Cloudflare Workers with one KV namespace.
// Anybody may put a sealed letter in. Only who has the key of the letter box can list, take and remove them;
// what is in them can be read with that key only, so this program and its owner's account can not.
const MOST = 3 * 1024 * 1024, KEEP = 30 * 86400, A_DAY = 300, SKEW = 300;

const say = (status, body = null) => new Response(body === null ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });
const bytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
const letter = /^r\/[0-9]{4}-[0-9]{2}-[0-9]{2}\/[0-9a-f]{16}-[0-9a-f]{16}$/;

// The owner signs "<method> <path and query> <unix time>" with the private key that also opens the letters.
async function owner(request, url, env) {
  const time = request.headers.get('X-Time') || '', sign = request.headers.get('X-Sign') || '';
  if (!/^[0-9]{10}$/.test(time) || Math.abs(Date.now() / 1000 - Number(time)) > SKEW || !/^[A-Za-z0-9+/=]{100,1000}$/.test(sign)) return false;
  try {
    const key = await crypto.subtle.importKey('spki', bytes(env.OWNER), { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']);
    return await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, bytes(sign), new TextEncoder().encode(`${request.method} ${url.pathname}${url.search} ${time}`));
  } catch { return false; }
}

async function put(request, env) {
  const id = request.headers.get('X-Machine') || '', size = Number(request.headers.get('Content-Length'));
  if (!/^[0-9a-f]{16}$/.test(id)) return say(400);
  if (!(size > 0 && size <= MOST)) return say(size > MOST ? 413 : 411);
  const day = new Date().toISOString().slice(0, 10);
  // One a day from each machine, and not more in a day than the free plan carries.
  const today = await env.REPORTS.list({ prefix: `r/${day}/` });
  if (today.keys.length >= A_DAY || today.keys.some(k => k.name.startsWith(`r/${day}/${id}`))) return say(429);
  const body = await request.arrayBuffer();
  if (body.byteLength !== size || new Uint8Array(body)[0] !== 0x30) return say(400);      // sealed letters begin so
  const mark = [...crypto.getRandomValues(new Uint8Array(8))].map(b => b.toString(16).padStart(2, '0')).join('');
  await env.REPORTS.put(`r/${day}/${id}-${mark}`, body, { expirationTtl: KEEP, metadata: { size } });
  return say(201, {});
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url), name = url.searchParams.get('name') || '';
    if (url.pathname !== '/v1/reports') return say(404);
    try {
      if (request.method === 'POST') return await put(request, env);
      if (!['GET', 'DELETE'].includes(request.method)) return say(405);
      if (!await owner(request, url, env)) return say(403);
      if (!name && request.method === 'GET') {
        const found = await env.REPORTS.list({ prefix: 'r/', cursor: url.searchParams.get('cursor') || undefined });
        return say(200, { reports: found.keys.map(k => ({ name: k.name, size: k.metadata?.size })), cursor: found.list_complete ? '' : found.cursor });
      }
      if (!letter.test(name)) return say(400);
      if (request.method === 'DELETE') { await env.REPORTS.delete(name); return say(204); }
      const got = await env.REPORTS.get(name, 'arrayBuffer');
      return got ? new Response(got, { headers: { 'Content-Type': 'application/octet-stream', 'Cache-Control': 'no-store' } }) : say(404);
    } catch (e) {
      console.log(String(e));
      return say(503);        // the day's share is used up, mostly: the machine tries again tomorrow
    }
  },
};
