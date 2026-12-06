"""A supported license label must still match the license actually shipped."""

from pathlib import Path

import pytest

from engine.audit.contract_rules._skill_license import check_skill_license


def test_composer_fsl_identifier_matches_repository_license() -> None:
    license_file = Path(__file__).resolve().parents[2] / "LICENSE"
    ok, message = check_skill_license("FSL-1.1-ALv2", license_file)
    assert ok, message


@pytest.mark.parametrize(
    "header",
    [
        "# Functional Source License, Version 1.1, MIT Future License",
        "# Functional Source License, Version 1.0, ALv2 Future License",
        "# MIT License\nFSL-1.1-ALv2 is mentioned here but is not this license.",
        "# Apache License, Version 2.0",
    ],
)
def test_fsl_label_rejects_another_license(tmp_path: Path, header: str) -> None:
    license_file = tmp_path / "LICENSE"
    license_file.write_text(header, encoding="utf-8")
    ok, message = check_skill_license("FSL-1.1-ALv2", license_file)
    assert not ok
    assert "does not match" in message


def test_known_license_still_requires_the_license_file(tmp_path: Path) -> None:
    ok, message = check_skill_license("FSL-1.1-ALv2", tmp_path / "missing")
    assert not ok
    assert "LICENSE file missing" in message


def test_unsupported_identifiers_still_fail(tmp_path: Path) -> None:
    ok, message = check_skill_license("FSL-invented", tmp_path / "missing")
    assert not ok
    assert "not in the supported SPDX identifier set" in message
