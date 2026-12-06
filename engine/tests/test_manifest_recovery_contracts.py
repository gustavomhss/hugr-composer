"""Standalone scanner regressions beyond the committed-catalog oracle."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from engine.index import manifest


def test_scanner_keeps_flat_and_package_tools_without_importing_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "composer"
    scan_root = root / "adapt"
    package = scan_root / "extend" / "add_example"
    package.mkdir(parents=True)
    (scan_root / "flat.py").write_text(
        'raise AssertionError("scanner must not import tool code")\n'
        'MCP_TOOL = {"name": "fastapi_flat", "description": "Flat tool"}\n',
        encoding="utf-8",
    )
    (package / "__init__.py").write_text(
        'MCP_TOOL = {"name": "fastapi_package", "description": "Package tool"}\n',
        encoding="utf-8",
    )
    (scan_root / "test_emitter.py").write_text(
        'MCP_TOOL = {"name": "fastapi_test_emitter", "description": "Emit tests"}\n',
        encoding="utf-8",
    )
    (scan_root / "example.py").write_text(
        '# MCP_TOOL = {"name": "comment"}\n'
        'EXAMPLE = \'MCP_TOOL = {"name": "string"}\'\n'
        'def helper():\n    MCP_TOOL = {"name": "local"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(manifest, "SKILL_ROOT", root)
    monkeypatch.setattr(manifest, "TOOL_SCAN_ROOTS", (("adapt", scan_root),))

    tools = manifest._scan_tools()  # noqa: SLF001 - verify static parsing before model building

    assert {tool["name"]: tool["_path"] for tool in tools} == {
        "fastapi_flat": "adapt/flat.py",
        "fastapi_package": "adapt/extend/add_example/__init__.py",
        "fastapi_test_emitter": "adapt/test_emitter.py",
    }


def test_stable_catalog_hash_ignores_build_time_and_commit(tmp_path: Path) -> None:
    original = manifest.build()
    different_build = original.model_copy(
        update={"generated_at": "2099-01-01T00:00:00+00:00", "kit_commit": "abcdef0"}
    )

    first = manifest.write(original, tmp_path / "first.json")
    second = manifest.write(different_build, tmp_path / "second.json")

    assert first == second


def test_catalog_commit_comes_from_its_repository_when_cwd_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=manifest.SKILL_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    monkeypatch.chdir(tmp_path)

    assert manifest.build().kit_commit == expected


def test_staging_scan_preserves_status_and_excludes_quarantine_and_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "composer"
    venous = root / "core" / "venous"
    registry = root / "engine" / "primitives_by_concern.yaml"
    registry.parent.mkdir(parents=True)
    registry.write_text(
        "primitives:\n"
        "- name: Existing\n"
        "  namespace: api\n"
        "  concern: api\n"
        "  purpose: Already registered.\n"
        "  compose_with: []\n",
        encoding="utf-8",
    )
    for namespace, name in (
        ("api", "Alpha"),
        ("data", "Beta"),
        ("events", "Alpha"),  # Same staged name must not produce two entries.
        ("api", "Existing"),  # Registry takes precedence over staged copies.
        ("api", "helper_function"),
        ("_quarantine", "Quarantined"),
    ):
        directory = venous / "_staging" / namespace / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.py").write_text("# Fixture implementation.\n", encoding="utf-8")
        (directory / f"{name}.md").write_text(
            f"# {name}\n\n{name} fixture purpose.\n", encoding="utf-8"
        )
    empty = venous / "_staging" / "api" / "MissingImplementation"
    empty.mkdir()
    (empty / "MissingImplementation.md").write_text("Docs without code.\n", encoding="utf-8")
    monkeypatch.setattr(manifest, "SKILL_ROOT", root)
    monkeypatch.setattr(manifest, "REGISTRY_PATH", registry)
    monkeypatch.setattr(manifest, "VENOUS_ROOT", venous)

    entries = manifest._load_primitives()  # noqa: SLF001 - isolate staging from the tool catalog

    assert {(entry.name, entry.status) for entry in entries} == {
        ("Existing", "stable"),
        ("Alpha", "staged"),
        ("Beta", "staged"),
    }
    assert len(entries) == 3
    staged = {entry.name: entry for entry in entries if entry.status == "staged"}
    assert staged["Alpha"].module_path == "core/venous/_staging/api/Alpha/"
    assert staged["Beta"].module_path == "core/venous/_staging/data/Beta/"
    assert staged["Alpha"].purpose == "Alpha fixture purpose."
