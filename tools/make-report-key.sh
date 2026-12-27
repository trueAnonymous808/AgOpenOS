#!/bin/sh
# The key pair for fault data (docs/REPORTS.md). The private half opens the letters and stays on the computer of whoever reads
# them: keys/report.key, which git ignores. The public half seals them and belongs into the repository.
set -eu
cd "$(dirname "$0")/.."
[ ! -e keys/report.key ] || { echo "keys/report.key is there already: nothing done" >&2; exit 1; }
(umask 077; openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out keys/report.key 2>/dev/null)
MSYS_NO_PATHCONV=1 openssl req -x509 -new -key keys/report.key -days 36500 -subj "/CN=AgOpenOS fault data" -out rootfs/usr/share/aow/report.crt
owner=$(openssl pkey -in keys/report.key -pubout -outform DER | openssl base64 -A)
sed -i "s|^OWNER = .*|OWNER = \"$owner\"|" reports/wrangler.toml
echo "made: keys/report.key (keep a copy, show it to nobody), rootfs/usr/share/aow/report.crt, OWNER in reports/wrangler.toml"
