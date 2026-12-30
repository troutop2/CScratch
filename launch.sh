#!/bin/sh
set -e
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Setting up CScratch's Python environment..."
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'from PIL import Image' >/dev/null 2>&1; then
    echo "Installing Pillow for CScratch..."
    .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python cscratch.py
