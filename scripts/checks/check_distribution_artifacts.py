"""Verify that Composer's source resources survive both distribution formats.

Template presence is checked exhaustively, including hidden templates. Primitive
specifications, evidence and catalog data are checked too, not just one canary.
This script uses the standard library and does not import or execute Composer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
import zipfile
from pathlib import Path

RESOURCE_SUFFIXES = {
    "adapt": {".tmpl"},
    "engine": {".json", ".yaml", ".yml", ".md"},
    "core": {".json", ".md", ".tla", ".cfg"},
    "primitives": {".json", ".md"},
    "modules": {".md"},
    "maintenance": {".md"},
    "docs": {".md", ".json", ".yaml", ".yml"},
    "specs": {".md", ".json", ".yaml", ".yml"},
    "benchmarks": {".md", ".json", ".yaml", ".yml"},
    "examples": {".md", ".json", ".yaml", ".yml"},
}

KIT_ENTRY_FILES = {
    "VERSION",
    "LICENSE",
    "LICENSES.md",
    "skill.toml",
    "manifest.yaml",
    "pyproject.toml",
    "install.sh",
    "requirements-mcp.txt",
    "requirements-apps.txt",
    ".github/workflows/ci.yml",
    ".github/workflows/install-docker.yml",
}

BUILD_OUTPUTS = {".venv", "__pycache__", "build", "dist", "node_modules", "_runs", "_evidence"}


def expected_resources(source: Path) -> set[str]:
    resources = {
        path.relative_to(source).as_posix()
        for package, suffixes in RESOURCE_SUFFIXES.items()
        for path in (source / package).rglob("*")
        if path.is_file() and path.suffix in suffixes and not BUILD_OUTPUTS.intersection(path.parts)
    }
    resources.update(path.name for path in source.glob("*.md") if path.is_file())
    for name in KIT_ENTRY_FILES:
        if not (source / name).is_file():
            raise RuntimeError(f"Source kit entry is missing: {name}")
    return resources | KIT_ENTRY_FILES


def wheel_resources(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        prefix = "hugr_composer/_kit/"
        return {
            name.removeprefix(prefix): hashlib.sha256(archive.read(name)).digest()
            for name in archive.namelist()
            if name.startswith(prefix) and not name.endswith("/")
        }


def sdist_resources(path: Path) -> dict[str, bytes]:
    with tarfile.open(path, "r:gz") as archive:
        # An sdist has one distribution-name/version directory at its root.
        result = {}
        for member in archive.getmembers():
            if not member.isfile() or "/" not in member.name:
                continue
            stream = archive.extractfile(member)
            if stream is None:
                raise RuntimeError(f"Unreadable archive member: {member.name}")
            name = member.name.split("/", 1)[1].removeprefix("hugr_composer/_kit/")
            result[name] = hashlib.sha256(stream.read()).digest()
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--wheel", required=True, type=Path, action="append")
    parser.add_argument("--sdist", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.resolve()
    expected = expected_resources(source)
    if not expected or not any(name.endswith("/.dockerignore.tmpl") for name in expected):
        raise RuntimeError("Source inventory is empty or missing the hidden Docker template")
    archives = [(args.sdist, sdist_resources(args.sdist))]
    archives += [(wheel, wheel_resources(wheel)) for wheel in args.wheel]
    source_hashes = {
        name: hashlib.sha256((source / name).read_bytes()).digest() for name in expected
    }
    for path, actual in archives:
        missing = expected - actual.keys()
        if missing:
            sample = "\n".join(sorted(missing)[:30])
            raise RuntimeError(f"{path.name} omits {len(missing)} runtime resources:\n{sample}")
        changed = [name for name, digest in source_hashes.items() if actual[name] != digest]
        if changed:
            sample = "\n".join(sorted(changed)[:30])
            raise RuntimeError(
                f"{path.name} contains {len(changed)} stale/changed resources:\n{sample}"
            )
    sys.stdout.write(
        json.dumps(
            {
                "resources_checked": len(expected),
                "archives": [str(path) for path, _ in archives],
                "templates_checked": sum(name.endswith(".tmpl") for name in expected),
                "source_bytes_match": True,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
