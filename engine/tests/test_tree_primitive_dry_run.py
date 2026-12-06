"""A preview may never create or overwrite the caller's primitive files."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest


def _tree_contents(root: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


@pytest.mark.parametrize(
    ("domain", "namespace", "primitive"),
    [
        ("auth", "auth", "SessionStore"),
        ("data", "data", "Aggregate"),
        ("api", "api", "BatchCore"),
        ("realtime", "events", "CausalReorderBuffer"),
        ("resiliency", "resiliency", "Bulkhead"),
        ("observability", "obs", "AccessLog"),
        ("compliance", "compliance", "AuditEvent"),
    ],
)
@pytest.mark.parametrize("existing_target", [False, True], ids=["new-project", "force-overwrite"])
def test_primitive_dry_run_preserves_the_entire_output_tree(
    tmp_path: Path, domain: str, namespace: str, primitive: str, existing_target: bool
) -> None:
    router = importlib.import_module(f"mcp_tools.tree.{domain}")
    dispatch = getattr(router, f"fastapi_{domain}")
    output = tmp_path / "generated"
    if existing_target:
        target = output / "core" / "venous" / namespace / primitive
        target.mkdir(parents=True)
        (target / f"{primitive}.py").write_bytes(b"# User customization: preserve verbatim.\n")
        (target / "user-notes.txt").write_bytes(b"Untracked user notes.\n")
    before = _tree_contents(tmp_path)

    result = dispatch(
        action="primitive",
        params={
            "name": primitive,
            "output_dir": str(output),
            "dry_run": True,
            "force": existing_target,
        },
    )

    assert result["ok"] is True, result
    assert isinstance(result["elapsed_ms"], (int, float))
    assert len(result["next_steps"]) <= 5
    assert _tree_contents(tmp_path) == before, "dry_run changed files or directories"
    assert result["result"].get("files_created", []) == []
