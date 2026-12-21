#!/bin/sh
set -eu
exec python3 -Es "$(dirname "$0")/ubuntu.py" rollback "$@"
