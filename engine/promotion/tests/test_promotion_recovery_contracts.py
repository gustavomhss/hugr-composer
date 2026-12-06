"""Exercise restored promotion transactions only against disposable trees."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from engine.promotion import emit_wheel_source, promote
from engine.promotion.schemas import Ledger, LedgerEntry, StateFlags, Verdict


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _contents(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()
    }


@dataclass(frozen=True)
class PromotionCase:
    root: Path
    source: Path
    target: Path
    registry: Path
    catalog: Path
    wheel: Path
    is_adapter: bool


@pytest.fixture(params=[False, True], ids=["primitive", "adapter"])
def promotion_case(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> PromotionCase:
    root = tmp_path / "composer"
    venous = root / "core" / "venous"
    source = venous / "_staging" / "api" / "DemoPrimitive"
    is_adapter = bool(request.param)
    target = (
        venous / "_adapters" / "fastapi" / "ExistingAdapter.py"
        if is_adapter
        else venous / "api" / "DemoPrimitive"
    )
    registry = root / "engine" / "primitives_by_concern.yaml"
    catalog = root / "engine" / "index" / "catalog.json"
    ledger = root / "engine" / "promotion" / "ledger.json"
    wheel = root / "packaging" / "hugr-fastapi" / "hugr_fastapi"
    _write(source / "DemoPrimitive.py", "class DemoPrimitive:\n    pass\n")
    _write(source / "DemoPrimitive.md", "# DemoPrimitive\n\nDisposable promotion fixture.\n")
    _write(source / "_origin.json", '{"source": "fixture"}\n')
    _write(venous / "api" / "Existing" / "Existing.py", "class Existing:\n    pass\n")
    _write(
        registry,
        "primitives:\n"
        "- name: Existing\n"
        "  namespace: api\n"
        "  concern: api\n"
        "  purpose: Existing registered primitive.\n"
        "  compose_with: []\n"
        "  tier: full\n",
    )
    _write(catalog, '{"before_promotion": true}\n')
    _write(wheel / "api" / "Existing.py", "# Previous distribution source.\n")
    state = StateFlags(
        name="DemoPrimitive",
        namespace="api",
        is_quarantined=False,
        replace_me_count=0,
        has_tla=True,
        has_concurrency=False,
        has_mutable_class_state=False,
        loc=2,
        test_file_present=True,
        invariants_stubbed=False,
        framework_imports=["fastapi"] if is_adapter else [],
    )
    entry = LedgerEntry(
        primitive="DemoPrimitive",
        namespace="api",
        verdict=Verdict.PROMOTE_AS_ADAPTER if is_adapter else Verdict.PROMOTE_AS_PRIMITIVE,
        tier="adapter" if is_adapter else "full",
        rationale="Complete fixture approved for a disposable promotion transaction.",
        state=state,
        promotion_target=str(target.relative_to(root)),
    )
    model = Ledger(
        generated_at="2026-12-06T00:00:00+00:00",
        total_staged=1,
        total_quarantined=0,
        entries=[entry],
    )
    _write(ledger, model.model_dump_json())
    monkeypatch.setattr(promote, "SKILL_ROOT", root)
    monkeypatch.setattr(promote, "_REGISTRY_PATH", registry)
    monkeypatch.setattr(promote, "_LEDGER_PATH", ledger)
    monkeypatch.setattr(promote, "_CONTRACT_PATH", root / "CONTRACT.md")
    # The post-promotion emitter must operate on this fixture, never the repo.
    monkeypatch.setattr(emit_wheel_source, "SKILL_ROOT", root)
    monkeypatch.setattr(emit_wheel_source, "VENOUS_ROOT", venous)
    monkeypatch.setattr(emit_wheel_source, "WHEEL_ROOT", wheel.parent)
    monkeypatch.setattr(emit_wheel_source, "PKG_ROOT", wheel)
    return PromotionCase(root, source, target, registry, catalog, wheel, is_adapter)


def test_promotion_dry_run_preserves_sources_registry_catalog_and_distribution(
    promotion_case: PromotionCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_postflight() -> tuple[bool, str]:
        pytest.fail("dry_run must not rebuild the catalog or execute its audit")

    monkeypatch.setattr(promote, "_rebuild_catalog_and_audit", unexpected_postflight)
    before = _contents(promotion_case.root)

    result = promote.execute("DemoPrimitive", dry_run=True, is_quarantined=False)

    assert result == 0
    assert _contents(promotion_case.root) == before
    assert not promotion_case.target.exists()


def test_successful_promotion_refreshes_real_wheel_sources(
    promotion_case: PromotionCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = promotion_case

    def successful_postflight() -> tuple[bool, str]:
        assert case.target.exists(), "audit must see the promoted files"
        case.catalog.write_text('{"after_promotion": true}\n', encoding="utf-8")
        return True, "ALL GREEN"

    monkeypatch.setattr(promote, "_rebuild_catalog_and_audit", successful_postflight)

    result = promote.execute("DemoPrimitive", is_quarantined=False)

    assert result == 0
    assert case.target.exists()
    assert (case.wheel / "__init__.py").is_file()
    assert (case.wheel / "py.typed").is_file()
    assert (case.wheel / "api" / "Existing.py").read_text() == "class Existing:\n    pass\n"
    assert json.loads(case.catalog.read_text()) == {"after_promotion": True}
    names = {entry["name"] for entry in yaml.safe_load(case.registry.read_text())["primitives"]}
    if case.is_adapter:
        assert case.source.is_dir(), "adapter promotion must preserve staged evidence"
        assert names == {"Existing"}
    else:
        assert not case.source.exists()
        assert not (case.target / "_origin.json").exists()
        assert names == {"Existing", "DemoPrimitive"}
        assert (case.wheel / "api" / "DemoPrimitive.py").read_text() == (
            "class DemoPrimitive:\n    pass\n"
        )


def test_failed_postflight_restores_all_original_files(
    promotion_case: PromotionCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = promotion_case

    def rejected_postflight() -> tuple[bool, str]:
        assert case.target.exists(), "exercise failure after writes, not a preflight rejection"
        # A real postflight rebuild writes this before its contract audit runs.
        case.catalog.write_text('{"invalid_rebuild": true}\n', encoding="utf-8")
        return False, "contract audit rejected the rebuilt catalog"

    monkeypatch.setattr(promote, "_rebuild_catalog_and_audit", rejected_postflight)
    before = _contents(case.root)

    result = promote.execute("DemoPrimitive", is_quarantined=False)

    assert result != 0
    assert _contents(case.root) == before, "rollback lost or changed pre-existing files"
    assert not case.target.exists()


@pytest.mark.parametrize("failure_mode", ["exception", "exit-status"])
def test_failed_distribution_emission_rolls_back_the_whole_promotion(
    promotion_case: PromotionCase, monkeypatch: pytest.MonkeyPatch, failure_mode: str
) -> None:
    case = promotion_case

    def successful_postflight() -> tuple[bool, str]:
        case.catalog.write_text('{"after_promotion": true}\n', encoding="utf-8")
        return True, "ALL GREEN"

    def incomplete_emission(*, dry_run: bool = False) -> int:
        assert dry_run is False
        (case.wheel / "api" / "Existing.py").write_text(
            "# Partially rewritten distribution.\n", encoding="utf-8"
        )
        _write(case.wheel / "api" / "Partial.py", "class Partial:\n    pass\n")
        if failure_mode == "exception":
            raise RuntimeError("distribution emission failed after writing files")
        return 1

    monkeypatch.setattr(promote, "_rebuild_catalog_and_audit", successful_postflight)
    monkeypatch.setattr(emit_wheel_source, "emit", incomplete_emission)
    before = _contents(case.root)

    result = promote.execute("DemoPrimitive", is_quarantined=False)

    assert result != 0
    assert _contents(case.root) == before, "wheel failure left a partial promotion"
    assert not case.target.exists()


@pytest.mark.parametrize(
    "existing_distribution", [False, True], ids=["absent-wheel", "existing-wheel"]
)
def test_distribution_emission_dry_run_never_creates_or_changes_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing_distribution: bool
) -> None:
    venous = tmp_path / "core" / "venous"
    wheel = tmp_path / "packaging" / "hugr-fastapi" / "hugr_fastapi"
    _write(venous / "api" / "Example" / "Example.py", "class Example:\n    pass\n")
    if existing_distribution:
        _write(wheel / "api" / "Example.py", "# Preserve the previous release.\n")
    monkeypatch.setattr(emit_wheel_source, "SKILL_ROOT", tmp_path)
    monkeypatch.setattr(emit_wheel_source, "VENOUS_ROOT", venous)
    monkeypatch.setattr(emit_wheel_source, "WHEEL_ROOT", wheel.parent)
    monkeypatch.setattr(emit_wheel_source, "PKG_ROOT", wheel)
    before_files = _contents(tmp_path)
    before_paths = {str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*")}

    result = emit_wheel_source.emit(dry_run=True)

    assert result == 0
    assert _contents(tmp_path) == before_files
    assert {str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*")} == before_paths
