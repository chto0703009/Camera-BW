#!/bin/zsh
set -eu
cd "$(dirname "$0")"
PY=${UNIVERSAL_PYTHON:-/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13}
for cpu in arm64 x86_64; do /usr/bin/lipo -archs "$PY" | grep -qw "$cpu"; done
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
"$PY" -m venv tmp/universal/env
tmp/universal/env/bin/python universal_build.py
if [[ "${1:-}" != "--app-only" ]]; then
    tmp/universal/env/bin/python package_dmg.py
fi
