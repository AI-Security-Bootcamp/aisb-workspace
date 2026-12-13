#!/usr/bin/env bash
# Build AISB Workspace into an installable wheel (dist/aisb_workspace-*.whl).
#
# The interface is built first, because the wheel ships it: a machine that
# installs the wheel needs neither Node nor this repository.
#
#   scripts/build.sh
#   uv tool install dist/aisb_workspace-*.whl     # on the participant's machine
set -euo pipefail
cd "$(dirname "$0")/.."

(cd ui && npm ci --no-audit --no-fund && npm run build)
rm -rf dist
uv build --wheel

echo
echo "Built: $(ls dist/*.whl)"
