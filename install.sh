#!/usr/bin/env bash
# Install the current Composer checkout into an isolated environment.
# Usage: bash install.sh
#        INSTALL_DIR=/absolute/path/to/venv bash install.sh
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
INSTALL_DIR="${INSTALL_DIR:-${SOURCE_DIR}/.venv}"

command -v python3 >/dev/null 2>&1 || { echo "Python 3.11+ is required" >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11+ is required")'
[ -f "${SOURCE_DIR}/pyproject.toml" ] || { echo "Run install.sh from a Composer checkout" >&2; exit 1; }

if [ -e "${INSTALL_DIR}" ] && [ ! -f "${INSTALL_DIR}/pyvenv.cfg" ]; then
  echo "INSTALL_DIR exists and is not a virtual environment: ${INSTALL_DIR}" >&2
  exit 1
fi
if [ ! -f "${INSTALL_DIR}/pyvenv.cfg" ]; then
  python3 -m venv "${INSTALL_DIR}"
fi
INSTALL_DIR="$(cd -- "${INSTALL_DIR}" && pwd -P)"
"${INSTALL_DIR}/bin/python" -m pip install --upgrade pip
"${INSTALL_DIR}/bin/python" -m pip install "${SOURCE_DIR}"
"${INSTALL_DIR}/bin/python" -m pip check
"${INSTALL_DIR}/bin/python" -I -c 'from hugr_composer import kit_root; kit_root()'

"${INSTALL_DIR}/bin/python" - "${INSTALL_DIR}/bin/hugr-composer" <<'PY'
import json
import sys

print("\nHuGR Composer installed. Add this server to your MCP client:")
print(json.dumps({"mcpServers": {"hugr-composer": {"command": sys.argv[1], "args": []}}}, indent=2))
print("\nRestart the client and call fastapi_meta_home to discover the kit.")
PY
