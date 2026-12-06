"""Planning a blast-radius query must never execute the target application."""

from pathlib import Path

import pytest

from adapt.contracts import ToolInput
from adapt.operate.blast_radius import blast_radius


@pytest.mark.parametrize("dry_run", [True, False])
def test_planning_and_invalid_input_leave_project_untouched(tmp_path: Path, dry_run: bool) -> None:
    app = tmp_path / "app"
    (app / "models").mkdir(parents=True)
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "models" / "base.py").write_text("class Base: pass\n", encoding="utf-8")
    (app / "main.py").write_text(
        "from pathlib import Path\n"
        "Path('application-was-imported').write_text('side effect')\n"
        "class App: routes = []\n"
        "app = App()\n",
        encoding="utf-8",
    )
    before = {
        str(p.relative_to(tmp_path)): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()
    }
    target = "app/models/base.py::Base" if dry_run else ""

    result = blast_radius(ToolInput(project_dir=str(tmp_path), dry_run=dry_run), target=target)

    assert result.status == ("success" if dry_run else "error")
    after = {
        str(p.relative_to(tmp_path)): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()
    }
    assert after == before
