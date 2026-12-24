#!/bin/sh
# Local stdio target for a NEW, private Secure MCP Tunnel profile.
# Keep this script in examples/ under the checkout or point here from a wrapper.
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec python3 -I "$base/scripts/mcp_bridge.py" --port 17839 \
  --token-file "$HOME/.config/thoughtflow-02/tunnel.token"
