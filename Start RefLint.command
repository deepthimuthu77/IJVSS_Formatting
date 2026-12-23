#!/bin/sh
cd "$(dirname "$0")" || exit 1
for python in .venv/bin/python python3.11 python3; do
    if command -v "$python" >/dev/null 2>&1; then
        "$python" start.py "$@" && exit 0
        break
    fi
done
if ! command -v "$python" >/dev/null 2>&1; then
    echo 'Install Python 3.11 or newer with venv. Follow the setup steps in README.md.'
fi
if [ -t 0 ]; then
    printf 'Press Enter to close.'
    read -r reply
fi
exit 1
