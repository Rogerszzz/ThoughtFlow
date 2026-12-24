#!/bin/sh
set -eu
cd "$(dirname "$0")/."
if [ "${1:-}" = "--local" ]; then
  shift
elif [ "$#" -eq 0 ] && [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/thoughtflow-02/instance.json" ]; then
  exec "${PYTHON:-python3}" scripts/manage.py start
fi
exec "${PYTHON:-python3}" scripts/start.py "$@"
