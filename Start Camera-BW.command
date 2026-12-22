#!/bin/zsh
set -eu
cd "$(dirname "$0")"
unset PYTHONHOME PYTHONPATH
if [[ ! -x .venv/bin/python ]]; then
    ./setup.sh ensure
fi
exec .venv/bin/python -s main.py "$@"
