"""Validate the agent-facing SKILL.md contract (CONTRACT.md §B2.5).

Checks remain ordered and fail on the first violation. Parsing, content,
license identity and version/catalog consistency are independently readable.
"""

from __future__ import annotations

import json
import re

import yaml

from ._common import _SEMVER_RE, REPO_ROOT, SKILL_ROOT
from ._skill_license import check_skill_license


def _read_frontmatter() -> tuple[dict | None, str | None, str]:
    skill_md = SKILL_ROOT / "SKILL.md"
    if not skill_md.exists():
        return None, None, "missing: skills/SKILL-001-fastapi-production/SKILL.md"
    raw = skill_md.read_text(encoding="utf-8")

    # 1. Frontmatter fence pair
    if not raw.startswith("---\n"):
        return None, None, "SKILL.md must open with '---' YAML frontmatter fence"
    end_fence = raw.find("\n---\n", 4)
    if end_fence < 0:
        return None, None, "SKILL.md frontmatter not closed with '---' fence"
    fm_text = raw[4:end_fence]
    body = raw[end_fence + 5 :]

    # 2. Frontmatter YAML parses
    try:
        fm = yaml.safe_load(fm_text) or {}
    except yaml.YAMLError as exc:
        return None, None, f"SKILL.md frontmatter YAML invalid: {exc}"

    if not isinstance(fm, dict):
        return None, None, "SKILL.md frontmatter must be a YAML mapping"
    return fm, body, ""


def _check_frontmatter(fm: dict) -> tuple[bool, str]:
    # 2a. Frontmatter key-set is EXACTLY the Anthropic Agent Skills
    #     shape. INTERFACES §3.1 promises "exactly three keys — `name`,
    #     `description`, `license` — nothing else" and says the check
    #     is machine-verified here. `license` is optional; `name` +
    #     `description` are required. Any unknown key (e.g. legacy
    #     `version`, `tools_count`) must be rejected — those belong in
    #     the body `## Machine-readable metadata` YAML block, not the
    #     frontmatter. Codex v3 H6 flagged the claim/impl gap.
    _allowed_fm_keys = {"name", "description", "license"}
    _actual_fm_keys = set(fm.keys())
    _unknown = _actual_fm_keys - _allowed_fm_keys
    if _unknown:
        return False, (
            f"SKILL.md frontmatter has unexpected keys {sorted(_unknown)}; "
            "only {name, description, license} allowed per INTERFACES §3.1. "
            "HuGR metadata (version, entry_tools, etc.) belongs in the body "
            "`## Machine-readable metadata` YAML block."
        )

    # 3. `name` field (Anthropic spec)
    name = fm.get("name")
    if not isinstance(name, str) or not name:
        return False, "SKILL.md frontmatter missing `name` (non-empty string)"
    if len(name) > 64:
        return False, f"SKILL.md name too long ({len(name)}>64)"
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        return False, f"SKILL.md name must match ^[a-z0-9-]+$; got {name!r}"
    if name in {"anthropic", "claude"}:
        return False, f"SKILL.md name uses reserved word: {name!r}"

    return True, ""


def _check_description(fm: dict) -> tuple[bool, str]:
    # 4. `description` field (Anthropic spec + CONTRACT §B2.5 DoD)
    #    DoD says 800-1200 chars. Lower floor matters: a too-short
    #    description ends up as a bare tagline without the "use when"
    #    triggers + "do not" anti-triggers the agent needs to route.
    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        return False, "SKILL.md frontmatter missing `description`"
    if not (800 <= len(desc) <= 1200):
        return False, (
            f"SKILL.md description length {len(desc)} outside "
            "CONTRACT §B2.5 DoD range (800-1200 chars)"
        )
    if "<" in desc or ">" in desc:
        return False, "SKILL.md description cannot contain XML tags (`<`/`>`)"
    first_word = desc.strip().split(None, 1)[0].lower()
    if first_word in {"i", "you", "we"}:
        return False, (f"SKILL.md description must be third-person (starts with {first_word!r})")

    # 5. Trigger + anti-trigger phrases
    desc_low = desc.lower()
    if not any(kw in desc_low for kw in ("use when", "trigger when")):
        return False, "SKILL.md description lacks a 'use when' positive-trigger clause"
    if not any(kw in desc_low for kw in ("do not", "not use", "avoid")):
        return False, "SKILL.md description lacks a 'do not' anti-trigger clause"

    return True, ""


def _check_body_structure(body: str) -> tuple[bool, str]:
    # 6. Body budget (lines + token estimate)
    body_lines = body.splitlines()
    if len(body_lines) > 500:
        return False, f"SKILL.md body >500 lines ({len(body_lines)}) — split references"
    if len(body) // 4 > 5000:
        return False, f"SKILL.md body >5000 tokens (estimate {len(body) // 4})"

    # 7. Required H2 sections
    required_sections = (
        "## Overview",
        "## When to use",
        "## When NOT to use",
        "## Machine-readable metadata",
        "## Workflow phases",
        "## Tier-1 tool index",
        "## Few-shot transcripts",
        "## Anti-patterns",
        "## Reference files",
    )
    missing_sections = [s for s in required_sections if s not in body]
    if missing_sections:
        return False, f"SKILL.md missing required sections: {missing_sections[:3]}"

    return True, ""


def _read_metadata(body: str) -> tuple[dict | None, str]:
    # 8. Machine-readable metadata fenced YAML
    meta_block = re.search(
        r"## Machine-readable metadata\s*\n\s*```yaml\n(.*?)\n```", body, re.DOTALL
    )
    if not meta_block:
        return None, "SKILL.md missing fenced ```yaml block under 'Machine-readable metadata'"
    try:
        meta = yaml.safe_load(meta_block.group(1)) or {}
    except yaml.YAMLError as exc:
        return None, f"SKILL.md machine-readable metadata YAML invalid: {exc}"
    if not isinstance(meta, dict):
        return None, "SKILL.md machine-readable metadata must be a YAML mapping"
    for required_key in (
        "hugr_skill_version",
        "spec_compat",
        "kind",
        "domains",
        "entry_tools",
        "catalog_path",
        "phases",
        "invariants",
    ):
        if required_key not in meta:
            return None, f"SKILL.md machine-readable metadata missing `{required_key}`"

    return meta, ""


def _read_version(meta: dict) -> tuple[str | None, str]:
    # 9. `hugr_skill_version` semver + equality with VERSION file.
    #    VERSION is the canonical pin (§B4.6 triplet). SKILL.md is the
    #    agent-facing entry doc — if they diverge, the entry doc is
    #    lying about what shipped. Accepts pre-release suffixes
    #    (e.g. `1.0.0-rc.1`) + build metadata (`+build.1`). Uses the
    #    module-level _SEMVER_RE (official semver.org spec) so Wave-E's
    #    looser pattern that accepted invalid strings like `01.0.0` and
    #    `1.0.0-rc..1` (Codex v5 M2) cannot recur.
    meta_version = str(meta["hugr_skill_version"])
    if not re.fullmatch(_SEMVER_RE, meta_version):
        return None, (
            f"hugr_skill_version must be semver per semver.org "
            f"(e.g. '1.0.0' or '1.0.0-rc.1'); got {meta_version!r}"
        )
    version_file = SKILL_ROOT / "VERSION"
    if not version_file.exists():
        return None, "VERSION file missing at skill root"
    canonical_version = version_file.read_text().strip()
    if meta_version != canonical_version:
        return None, (
            f"SKILL.md hugr_skill_version ({meta_version!r}) does not match "
            f"VERSION file ({canonical_version!r}); the entry doc is "
            f"advertising a version that has not been cut"
        )

    return canonical_version, ""


def _read_catalog(meta: dict) -> tuple[dict | None, str]:
    # 10. catalog_path exists + valid JSON with expected keys
    cat = SKILL_ROOT / str(meta["catalog_path"])
    if not cat.exists():
        return None, f"catalog_path does not exist: {cat.relative_to(SKILL_ROOT)}"
    try:
        cat_data = json.loads(cat.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        return None, f"catalog_path file malformed: {exc}"
    # Schema v2 adds `skills` as a required top-level key (ADR-0003).
    for k in ("schema_version", "skills", "tools", "primitives", "recipes", "counts"):
        if k not in cat_data:
            return None, f"catalog.json missing top-level key {k!r}"

    return cat_data, ""


def _registered_tool_names(cat_data: dict) -> set[str]:
    # 11. Every entry_tool exists in the registered MCP tool surface.
    #     The non-catalog tool surface = tier-1 meta tools +
    #     domain-tree dispatchers. Codex v5 H1 caught the earlier
    #     hardcoded set missing 8 of the 9 dispatchers — transcripts
    #     or entry_tools using e.g. `fastapi_data` / `fastapi_resiliency`
    #     would have been rejected as "unknown". We now derive the
    #     dispatcher surface from `mcp_tools/tree/*.py` at check time
    #     so adding a new tree module auto-extends the allowlist.
    cat_tool_names = {t.get("name") for t in cat_data.get("tools", [])}
    tier1_meta = {
        "fastapi_meta_home",
        "fastapi_meta_search",
        "fastapi_meta_describe",
        "fastapi_meta_scaffold",
        "fastapi_meta_compose",
        "fastapi_meta_audit",
        "fastapi_meta_verify",
        "fastapi_meta_search_primitive",
        "fastapi_meta_search_composition",
    }
    tree_dir = SKILL_ROOT / "mcp_tools" / "tree"
    tree_dispatcher_names: set[str] = set()
    if tree_dir.is_dir():
        _name_re = re.compile(r"""['"]name['"]\s*:\s*['"]([A-Za-z0-9_]+)['"]""")
        # Sonnet parallel audit (Wave-F M1) flagged that the raw-text
        # scan would over-include: a Python comment containing
        # `'name': 'fastapi_fake'` would seed the allowlist with a
        # phantom tool. Strip line comments (# ...) before scanning so
        # commented-out examples / doctest fixtures can't leak in.
        # Docstrings are not stripped — we rely on the fact that
        # MCP_TOOL dict literals are never written inside docstrings in
        # this codebase (and the §B2.6 rule would catch it if they were).
        _line_comment_re = re.compile(r"#.*$", re.MULTILINE)
        for py_file in tree_dir.glob("*.py"):
            if py_file.name.startswith("_"):
                continue
            text = _line_comment_re.sub("", py_file.read_text(encoding="utf-8"))
            for m in _name_re.finditer(text):
                if m.group(1).startswith("fastapi_"):
                    tree_dispatcher_names.add(m.group(1))
    known_non_catalog = tier1_meta | tree_dispatcher_names
    valid_tool_names = cat_tool_names | known_non_catalog
    return valid_tool_names


def _check_entry_tools(meta: dict, valid_tool_names: set[str]) -> tuple[bool, str]:
    missing_tools = [t for t in meta.get("entry_tools", []) if t not in valid_tool_names]
    if missing_tools:
        return False, (f"SKILL.md entry_tools reference unknown tools: {missing_tools[:3]}")

    return True, ""


def _read_transcripts(body: str, valid_tool_names: set[str]) -> tuple[list[str] | None, str]:
    # 12. Few-shot transcripts ≥ 3 (CONTRACT §B2.5 DoD: "≥ 3 few-shot
    #     transcripts under `## Few-shot transcripts`"). No upper bound —
    #     more transcripts = better agent grounding, not worse.
    transcripts_section = re.search(
        r"## Few-shot transcripts(.+?)(?=\n## )",
        body,
        re.DOTALL,
    )
    if not transcripts_section:
        return None, "SKILL.md 'Few-shot transcripts' section missing body"
    transcripts = re.findall(r"```[^\n]*\n(.*?)```", transcripts_section.group(1), re.DOTALL)
    if len(transcripts) < 3:
        return None, (
            f"SKILL.md must include ≥3 few-shot transcripts per CONTRACT "
            f"§B2.5 DoD; got {len(transcripts)}"
        )

    # 12b. Every `fastapi_*` token cited inside transcripts must resolve
    #      against the real catalog surface (or the known meta/dispatcher
    #      set). Prevents regressing to stale tool names like
    #      `fastapi_add_stripe_billing` that no longer exist — transcripts
    #      are the highest-weight agent steering examples.
    transcript_body = transcripts_section.group(1)
    cited = set(re.findall(r"\bfastapi_[a-zA-Z0-9_]+", transcript_body))
    unknown = sorted(cited - valid_tool_names)
    if unknown:
        return None, (
            f"SKILL.md transcripts cite unknown fastapi_* tool(s): "
            f"{unknown[:3]}. Every `fastapi_*` token in a transcript "
            f"must resolve against catalog.json or the known meta/tree "
            f"dispatcher set."
        )

    return transcripts, ""


def _check_body_rules(body: str, canonical_version: str) -> tuple[bool, str]:
    # 13. No forbidden drift heuristics (STATUS/ROADMAP territory)
    forbidden = ("benchmark score", "test count", "sprint", "Phase 4 complete")
    hits = [f for f in forbidden if f.lower() in body.lower()]
    if hits:
        return False, (
            f"SKILL.md contains forbidden drift-prone phrases: {hits}. Move these to STATUS.md."
        )

    # 14. No XML tags in the body (excluding backticked code / placeholders)
    body_stripped = re.sub(r"```.*?```", "", body, flags=re.DOTALL)
    body_stripped = re.sub(r"`[^`]*`", "", body_stripped)
    # Real XML tags have a closing `>` with letters inside, or a `/` prefix.
    # `<slug>` placeholder style is ambiguous; we focus on unambiguous XML.
    if re.search(
        r"</[A-Za-z][A-Za-z0-9]*\s*>|<[A-Za-z][A-Za-z0-9]*\s+[a-z][a-z-]*=", body_stripped
    ):
        return False, "SKILL.md body contains XML tags; remove them"

    # 15. Reference files listed exist on disk
    ref_section = re.search(r"## Reference files(.+?)(?=\n---|\Z)", body, re.DOTALL)
    if ref_section:
        # Paths live inside backticks on each bullet line.
        for m in re.finditer(r"^\s*-\s+`([^`]+)`", ref_section.group(1), re.MULTILINE):
            ref = m.group(1).strip()
            # Absolute (repo-root-relative, starts with /) vs sibling
            p = REPO_ROOT / ref.lstrip("/") if ref.startswith("/") else SKILL_ROOT / ref
            if not p.exists():
                return False, f"SKILL.md references missing file: {ref}"

    # 16. Versioning footer — must equal VERSION file (same invariant
    #     as check #9, applied to the prose footer so neither surface
    #     can drift independently). Reuses the module-level _SEMVER_RE
    #     (Codex v5 M2) so the footer is held to real semver, not the
    #     loose Wave-E approximation.
    footer_match = re.search(
        rf"\*version:\s*({_SEMVER_RE})\b",
        body,
    )
    if not footer_match:
        return False, ("SKILL.md missing versioning footer (*version: X.Y.Z[-suffix] ...*)")
    footer_version = footer_match.group(1)
    if footer_version != canonical_version:
        return False, (
            f"SKILL.md footer version ({footer_version!r}) does not match "
            f"VERSION file ({canonical_version!r})"
        )

    return True, ""


def _r_skill_md_contract() -> tuple[bool, str]:
    """Enforce every SKILL.md rule, including agreement with the actual license."""
    fm, body, error = _read_frontmatter()
    if fm is None or body is None:
        return False, error
    for check, args in (
        (_check_frontmatter, (fm,)),
        (check_skill_license, (fm.get("license"), REPO_ROOT / "LICENSE")),
        (_check_description, (fm,)),
        (_check_body_structure, (body,)),
    ):
        ok, message = check(*args)
        if not ok:
            return False, message
    meta, error = _read_metadata(body)
    if meta is None:
        return False, error
    canonical_version, error = _read_version(meta)
    if canonical_version is None:
        return False, error
    cat_data, error = _read_catalog(meta)
    if cat_data is None:
        return False, error
    valid_tool_names = _registered_tool_names(cat_data)
    ok, message = _check_entry_tools(meta, valid_tool_names)
    if not ok:
        return False, message
    transcripts, error = _read_transcripts(body, valid_tool_names)
    if transcripts is None:
        return False, error
    ok, message = _check_body_rules(body, canonical_version)
    if not ok:
        return False, message
    return True, (
        f"SKILL.md v{meta['hugr_skill_version']}: "
        f"{len(fm['description'])}-char desc, {len(body.splitlines())}-line body, "
        f"{len(transcripts)} transcripts, {len(meta['entry_tools'])} entry tools"
    )
