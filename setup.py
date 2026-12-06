"""Build the Composer CLI with its kit in one private package directory.

The original kit uses paths relative to its source root. Preserving that
layout also preserves templates, primitive contracts, catalogs and audits.
No Git checkout, network access or code generation is required to build it.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

KIT_DIRECTORIES = (
    ".github",
    "adapt",
    "alembic",
    "app",
    "audit",
    "benchmark",
    "benchmarks",
    "bin",
    "core",
    "docs",
    "engine",
    "examples",
    "gateway",
    "generators",
    "helm",
    "infra",
    "maintenance",
    "mcp_tools",
    "meta",
    "modules",
    "packaging",
    "primitives",
    "scripts",
    "specs",
    "tests",
    "tools",
)
KIT_FILES = (
    ".gitignore",
    "LICENSE",
    "LICENSES.md",
    "Makefile",
    "VERSION",
    "ci.sh",
    "generate_cross_reference.py",
    "generate_tla_specs.py",
    "install.sh",
    "loader.py",
    "manifest.yaml",
    "mcp_server.py",
    "pre-commit-config.yaml",
    "provenance.json",
    "pyproject.toml",
    "requirements-apps.txt",
    "requirements-mcp.txt",
    "skill.toml",
    "trivy.yaml",
    "uv.lock",
    "gateway_config.yaml",
)
EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".hypothesis",
    "build",
    "dist",
    "node_modules",
    "_evidence",
    "_runs",
    "docs_site",
}


def kit_files() -> list[str]:
    """Enumerate source inputs identically in a checkout and in an sdist."""
    files = {name for name in KIT_FILES if Path(name).is_file()}
    files.update(path.as_posix() for path in Path(".").glob("*.md"))
    for directory in KIT_DIRECTORIES:
        for current, directories, names in os.walk(directory, followlinks=False):
            directories[:] = sorted(
                name
                for name in directories
                if name not in EXCLUDED_DIRS and not name.endswith(".egg-info")
            )
            for name in names:
                path = Path(current) / name
                if path.is_symlink() or name.endswith((".pyc", ".pyo", ".log")):
                    continue
                if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
                    continue
                files.add(path.as_posix())
    return sorted(files)


class BuildComposer(build_py):
    """Package kit files without leaking generic modules into site-packages."""

    def _kit_mapping(self) -> dict[str, str]:
        target = Path(self.build_lib) / "hugr_composer" / "_kit"
        return {str(target / name): name for name in kit_files()}

    def get_source_files(self) -> list[str]:
        return sorted(set(super().get_source_files()) | set(kit_files()))

    def get_outputs(self, include_bytecode: bool = True) -> list[str]:
        return sorted(set(super().get_outputs(include_bytecode)) | set(self._kit_mapping()))

    def get_output_mapping(self) -> dict[str, str]:
        return {**super().get_output_mapping(), **self._kit_mapping()}

    def run(self) -> None:
        super().run()
        if self.editable_mode:
            return
        target = Path(self.build_lib) / "hugr_composer" / "_kit"
        if target.exists():
            self.execute(shutil.rmtree, (target,), "Remove the previous private kit build")
        for destination, source in self._kit_mapping().items():
            self.mkpath(str(Path(destination).parent))
            self.copy_file(source, destination)


setup(cmdclass={"build_py": BuildComposer})
