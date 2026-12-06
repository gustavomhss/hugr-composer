"""Execute an approved promotion verdict with snapshots and rollback on failure.

Usage:
    python -m engine.promotion.promote --from-ledger NAME [--dry-run]
    python -m engine.promotion.promote --delete NAME [--dry-run]

Invariants:
    - Refuses to promote unless the ledger entry carries an actionable
      verdict (PROMOTE_AS_ADAPTER or PROMOTE_AS_PRIMITIVE) AND has zero
      blockers. FILL_AND_PROMOTE is reclassify-only: the contributor must
      fill the shell, re-run `engine.promotion.classify`, and let that
      flip the verdict to PROMOTE_AS_PRIMITIVE before the executor will
      touch it. The executor never writes through an incomplete shell.
    - Lite-tier promotions (PROMOTE_AS_PRIMITIVE with registry
      `tier: "lite"`) require the ratification token "§B1.8 ratified"
      in CONTRACT.md §E. Without it, the executor refuses (§A12 intact).
    - Before mutations, affected source/target trees, registry, catalog,
      and wheel source are copied to a temp dir. A failure attempts to
      restore every snapshot; restore failures are reported and backups
      are retained for recovery.
    - All current contract rules must pass. A post-flight contract_check
      failure triggers rollback, as does failed wheel-source emission.
    - Each call handles one promotion as a file transaction. Repository
      commits are a separate operation.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml

from engine.promotion.schemas import Ledger, LedgerEntry, Verdict
from engine.promotion.state import SKILL_ROOT

_LEDGER_PATH = SKILL_ROOT / "engine" / "promotion" / "ledger.json"
_REGISTRY_PATH = SKILL_ROOT / "engine" / "primitives_by_concern.yaml"
_CONTRACT_PATH = (
    SKILL_ROOT.parents[1] / "CONTRACT.md"
    if SKILL_ROOT.parent.name == "skills"
    else SKILL_ROOT / "CONTRACT.md"
)


@dataclass
class PromotionPlan:
    """Pre-computed plan for one promotion — printed before any write."""

    entry: LedgerEntry
    source_dir: Path
    target_dir: Path
    registry_entry: dict
    is_lite: bool

    def describe(self) -> str:
        if self.entry.verdict == Verdict.PROMOTE_AS_ADAPTER:
            tier_label = "adapter"
        elif self.is_lite:
            tier_label = "lite"
        else:
            tier_label = "full"
        bits = [
            f"Primitive: {self.entry.primitive}",
            f"Namespace: {self.entry.namespace}",
            f"Tier: {tier_label}",
            f"Source:  {self.source_dir.relative_to(SKILL_ROOT)}",
            f"Target:  {self.target_dir.relative_to(SKILL_ROOT)}",
            f"Signals: {len(self.entry.signals)}",
            "Rationale: " + self.entry.rationale,
        ]
        return "\n  ".join(bits)


def _load_ledger() -> Ledger:
    if not _LEDGER_PATH.exists():
        raise SystemExit("ledger.json not found — run `python -m engine.promotion.classify` first.")
    return Ledger.model_validate(json.loads(_LEDGER_PATH.read_text(encoding="utf-8")))


def _lite_ratified() -> bool:
    """True iff CONTRACT.md §E carries a ratification of §B1.8 / §A12 amendment."""
    if not _CONTRACT_PATH.exists():
        return False
    text = _CONTRACT_PATH.read_text(encoding="utf-8")
    return "§B1.8 ratified" in text or "tier-lite ratified" in text


def _find_source(entry: LedgerEntry) -> Path:
    base = SKILL_ROOT / "core" / "venous" / "_staging"
    if entry.state.is_quarantined:
        return base / "_quarantine" / entry.primitive
    return base / entry.namespace / entry.primitive


def _build_registry_entry(entry: LedgerEntry, is_lite: bool) -> dict:
    """Derive the YAML entry from the primitive's .md and contract.json.

    Deterministic — no invention. The `purpose` field uses the first line
    of the primitive's .md (or the docstring). compose_with is seeded
    with [] to be filled when the primitive enters real recipes.
    """
    source = _find_source(entry)
    md = source / f"{entry.primitive}.md"
    first_para = ""
    if md.exists():
        try:
            lines = md.read_text(encoding="utf-8").splitlines()
            # First non-heading, non-empty line.
            for ln in lines:
                ln_s = ln.strip()
                if ln_s and not ln_s.startswith("#"):
                    first_para = ln_s[:120]
                    break
        except OSError:
            pass
    return {
        "name": entry.primitive,
        "namespace": entry.namespace,
        "concern": entry.namespace,
        "purpose": first_para or f"{entry.primitive} (purpose TBD).",
        "compose_with": [],
        "tier": "lite" if is_lite else "full",
    }


def _resolve_match(ledger: Ledger, name: str, is_quarantined: bool | None) -> LedgerEntry:
    """Select one ledger entry unambiguously, or raise with context.

    Handles the common case where a staged primitive appears twice
    (once under `_staging/<ns>/<Name>/` and once under
    `_staging/_quarantine/<Name>/`). Callers disambiguate via the
    `is_quarantined` hint; if ambiguous without a hint, raise with
    both candidate paths so the user can re-invoke with the right one.
    """
    matches = [e for e in ledger.entries if e.primitive == name]
    if not matches:
        raise SystemExit(f"No ledger entry for primitive `{name}`.")
    if is_quarantined is None:
        if len(matches) == 1:
            return matches[0]
        locations = ["_quarantine" if e.state.is_quarantined else e.namespace for e in matches]
        raise SystemExit(
            f"Primitive `{name}` appears {len(matches)} times in the ledger "
            f"(locations: {locations}). Re-invoke with "
            "`--quarantined` or `--staged` to disambiguate."
        )
    filtered = [e for e in matches if e.state.is_quarantined == is_quarantined]
    if not filtered:
        raise SystemExit(f"No ledger entry for `{name}` matches is_quarantined={is_quarantined}.")
    return filtered[0]


def plan(name: str, is_quarantined: bool | None = None) -> PromotionPlan:
    """Load ledger, validate, and return a concrete promotion plan."""
    ledger = _load_ledger()
    entry = _resolve_match(ledger, name, is_quarantined)

    if entry.verdict not in (
        Verdict.PROMOTE_AS_ADAPTER,
        Verdict.PROMOTE_AS_PRIMITIVE,
    ):
        hint = ""
        if entry.verdict == Verdict.FILL_AND_PROMOTE:
            hint = (
                " FILL_AND_PROMOTE is reclassify-only: resolve the listed "
                "blockers, re-run `python -m engine.promotion.classify`, "
                "and re-invoke once the verdict flips to PROMOTE_AS_PRIMITIVE."
            )
        raise SystemExit(
            f"Ledger verdict for `{name}` is {entry.verdict.value}, not a "
            f"promotion. Executor refuses (§A12 discipline).{hint}"
        )

    if entry.blockers:
        joined = "\n    - ".join(entry.blockers)
        raise SystemExit(
            f"Ledger entry for `{name}` has blockers:\n    - {joined}\n"
            "Resolve blockers and re-run the classifier before promoting."
        )

    is_adapter = entry.verdict == Verdict.PROMOTE_AS_ADAPTER
    is_lite = entry.verdict == Verdict.PROMOTE_AS_PRIMITIVE and entry.tier == "lite"

    if is_lite and not _lite_ratified():
        raise SystemExit(
            f"Refusing to promote `{name}` at lite tier: §B1.8 not ratified "
            "in CONTRACT.md §E. Add a ratification block first."
        )

    source = _find_source(entry)
    if not source.exists():
        raise SystemExit(f"Source tree missing: {source}")

    if is_adapter:
        if not entry.promotion_target:
            raise SystemExit(
                f"PROMOTE_AS_ADAPTER entry for `{name}` is missing "
                "promotion_target. Re-run classifier."
            )
        target = SKILL_ROOT / entry.promotion_target
    else:
        target = SKILL_ROOT / "core" / "venous" / entry.namespace / entry.primitive

    if target.exists():
        raise SystemExit(
            f"Target already exists: {target.relative_to(SKILL_ROOT)}. "
            "Refusing to overwrite — resolve manually."
        )

    reg_entry = {} if is_adapter else _build_registry_entry(entry, is_lite)
    return PromotionPlan(
        entry=entry,
        source_dir=source,
        target_dir=target,
        registry_entry=reg_entry,
        is_lite=is_lite,
    )


def _backup(path: Path, backup_root: Path) -> Path | None:
    """Copy `path` under `backup_root`, preserving relative layout."""
    if not path.exists():
        return None
    rel = path.relative_to(SKILL_ROOT) if path.is_relative_to(SKILL_ROOT) else Path(path.name)
    dest = backup_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir():
        shutil.copytree(path, dest)
    else:
        shutil.copy2(path, dest)
    return dest


def _restore(path: Path, backup_root: Path) -> None:
    """Inverse of _backup — restore original state from backup dir."""
    rel = path.relative_to(SKILL_ROOT) if path.is_relative_to(SKILL_ROOT) else Path(path.name)
    src = backup_root / rel
    if path.exists():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    if src.exists():
        if src.is_dir():
            shutil.copytree(src, path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, path)


def _rebuild_catalog_and_audit() -> tuple[bool, str]:
    """Rebuild catalog + run contract_check. Returns (ok, message)."""
    import subprocess

    # Rebuild catalog.
    r1 = subprocess.run(
        [sys.executable, "-m", "engine.index.manifest", "build"],
        cwd=str(SKILL_ROOT),
        capture_output=True,
        text=True,
        env={**_env(), "PYTHONPATH": str(SKILL_ROOT)},
    )
    if r1.returncode != 0:
        return False, f"manifest build failed:\n{r1.stderr}"

    r2 = subprocess.run(
        [sys.executable, "-m", "engine.audit.contract_check"],
        cwd=str(SKILL_ROOT),
        capture_output=True,
        text=True,
        env={**_env(), "PYTHONPATH": str(SKILL_ROOT)},
    )
    if r2.returncode != 0 or "ALL GREEN" not in r2.stdout:
        return False, f"contract_check failed:\n{r2.stdout}\n{r2.stderr}"
    return True, "catalog rebuilt; contract check passed."


def _env() -> dict:
    import os

    return dict(os.environ.items())


def _execute_adapter(p: PromotionPlan, backup_root: Path) -> str:
    """Copy `<Name>.py` → `<Motor>Adapter.py`. Non-destructive to staged tree."""
    source_py = p.source_dir / f"{p.entry.primitive}.py"
    if not source_py.exists():
        raise RuntimeError(f"Adapter source missing: {source_py}")
    p.target_dir.parent.mkdir(parents=True, exist_ok=True)
    # The caller snapshots all affected paths before the first mutation.
    shutil.copy2(source_py, p.target_dir)
    return (
        f"Adapter promoted: {source_py.relative_to(SKILL_ROOT)} → "
        f"{p.target_dir.relative_to(SKILL_ROOT)}"
    )


def _execute_primitive(p: PromotionPlan, backup_root: Path) -> str:
    """Move staged tree into registered, update registry YAML."""
    p.target_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(p.source_dir, p.target_dir)
    for meta in ("_origin.json", "_provenance.json", "_quarantined.json"):
        m = p.target_dir / meta
        if m.exists():
            m.unlink()

    reg_data = yaml.safe_load(_REGISTRY_PATH.read_text(encoding="utf-8"))
    existing_names = {entry["name"] for entry in reg_data["primitives"]}
    if p.entry.primitive in existing_names:
        raise RuntimeError(f"Registry already contains `{p.entry.primitive}` — abort.")
    reg_data["primitives"].append(p.registry_entry)
    reg_data["primitives"].sort(key=lambda e: (e.get("namespace", ""), e["name"]))
    _REGISTRY_PATH.write_text(
        yaml.dump(reg_data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    shutil.rmtree(p.source_dir)
    return f"Primitive promoted: {p.entry.primitive} → {p.target_dir.relative_to(SKILL_ROOT)}"


def _rebuild_verified_catalog() -> str:
    ok, message = _rebuild_catalog_and_audit()
    if not ok:
        raise RuntimeError(message)
    return message


def _harvest_verified_wheel_source() -> None:
    if emit_wheel_source() != 0:
        raise RuntimeError("wheel-source harvest failed")


def _execute_promotion(
    name: str,
    *,
    dry_run: bool = False,
    is_quarantined: bool | None = None,
) -> int:
    """Execute the promotion — with automatic rollback on any failure."""
    p = plan(name, is_quarantined=is_quarantined)
    print("Promotion plan:")  # noqa: T201 - CLI result/progress output
    print("  " + p.describe())  # noqa: T201 - CLI result/progress output
    if dry_run:
        print("\n[dry-run] no files written.")  # noqa: T201 - CLI result/progress output
        return 0

    backup_root = Path(tempfile.mkdtemp(prefix="promotion_backup_"))
    print(f"\nBackup root: {backup_root}")  # noqa: T201 - CLI result/progress output
    is_adapter = p.entry.verdict == Verdict.PROMOTE_AS_ADAPTER
    snapshot_paths = list(
        dict.fromkeys(
            [
                p.source_dir,
                p.target_dir.parent,
                _REGISTRY_PATH,
                SKILL_ROOT / "engine" / "index" / "catalog.json",
                SKILL_ROOT / "packaging" / "hugr-fastapi" / "hugr_fastapi",
            ]
        )
    )
    backed_up: list[Path] = []
    mutations_started = False
    try:
        for path in snapshot_paths:
            _backup(path, backup_root)
            backed_up.append(path)
        mutations_started = True
        msg = _execute_adapter(p, backup_root) if is_adapter else _execute_primitive(p, backup_root)

        audit_msg = _rebuild_verified_catalog()
        _harvest_verified_wheel_source()
        print("\n" + audit_msg)  # noqa: T201 - CLI result/progress output
        print(msg)  # noqa: T201 - CLI result/progress output
        shutil.rmtree(backup_root, ignore_errors=True)

    except Exception as exc:  # noqa: BLE001
        print(f"\n[ROLLBACK] {exc}", file=sys.stderr)  # noqa: T201 - CLI result/progress output
        if mutations_started:
            restored = True
            for path in reversed(backed_up):
                try:
                    _restore(path, backup_root)
                except Exception as restore_error:  # noqa: BLE001
                    restored = False
                    print(f"[ROLLBACK] cannot restore {path}: {restore_error}", file=sys.stderr)  # noqa: T201 - CLI result/progress output
            outcome = "state restored" if restored else "restoration incomplete; backups retained"
            print(f"[ROLLBACK] {outcome} from {backup_root}", file=sys.stderr)  # noqa: T201 - CLI result/progress output
        else:
            print(  # noqa: T201 - CLI result/progress output
                "[ROLLBACK] preflight backup failed; no promotion was attempted.", file=sys.stderr
            )
        return 1
    else:
        return 0


def emit_wheel_source(primitive_name: str | None = None, target_dir: Path | None = None) -> int:
    """Regenerate the flattened hugr_fastapi wheel source after promotion."""
    from engine.promotion.emit_wheel_source import emit

    return emit(dry_run=False)


def execute(
    name: str,
    *,
    dry_run: bool = False,
    is_quarantined: bool | None = None,
) -> int:
    """Promote and harvest wheel source within the same rollback boundary."""
    return _execute_promotion(name, dry_run=dry_run, is_quarantined=is_quarantined)


def execute_delete(
    name: str,
    *,
    dry_run: bool = False,
    is_quarantined: bool | None = None,
) -> int:
    """Remove a staged primitive marked REDUNDANT in the ledger.

    REDUNDANT deletion is explicit opt-in — default stance is leave in place.
    """
    ledger = _load_ledger()
    entry = _resolve_match(ledger, name, is_quarantined)
    if entry.verdict != Verdict.REDUNDANT:
        raise SystemExit(
            f"Ledger verdict for `{name}` is {entry.verdict.value}, not redundant. "
            "Delete is only offered for REDUNDANT entries."
        )
    source = _find_source(entry)
    if not source.exists():
        raise SystemExit(f"Source tree missing: {source}")

    print(f"Delete plan: {source.relative_to(SKILL_ROOT)}")  # noqa: T201 - CLI result/progress output
    print(f"  reason: {entry.delete_reason}")  # noqa: T201 - CLI result/progress output
    if dry_run:
        print("[dry-run] no files removed.")  # noqa: T201 - CLI result/progress output
        return 0

    backup_root = Path(tempfile.mkdtemp(prefix="promotion_delete_backup_"))
    snapshot_paths = [source, SKILL_ROOT / "engine" / "index" / "catalog.json"]
    backed_up: list[Path] = []
    mutations_started = False
    try:
        for path in snapshot_paths:
            _backup(path, backup_root)
            backed_up.append(path)
        mutations_started = True
        shutil.rmtree(source)
        msg = _rebuild_verified_catalog()
        print(msg)  # noqa: T201 - CLI result/progress output
        print(f"Deleted: {source.relative_to(SKILL_ROOT)}")  # noqa: T201 - CLI result/progress output
        shutil.rmtree(backup_root, ignore_errors=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[ROLLBACK] {exc}", file=sys.stderr)  # noqa: T201 - CLI result/progress output
        if mutations_started:
            for path in reversed(backed_up):
                try:
                    _restore(path, backup_root)
                except Exception as restore_error:  # noqa: BLE001
                    print(f"[ROLLBACK] cannot restore {path}: {restore_error}", file=sys.stderr)  # noqa: T201 - CLI result/progress output
        else:
            print("[ROLLBACK] preflight backup failed; no deletion was attempted.", file=sys.stderr)  # noqa: T201 - CLI result/progress output
        return 1
    else:
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Execute an approved ledger entry (promote or delete)."
    )
    ap.add_argument("--from-ledger", metavar="NAME", help="Promote primitive NAME.")
    ap.add_argument("--delete", metavar="NAME", help="Delete staged primitive NAME.")
    ap.add_argument("--dry-run", action="store_true")
    # Disambiguators for primitives that appear in BOTH the staged
    # namespace folder AND the _quarantine/ folder (same name, two
    # locations). Without one of these flags, the executor refuses to
    # pick — explicit is better than implicit.
    group = ap.add_mutually_exclusive_group()
    group.add_argument(
        "--staged",
        action="store_true",
        help="Target the copy under _staging/<ns>/, not _quarantine/.",
    )
    group.add_argument(
        "--quarantined",
        action="store_true",
        help="Target the copy under _staging/_quarantine/.",
    )
    args = ap.parse_args()

    if args.from_ledger and args.delete:
        ap.error("Specify either --from-ledger or --delete, not both.")
    if not args.from_ledger and not args.delete:
        ap.error("Specify one of --from-ledger or --delete.")

    is_q: bool | None = None
    if args.quarantined:
        is_q = True
    elif args.staged:
        is_q = False

    if args.from_ledger:
        return execute(args.from_ledger, dry_run=args.dry_run, is_quarantined=is_q)
    return execute_delete(args.delete, dry_run=args.dry_run, is_quarantined=is_q)


if __name__ == "__main__":
    raise SystemExit(main())
