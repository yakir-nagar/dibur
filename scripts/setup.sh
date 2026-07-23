#!/bin/bash
# One-time setup: creates .venv (Python 3.13, --copies so Homebrew upgrades
# don't break it) and installs all dependencies. pywhispercpp is compiled from
# source here so it gets Metal support (PyPI wheels are CPU-only).
set -euo pipefail
cd "$(dirname "$0")/.."

# Xcode Command Line Tools are required (clang for the launcher stub and the
# whisper.cpp build).
if ! xcode-select -p >/dev/null 2>&1; then
    echo "Xcode Command Line Tools missing. Run: xcode-select --install" >&2
    exit 1
fi

# Any of these Python versions works (all dependencies have builds for them).
PY=""
for candidate in python3.13 python3.12 python3.14; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PY="$candidate"
        break
    fi
done
if [ -z "$PY" ]; then
    echo "No suitable Python found. Install one with: brew install python@3.13" >&2
    exit 1
fi
echo "Using $PY"

if [ ! -d .venv ]; then
    "$PY" -m venv --copies .venv
fi

.venv/bin/pip install --upgrade pip

# pywhispercpp is compiled from source (Metal). Two macOS build traps, both hit
# and solved during initial setup:
#  1. CMake's FindPython grabs the newest system Python (3.14) instead of the
#     venv one -> extension tagged cpython-314 that 3.13 can't import. Fixed by
#     pointing CMake at the venv interpreter explicitly.
#  2. The extension's LC_RPATH points at the temp build dir, so the bundled
#     libggml*/libwhisper dylibs (installed next to it) aren't found. Fixed by
#     baking an @loader_path rpath at build time.
VENV_PY="$PWD/.venv/bin/python"
export CMAKE_ARGS="-DPython_EXECUTABLE=$VENV_PY -DPython3_EXECUTABLE=$VENV_PY -DPYBIND11_FINDPYTHON=ON -DCMAKE_INSTALL_RPATH=@loader_path -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON"
.venv/bin/pip install -r requirements.txt

# Safety net for trap 2 on already-built extensions (idempotent; ignores
# "duplicate rpath" errors).
EXT=$(ls .venv/lib/python3.*/site-packages/_pywhispercpp.cpython-*-darwin.so 2>/dev/null | head -1)
if [ -n "$EXT" ]; then
    install_name_tool -add_rpath @loader_path "$EXT" 2>/dev/null || true
fi

.venv/bin/python -c "from pywhispercpp.model import Model; print('pywhispercpp import OK')"

# Generate the chime assets locally (no downloads).
if [ ! -f app/assets/start.wav ]; then
    .venv/bin/python scripts/make_sounds.py
fi

echo
echo "Setup done. Next: scripts/download_model.sh, then check_setup.py"
