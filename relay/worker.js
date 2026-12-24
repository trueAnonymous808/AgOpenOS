// The relay for machines that work together (docs/TOGETHER.md), for Cloudflare Workers.
// The same as relay.py: passes binary messages on to the others in the room, keeps nothing.
const MAX_FRAME = 64 * 1024, IN_ROOM = 4;
const PER_SECOND = 128 * 1024, BURST = 4 * 1024 * 1024, COUNT_PER_SECOND = 20, COUNT_BURST = 400;

export default {
  async fetch(request, env) {
    const m = /^\/v1\/([0-9a-f]{32})$/.exec(new URL(request.url).pathname);
    if (!m || request.headers.get('Upgrade') !== 'websocket') return new Response(null, { status: 404 });
    return env.ROOMS.get(env.ROOMS.idFromName(m[1])).fetch(request);
  },
};

export class Room {
  constructor(state) {
    this.state = state;
    this.left = new WeakMap();
    // Answered without waking the room: two machines that only wait for each other cost nothing.
    state.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  async fetch() {
    // A link that broke without a word is still listed: the one silent for longest makes place.
    const there = this.state.getWebSockets();
    if (there.length >= IN_ROOM) {
      const last = w => this.state.getWebSocketAutoResponseTimestamp(w)?.getTime() ?? w.deserializeAttachment() ?? 0;
      there.sort((a, b) => last(a) - last(b))[0].close(1001, 'replaced');
    }
    const pair = new WebSocketPair();
    this.state.acceptWebSocket(pair[1]);
    pair[1].serializeAttachment(Date.now());        // one that has just come has not said "ping" yet
    this.tell();
    return new Response(null, { status: 101, webSocket: pair[0] });
  }

  webSocketMessage(from, data) {
    if (typeof data === 'string') return;
    if (data.byteLength > MAX_FRAME || !this.allowed(from, data.byteLength)) { from.close(1008, 'too much'); return; }
    for (const w of this.state.getWebSockets()) if (w !== from) try { w.send(data); } catch { /* it is going */ }
  }

  webSocketClose(gone) { this.tell(gone); }
  webSocketError(gone) { this.tell(gone); }

  tell(gone) {
    const there = this.state.getWebSockets().filter(w => w !== gone && w.readyState === WebSocket.READY_STATE_OPEN);
    for (const w of there) try { w.send('peers ' + there.length); } catch { /* it is going */ }
  }

  allowed(w, size) {
    const now = Date.now(), l = this.left.get(w) ?? { bytes: BURST, count: COUNT_BURST, at: now };
    l.bytes = Math.min(BURST, l.bytes + (now - l.at) / 1000 * PER_SECOND) - size;
    l.count = Math.min(COUNT_BURST, l.count + (now - l.at) / 1000 * COUNT_PER_SECOND) - 1;
    l.at = now;
    this.left.set(w, l);
    return l.bytes >= 0 && l.count >= 0;
  }
}
