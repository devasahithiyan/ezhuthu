#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build
PYSRC="$HOME/.local/share/uv/python/cpython-3.12.15-macos-aarch64-none"
mkdir -p build
cp -R "$PYSRC" build/python
/opt/homebrew/bin/uv pip install --python build/python/bin/python3 -r ../requirements.txt --break-system-packages
mkdir -p build/server
rsync -a --exclude '__pycache__' --exclude '*.pyc' ../app ../static ../data build/server/
echo "prep done"
