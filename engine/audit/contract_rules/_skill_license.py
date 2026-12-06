"""Supported SPDX identifiers and repository-license header checks."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

_spdx_known = frozenset(
    {
        "Apache-2.0",
        "FSL-1.1-ALv2",
        "MIT",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "MPL-2.0",
        "Unlicense",
        "CC0-1.0",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "Proprietary",
    }
)


def _gnu_sig(family: str, version: str, or_later: bool) -> Callable[[str], bool]:
    """Build a signature lambda for GPL/LGPL/AGPL variants.

    `family` is the license family header text (e.g.
    "gnu general public license"). `version` is the version
    string ("version 2", "version 3", "version 2.1"). The
    `or_later` flag distinguishes `-only` from `-or-later` —
    "or-later" LICENSE headers cite "(at your option) any
    later version"; "only" variants do not.
    """

    def check(t: str) -> bool:
        tl = t.lower()
        if family not in tl:
            return False
        if version not in tl[:800]:
            return False
        has_or_later = "any later version" in tl[:2000]
        return has_or_later if or_later else not has_or_later

    return check


_license_signatures: dict[str, Callable[[str], bool]] = {
    # https://spdx.org/licenses/FSL-1.1-ALv2.html
    "FSL-1.1-ALv2": lambda t: (
        t.lstrip("# \t\r\n")
        .lower()
        .startswith("functional source license, version 1.1, alv2 future license")
    ),
    "Proprietary": lambda t: "proprietary" in t.lower()[:400],
    "Apache-2.0": lambda t: "apache license" in t.lower() and "version 2.0" in t.lower()[:500],
    "MIT": lambda t: "mit license" in t.lower()[:400],
    "BSD-2-Clause": lambda t: "redistribution and use" in t.lower() and "bsd" in t.lower()[:400],
    "BSD-3-Clause": lambda t: "redistribution and use" in t.lower() and "bsd" in t.lower()[:400],
    "ISC": lambda t: "isc license" in t.lower()[:400],
    "MPL-2.0": lambda t: "mozilla public license" in t.lower()[:400],
    "Unlicense": lambda t: "unlicense" in t.lower()[:400],
    "CC0-1.0": lambda t: "cc0" in t.lower()[:400],
    # GPL family (4 variants)
    "GPL-2.0-only": _gnu_sig("gnu general public license", "version 2", or_later=False),
    "GPL-2.0-or-later": _gnu_sig("gnu general public license", "version 2", or_later=True),
    "GPL-3.0-only": _gnu_sig("gnu general public license", "version 3", or_later=False),
    "GPL-3.0-or-later": _gnu_sig("gnu general public license", "version 3", or_later=True),
    # LGPL family (4 variants)
    "LGPL-2.1-only": _gnu_sig("gnu lesser general public license", "version 2.1", or_later=False),
    "LGPL-2.1-or-later": _gnu_sig(
        "gnu lesser general public license", "version 2.1", or_later=True
    ),
    "LGPL-3.0-only": _gnu_sig("gnu lesser general public license", "version 3", or_later=False),
    "LGPL-3.0-or-later": _gnu_sig("gnu lesser general public license", "version 3", or_later=True),
    # AGPL family (2 variants)
    "AGPL-3.0-only": _gnu_sig("gnu affero general public license", "version 3", or_later=False),
    "AGPL-3.0-or-later": _gnu_sig("gnu affero general public license", "version 3", or_later=True),
}


def check_skill_license(license_val: object, license_file: Path) -> tuple[bool, str]:
    """Match supported metadata to the repository's license header."""
    if license_val is None:
        return True, ""
    if not isinstance(license_val, str) or not license_val.strip():
        return False, "SKILL.md frontmatter `license` must be a non-empty string when present"
    if license_val not in _spdx_known:
        return False, (
            f"SKILL.md license {license_val!r} is not in the supported SPDX identifier set. "
            f"Use one of {sorted(_spdx_known)}, or add an identifier and its header signature."
        )
    uncovered = _spdx_known - _license_signatures.keys()
    if uncovered:
        return (
            False,
            f"_license_signatures missing coverage for SPDX identifier(s) {sorted(uncovered)}",
        )
    if not license_file.exists():
        return False, (
            "repo-root LICENSE file missing — cannot validate SKILL.md "
            "`license` field against the real license text"
        )
    if not _license_signatures[license_val](license_file.read_text(encoding="utf-8")):
        return False, (
            f"SKILL.md license {license_val!r} does not match the repo-root "
            "LICENSE file header; align the metadata with the license actually shipped."
        )
    return True, ""
