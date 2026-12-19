"""The CI workflow is valid and runs what the README says."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"


def test_workflow_runs_readme_commands():
    wf = WORKFLOW.read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    testing = readme.split("## 6. Testing", 1)[1].split("## 7.", 1)[0]
    commands = [c.strip() for c in re.findall(r"^\s+(python -m [^\n#]+)$", testing, re.M)]
    assert "python -m pytest -q" in commands
    for cmd in commands:
        assert cmd in wf, cmd


def test_workflow_is_valid_yaml_with_push_trigger_and_python_matrix():
    yaml = pytest.importorskip("yaml")
    d = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = d.get("on", d.get(True))  # YAML 1.1 reads the key `on` as true
    assert "push" in on
    job = d["jobs"]["test"]
    assert {"3.11", "3.12", "3.13"} <= set(job["strategy"]["matrix"]["python"])
    runs = [s.get("run", "") for s in job["steps"]]
    assert any("pip install -e \".[test]\"" in r for r in runs)
    assert any(r.strip() == "python -m pytest -q" for r in runs)


def test_workflow_runs_on_linux_and_macos():
    yaml = pytest.importorskip("yaml")
    job = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["test"]
    matrix = job["strategy"]["matrix"]
    oses = set(matrix["os"]) | {i["os"] for i in matrix.get("include", [])}
    assert {"ubuntu-latest", "macos-latest"} <= oses
    assert job["runs-on"] == "${{ matrix.os }}"
