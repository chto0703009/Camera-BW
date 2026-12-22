#!/bin/zsh
set -eu
cd "$(dirname "$0")"
unset PYTHONHOME PYTHONPATH
PY=${CAMERA_BW_PYTHON:-/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13}
if [[ ! -x "$PY" ]]; then
    echo 'Set CAMERA_BW_PYTHON to the path to Python 3.13.6.' >&2
    exit 1
fi
exec "$PY" -I tools/manage_python_environment.py "${@:-ensure}"
