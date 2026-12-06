"""Regression contracts for the inventory recovered into the standalone repo."""

from __future__ import annotations

from pathlib import Path

import pytest

from engine import inventory


def _source(root: Path, relative_path: str, source: str) -> Path:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "source",
    [
        'MCP_TOOL = {"name": "example"}\n',
        'MCP_TOOL: dict[str, str] = {"name": "example"}\n',
        'MCP_TOOL_SEARCH = {"name": "search"}\n',
        'MCP_TOOL_SEARCH: dict = {"name": "search"}\n',
        'metadata = MCP_TOOL = {"name": "example"}\n',
    ],
    ids=["assignment", "annotated", "named-tool", "annotated-named-tool", "chained"],
)
def test_inventory_counts_module_metadata_declarations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    monkeypatch.setattr(inventory, "SKILL_ROOT", tmp_path)
    # Per-tool packages are real entry points, not empty package markers.
    _source(tmp_path, "adapt/extend/example/__init__.py", source)

    assert inventory.collect()["mcp_tools_total"] == 1


@pytest.mark.parametrize(
    "source",
    [
        '# MCP_TOOL = {"name": "example"}\n',
        "'''MCP_TOOL = {\"name\": \"example\"}'''\n",
        'EXAMPLE = \'MCP_TOOL = {"name": "example"}\'\n',
        'def example():\n    MCP_TOOL = {"name": "local"}\n',
        'class Example:\n    MCP_TOOL = {"name": "attribute"}\n',
        "from another_module import MCP_TOOL\n",
        "MCP_TOOL: dict[str, str]\n",
        'MCP_TOOL = "documentation, not metadata"\n',
        'MCP_TOOLBOX = {"name": "unrelated"}\n',
    ],
    ids=[
        "comment",
        "docstring",
        "string",
        "function-local",
        "class-local",
        "import",
        "annotation-only",
        "non-mapping",
        "unrelated-name",
    ],
)
def test_inventory_does_not_count_text_or_nested_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    monkeypatch.setattr(inventory, "SKILL_ROOT", tmp_path)
    _source(tmp_path, "examples/example.py", source)

    assert inventory.collect()["mcp_tools_total"] == 0


def test_inventory_counts_each_module_once_without_executing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inventory, "SKILL_ROOT", tmp_path)
    _source(
        tmp_path,
        "meta/tools.py",
        'raise AssertionError("inventory must not import tool code")\n'
        'MCP_TOOL_HOME = {"name": "home"}\n'
        'MCP_TOOL_SEARCH = {"name": "search"}\n',
    )
    _source(tmp_path, "adapt/broken.py", 'MCP_TOOL = {"name":\n')

    assert inventory.collect()["mcp_tools_total"] == 1


def test_inventory_excludes_duplicate_builds_and_unpublished_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inventory, "SKILL_ROOT", tmp_path)
    declaration = 'MCP_TOOL = {"name": "example"}\n'
    _source(tmp_path, "adapt/real_tool.py", declaration)
    for directory in (
        ".git",
        ".venv",
        "venv",
        ".tox",
        ".nox",
        "node_modules",
        "build",
        "dist",
        "adapt/__pycache__",
        "core/venous/_staging",
    ):
        _source(tmp_path, f"{directory}/duplicate.py", declaration)

    assert inventory.collect()["mcp_tools_total"] == 1


def test_inventory_uses_populated_examples_from_the_standalone_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "projects" / "hugr-composer"
    root.mkdir(parents=True)
    monkeypatch.setattr(inventory, "SKILL_ROOT", root)
    _source(root, "examples/local/app/main.py", "app = object()\n")
    (root / "examples" / "empty").mkdir()
    _source(root, "examples/_template/main.py", "template = True\n")
    _source(root, "examples/.internal/main.py", "internal = True\n")
    # The former Arsenal path must not make unrelated sibling projects count.
    _source(tmp_path, "examples/foreign_one/main.py", "foreign = True\n")
    _source(tmp_path, "examples/foreign_two/main.py", "foreign = True\n")

    result = inventory.collect()

    assert result["examples"] == 1
    assert result["examples_empty"] == 1
