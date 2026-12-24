# Working one field with several machines

Terminals that know each other show where the others are and what they have already worked, and
switch their sections off there. It goes over the internet, for everybody, without an account.

## What the driver does

1. **Once for each pair of machines:** System > Work together. One terminal shows a code, the other
   one types it. From then on both know each other by name, until one of them forgets the other.
2. Both open the field and a job. A terminal that has no such field gets it from the other with one press.
3. One presses *Work together* at the other's name. Both take part then, as they trust each other.

## Rules

- **Another machine never steers this one.** What comes in can only mark ground as worked. That
  switches sections off there; it can be switched off (then the strips are only drawn).
- **No link, no change:** guidance and sections go on. What was missed is sent when the link is back,
  also after a restart.
- **Nothing is sent until it is switched on**, and then only to machines on the list.
- Everything is encrypted between the two terminals. The relay sees neither names nor places.
- The guidance program's source stays unmodified in its repository: this is added when the image is built.

## Parts

| Part | Where | What |
|---|---|---|
| `together/*.cs` | compiled into AgOpenWeb by `build/publish-app.sh` | records the own strips, paints those of others, keeps the friends, talks to them |
| `/run/agopenweb/together.sock` | group `agopenweb` | one JSON line in, one out; only our own page's service uses it |
| `rootfs/usr/lib/aow/server.py` | `/api/together` | passes the page's requests on |
| `build/agopenweb-aow-together.js` | in AgOpenWeb's page | draws the machines and strips it is given by our page |
| `build/agopenweb-aow-solid.js` | in AgOpenWeb's page | draws the machines, this one and the others, with body in the tilted view |
| `relay/relay.py`, `relay/worker.js` | a server, or Cloudflare | passes messages on, stores nothing |

`SharedCoverage` takes the place of `CoverageMapService` in the program's service list (one line, checked
at build time). Strips of others are painted into the same layer, so section control needs no change; they
do not count into the own worked area.

## Link

Each pair has its own room at the relay: `GET /v1/<32 hex>`, a WebSocket. Binary messages of up to 64 KiB
go to the others in the room; `ping` is answered with `pong`; `peers N` tells how many are there.

- **Pairing.** The code has 12 characters (60 bits), is valid for ten minutes and for one pair. Room and
  key come from it by PBKDF2. Under that key both send a P-256 key made for the occasion; the lasting key comes
  from both (ECDH and HKDF), so somebody who recorded the pairing and learns the code later has nothing.
- **Messages.** AES-256-GCM, a key for each direction from the pair's key. Each start of a link has a random
  number; a message carries the receiver's one and a counter, so an old message is refused.
- **Strips.** Each terminal keeps a log of the strips of its job: `span, start or go on, left x y, right x y`
  in centimetres. A point is written every second, or when the tool has turned 1.5 degrees. The receiver says how
  many it has, the sender goes on from there.
- **Machine.** Once a second: place, speed, kind and size, angle of the wheels, hitch, tool, and each section with
  its colour. The page hands that to AgOpenWeb's own drawing functions, so another machine looks as it does on
  its own screen; between two messages it is moved on as it went. From far away an arrow takes its place.
  The line it follows is sent when it is another one, at most every three seconds.
- **Fields with their own origin** at each terminal are converted, so they need not be copies of each other.

## Relay

The address is in `relay/address.json` of this repository, so it can move without an update of the
terminals. A farm can run its own (`relay/README.md`) and enter its address.

## Considered instead

- *Directly between the terminals*: mobile networks give no address that can be reached.
- *A public MQTT broker*: no promise that it stays, and none meant for work.
- *Sending the picture of the worked area*: far more data, and nobody can tell whose work it is.
- *One shared code for a group*: a machine that is sold would need a new code for all others.

Later: the same without internet on one WiFi, and a plan of who drives which row.
