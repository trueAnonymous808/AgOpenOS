#!/bin/bash
# Build in a container (Linux, or Docker Desktop on Windows). Same arguments as build.sh, with
# paths inside this repository, for example: build/in-docker.sh --app out/app
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -t agopenos-build build
docker run --rm --privileged -v "$PWD:/src" -w /src agopenos-build \
	bash -c 'git config --global --add safe.directory /src; exec bash build/build.sh "$@"' build "$@"
