"""Exercise the emitted audit CLI without invoking a network scanner."""

from __future__ import annotations

import importlib.util
import logging
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

from generators.security_scan.security_scan import generate_security_scan


def _emit_and_import(project: Path) -> tuple[Path, ModuleType]:
    generate_security_scan(str(project), include_dependabot=False, include_trivy=False)
    script = project / "scripts" / "audit_deps.py"
    spec = importlib.util.spec_from_file_location("generated_audit_deps", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return script, module


def test_import_does_not_configure_application_logging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure = Mock()
    monkeypatch.setattr(logging, "basicConfig", configure)

    _emit_and_import(tmp_path)

    configure.assert_not_called()


def test_missing_lock_cli_has_actionable_error_and_nonzero_exit(tmp_path: Path) -> None:
    script, _ = _emit_and_import(tmp_path)

    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert result.stdout == ""
    assert "ERROR:" in result.stderr
    assert "requirements.lock not found" in result.stderr
    assert "pip-compile" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(("returncode", "writes_report"), [(0, True), (1, True), (2, False)])
def test_audit_preserves_exit_status_without_logging_raw_scanner_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    returncode: int,
    writes_report: bool,
) -> None:
    _, module = _emit_and_import(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "requirements.lock").write_text("fixture-package==1.0\n", encoding="utf-8")
    sensitive_output = "PRIVATE_SCANNER_OUTPUT_MUST_NOT_ENTER_LOGS"
    commands: list[list[str]] = []

    def run_audit(cmd, *, capture_output, text, check):
        assert capture_output is True
        assert text is True
        assert check is False
        commands.append(cmd)
        if writes_report:
            report = tmp_path / "pip-audit-report.json"
            report.write_text('{"dependencies": []}\n', encoding="utf-8")
        return subprocess.CompletedProcess(
            cmd,
            returncode,
            stdout=sensitive_output,
            stderr=sensitive_output,
        )

    monkeypatch.setattr(module.subprocess, "run", run_audit)
    with caplog.at_level(logging.INFO, logger=module.logger.name):
        actual_returncode = module.main()

    captured = capsys.readouterr()
    assert actual_returncode == returncode
    assert len(commands) == 1
    assert "Running: pip-audit -r requirements.lock" in caplog.text
    assert "--output pip-audit-report.json" in caplog.text
    assert sensitive_output not in caplog.text + captured.out + captured.err
    assert captured.out == ""
    if returncode:
        assert f"exited with status {returncode}" in caplog.text
        assert "No known vulnerabilities found" not in caplog.text
    else:
        assert "No known vulnerabilities found" in caplog.text
    if not writes_report:
        assert "No JSON report was produced" in caplog.text
        assert "Rerun the command above" in caplog.text


@pytest.mark.parametrize(
    ("error", "expected_status", "action"),
    [
        (FileNotFoundError("PRIVATE_EXECUTION_DETAIL"), 127, "Install it"),
        (PermissionError(13, "PRIVATE_EXECUTION_DETAIL"), 126, "Check the executable"),
    ],
)
def test_execution_failure_is_actionable_without_echoing_exception_details(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: OSError,
    expected_status: int,
    action: str,
) -> None:
    _, module = _emit_and_import(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "requirements.lock").write_text("fixture-package==1.0\n", encoding="utf-8")
    monkeypatch.setattr(module.subprocess, "run", Mock(side_effect=error))

    with caplog.at_level(logging.INFO, logger=module.logger.name):
        actual_status = module.main()

    assert actual_status == expected_status
    assert "Running: pip-audit" in caplog.text
    assert action in caplog.text
    assert "PRIVATE_EXECUTION_DETAIL" not in caplog.text
