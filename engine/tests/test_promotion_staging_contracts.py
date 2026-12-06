"""An optional staging pool must not hide invalid or inaccessible paths."""

from __future__ import annotations

import errno
from pathlib import Path

import pytest

from engine.promotion import classify


@pytest.fixture
def staging_pool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(classify, "SKILL_ROOT", tmp_path)
    monkeypatch.setattr(classify, "_registered_primitive_names", set)
    monkeypatch.setattr(classify, "_load_catalog", dict)
    return tmp_path / "core" / "venous" / "_staging"


@pytest.mark.parametrize("create_pool", [False, True], ids=["absent", "empty"])
def test_absent_or_empty_staging_has_no_candidates(
    staging_pool: Path,
    create_pool: bool,
) -> None:
    if create_pool:
        staging_pool.mkdir(parents=True)

    ledger = classify.classify_all()

    assert ledger.entries == []
    assert ledger.total_staged == 0
    assert ledger.total_quarantined == 0
    assert ledger.ready_to_execute() == []
    assert staging_pool.exists() is create_pool


def test_staging_path_that_is_a_file_is_not_an_empty_pool(staging_pool: Path) -> None:
    staging_pool.parent.mkdir(parents=True)
    staging_pool.write_text("invalid staging path\n", encoding="utf-8")

    with pytest.raises(NotADirectoryError):
        classify.classify_all()


def test_inaccessible_staging_is_not_an_empty_pool(
    staging_pool: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    staging_pool.mkdir(parents=True)
    original_iterdir = Path.iterdir

    def inaccessible_iterdir(path: Path):
        if path == staging_pool:
            raise PermissionError(errno.EACCES, "fixture directory denied", str(path))
        return original_iterdir(path)

    # Real chmod is insufficient when the test worker runs with elevated
    # filesystem permissions; inject the OS failure at the directory boundary.
    monkeypatch.setattr(Path, "iterdir", inaccessible_iterdir)

    with pytest.raises(PermissionError, match="fixture directory denied"):
        classify.classify_all()
