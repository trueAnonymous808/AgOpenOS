# Relay

Machines that work together reach each other through a relay, as a mobile network gives them no address of
their own. It passes on encrypted messages between two terminals, keeps nothing and can read nothing.
How it is used: [docs/TOGETHER.md](../docs/TOGETHER.md).

The terminals use the address in [address.json](address.json), unless another one is entered at
*System > Work together*. An empty address means that there is no common relay yet.

## On Cloudflare

Works with the free plan. In this directory:

    npx wrangler login
    npx wrangler deploy

It prints an address `https://agopenos-relay.<name>.workers.dev`; the terminals take it as
`wss://agopenos-relay.<name>.workers.dev`. Two machines that are only connected cost nothing; the time in which they
work together counts, about 28 hours a day for all pairs together on the free plan. Beyond that no
new messages pass until the next day (UTC).

## On a server of your own

Needs Python 3.11 and a web server that adds the certificate:

    python3 relay.py --port 5190

    # Caddyfile
    relay.example.org {
        reverse_proxy 127.0.0.1:5190
    }

Address: `wss://relay.example.org`. Inside one network `ws://192.168.1.10:5190` works too (`--host 0.0.0.0`):
what is in the messages is encrypted in any case.
