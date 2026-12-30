#!/bin/sh
set -e
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3.10 or newer is required to run CScratch."
    exit 1
fi
if [ -x .venv/bin/python ]; then
    exec .venv/bin/python dependency_resolver.py
fi
exec python3 dependency_resolver.py
