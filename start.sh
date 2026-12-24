#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case "${1:-}" in
  --local) shift ;;
  --config-dir|--config-dir=*)
    exec "${PYTHON:-python3}" "$base"/scripts/manage.py start "$@" ;;
  '')
    exec "${PYTHON:-python3}" "$base"/scripts/manage.py start --auto ;;
esac
exec "${PYTHON:-python3}" "$base"/scripts/start.py "$@"
