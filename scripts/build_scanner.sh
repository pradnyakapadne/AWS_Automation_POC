#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
base="$(cat base-image.lock)"
printf '%s' "$base" | grep -Eq '^public\.ecr\.aws/lambda/python@sha256:[0-9a-f]{64}$'
docker build --platform linux/amd64 --provenance=false --build-arg "BASE_IMAGE=$base" --tag "${1:-cloud-custodian-poc:local}" .
