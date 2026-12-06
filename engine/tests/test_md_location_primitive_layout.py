"""Markdown hygiene recognizes migrated specs without allowing package notes."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def md_check():
    spec = importlib.util.spec_from_file_location(
        "md_location_layout_test", REPO_ROOT / "scripts/checks/md_location.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_primitive(root: Path, relative: str) -> Path:
    document = root / relative
    document.parent.mkdir(parents=True)
    document.write_text(f"# {document.stem}\n\nPrimitive invariants.\n", encoding="utf-8")
    (document.parent / f"{document.parent.name}.py").write_text(
        f"class {document.stem}:\n    pass\n", encoding="utf-8"
    )
    document.with_suffix(".contract.json").write_text(
        json.dumps({"name": document.stem, "namespace": document.parts[-3]}), encoding="utf-8"
    )
    return document


@pytest.mark.parametrize(
    "relative",
    [
        "primitives/api/git_hub_verifier/GitHubVerifier.md",
        "primitives/api/deprecation_middleware/DeprecationMiddleware.md",
        "primitives/resiliency/worker_factory/WorkerFactory.md",
    ],
)
def test_colocated_migrated_primitive_spec_is_allowed(md_check, tmp_path, relative):
    make_primitive(tmp_path, relative)
    assert md_check._is_violation(relative, repo_root=tmp_path) is False  # noqa: SLF001


@pytest.mark.parametrize(
    "relative",
    [
        "engine/api/git_hub_verifier/GitHubVerifier.md",
        "primitives/api/nested/git_hub_verifier/GitHubVerifier.md",
        "primitives/api/another_module/GitHubVerifier.md",
        "primitives/api/claude/CLAUDE.md",
        "primitives/api/changelog/CHANGELOG.md",
        "primitives/api/licenses/LICENSES.md",
    ],
)
def test_matching_contract_does_not_exempt_an_unrelated_location(md_check, tmp_path, relative):
    make_primitive(tmp_path, relative)
    assert md_check._is_violation(relative, repo_root=tmp_path) is True  # noqa: SLF001


@pytest.mark.parametrize("missing", ["implementation", "contract"])
def test_spec_requires_both_adjacent_code_and_contract(md_check, tmp_path, missing):
    relative = "primitives/api/git_hub_verifier/GitHubVerifier.md"
    document = make_primitive(tmp_path, relative)
    if missing == "implementation":
        (document.parent / "git_hub_verifier.py").unlink()
    else:
        document.with_suffix(".contract.json").unlink()
    assert md_check._is_violation(relative, repo_root=tmp_path) is True  # noqa: SLF001


@pytest.mark.parametrize(
    "content",
    [
        '{"name": "AnotherPrimitive", "namespace": "api"}',
        '{"name": "GitHubVerifier", "namespace": "data"}',
        "not JSON",
        "[]",
    ],
)
def test_contract_must_identify_this_primitive(md_check, tmp_path, content):
    relative = "primitives/api/git_hub_verifier/GitHubVerifier.md"
    document = make_primitive(tmp_path, relative)
    document.with_suffix(".contract.json").write_text(content, encoding="utf-8")
    assert md_check._is_violation(relative, repo_root=tmp_path) is True  # noqa: SLF001


def test_implementation_symlink_does_not_establish_colocation(md_check, tmp_path):
    relative = "primitives/api/git_hub_verifier/GitHubVerifier.md"
    document = make_primitive(tmp_path, relative)
    source = document.parent / "git_hub_verifier.py"
    elsewhere = tmp_path / "unrelated.py"
    source.rename(elsewhere)
    source.symlink_to(elsewhere)
    assert md_check._is_violation(relative, repo_root=tmp_path) is True  # noqa: SLF001


def test_narrative_notes_still_fail_next_to_a_valid_primitive(md_check, tmp_path):
    relative = "primitives/api/git_hub_verifier/GitHubVerifier.md"
    document = make_primitive(tmp_path, relative)
    note = document.parent / "HANDOFF.md"
    note.write_text("# Work in progress\n", encoding="utf-8")
    assert md_check._is_violation(str(note.relative_to(tmp_path)), repo_root=tmp_path)  # noqa: SLF001


@pytest.mark.parametrize("relative", ["STATE.md", "maintenance/auth.md", "engine/CLAUDE.md"])
def test_migration_exception_does_not_hide_narrative_debt(md_check, tmp_path, relative):
    assert md_check._is_violation(relative, repo_root=tmp_path) is True  # noqa: SLF001


def test_actual_migrated_spec_is_accepted_without_changing_grandfather_list(md_check):
    relative = "primitives/api/git_hub_verifier/GitHubVerifier.md"
    assert (REPO_ROOT / relative).is_file()
    assert md_check._is_violation(relative) is False  # noqa: SLF001
    assert len(md_check.GRANDFATHERED_PATHS) == 5


def test_third_party_license_document_is_allowed_only_at_root(md_check, tmp_path):
    assert md_check._is_violation("LICENSES.md", repo_root=tmp_path) is False  # noqa: SLF001
    assert md_check._is_violation("engine/LICENSES.md", repo_root=tmp_path) is True  # noqa: SLF001
    assert md_check._is_violation("primitives/api/LICENSES.md", repo_root=tmp_path) is True  # noqa: SLF001
