"""Entry point for the self-contained Composer MCP distribution."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

_REQUIRED = (
    "VERSION",
    "mcp_tools/cli.py",
    "engine/index/catalog.json",
    "engine/primitives_by_concern.yaml",
    "core/venous",
    "adapt/extend",
)


def kit_root() -> Path:
    """Return the installed kit, or this checkout for an editable install.

    An incomplete installed bundle is an error. It must never fall back to
    the current working directory and appear healthy because a checkout is
    nearby.
    """
    package = Path(__file__).resolve().parent
    bundled = package / "_kit"
    if bundled.exists():
        root = bundled
    else:
        root = package.parent
        project = root / "pyproject.toml"
        if not project.is_file():
            raise RuntimeError("Composer's installed kit is missing; reinstall hugr-composer")
        metadata = tomllib.loads(project.read_text(encoding="utf-8"))
        if metadata.get("project", {}).get("name") != "hugr-composer":
            raise RuntimeError("Composer's installed kit is missing; reinstall hugr-composer")
    missing = [name for name in _REQUIRED if not (root / name).exists()]
    if missing:
        raise RuntimeError(f"Composer kit is incomplete: {', '.join(missing)}")
    return root


def activate() -> Path:
    """Make the kit's existing absolute imports available to this process."""
    root = kit_root()
    path = str(root)
    if path in sys.path:
        sys.path.remove(path)
    sys.path.insert(0, path)
    return root


def main() -> None:
    """Run the MCP stdio server with resources from the installed kit."""
    activate()
    from mcp_tools.cli import main as run_server

    run_server()
