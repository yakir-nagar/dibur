#!/bin/bash
# Download the ivrit.ai Whisper GGML model (~1.6GB) with resume support and
# verify its sha256 (value taken from the HuggingFace LFS metadata).
set -euo pipefail
cd "$(dirname "$0")/.."

URL="https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ggml/resolve/main/ggml-model.bin"
SHA="c8090411113357097bfafc2b8e228ec1639fa7f5fe4ecb5d054ac0ccef8641b1"
DEST="models/ggml-model.bin"

mkdir -p models

if [ -f "$DEST" ] && echo "$SHA  $DEST" | shasum -a 256 -c - >/dev/null 2>&1; then
    echo "Model already downloaded and verified."
    exit 0
fi

curl -L -C - --fail -o "$DEST" "$URL"

echo "Verifying sha256..."
echo "$SHA  $DEST" | shasum -a 256 -c -
echo "Model ready: $DEST"
