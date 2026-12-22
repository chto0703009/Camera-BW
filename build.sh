#!/bin/zsh
set -eu
cd "$(dirname "$0")"
exec ./build_dmg.sh --app-only
