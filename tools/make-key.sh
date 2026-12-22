#!/bin/bash
# Make the key that signs updates. Do this once, before the first release.
#   1. bash tools/make-key.sh
#   2. gh secret set UPDATE_KEY < keys/update.key
#   3. Keep a copy of keys/update.key offline. Never commit it. An installed terminal accepts
#      updates with this key only: when it is lost, every terminal needs the USB stick once.
set -euo pipefail
cd "$(dirname "$0")/../keys"
[ ! -e update.key ] || { echo "keys/update.key is already there" >&2; exit 1; }
umask 077
openssl genpkey -algorithm ed25519 -out update.key
echo "made keys/update.key"
