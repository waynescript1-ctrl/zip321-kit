"""Dockerfile, docker-compose.yml and the CI job that builds them say what the README says.

The image is built and run by the `docker` job in .github/workflows/tests.yml; these tests only read
the files (no Docker needed).
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")


def _instructions():
    lines = re.sub(r"\\\n\s*", " ", DOCKERFILE).splitlines()
    return [ln.split(None, 1) for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def test_dockerfile_slim_python_non_root_tests_by_default():
    ins = _instructions()
    names = [i[0] for i in ins]
    base = dict(ins)["FROM"]
    assert re.fullmatch(r"python:3\.1[1-9]-slim", base), base
    assert int(base.split(":")[1].split("-")[0].split(".")[1]) >= 11  # pyproject: requires-python >=3.11
    user = [i[1] for i in ins if i[0] == "USER"]
    assert user == ["app"] and names.index("USER") > names.index("RUN", names.index("COPY"))
    assert "useradd" in DOCKERFILE and "chown -R app:app /app" in DOCKERFILE
    assert ins[-1] == ["CMD", '["python", "-m", "pytest", "-q"]']
    assert 'pip install --no-cache-dir -e ".[test]"' in DOCKERFILE


def test_dockerignore_keeps_what_the_tests_read():
    ignored = {ln.strip() for ln in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines() if ln.strip()}
    assert {".git", ".venv", "build"} <= ignored
    for needed in ("dist", "docs", "web", "tools", "adapters", "extension", ".github", "tests", "zip321"):
        assert needed not in ignored and f"/{needed}" not in ignored, needed


def _compose():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def test_compose_services():
    s = _compose()
    assert set(s) == {"test", "cli", "site", "mcp"}
    assert all(v["build"] == "." and v["image"] == "zip321-kit" for v in s.values())
    assert s["test"]["command"] == ["python", "-m", "pytest", "-q"]
    assert s["cli"]["entrypoint"] == ["python", "-m", "zip321"]
    assert s["site"]["ports"] == ["8000:8000"] and "web" in s["site"]["command"]
    assert (ROOT / "web" / "index.html").is_file()
    assert s["mcp"]["entrypoint"][:4] == ["python", "-m", "zip321", "mcp"] and s["mcp"]["stdin_open"] is True
    policy = s["mcp"]["entrypoint"][s["mcp"]["entrypoint"].index("--policy") + 1]
    assert (ROOT / policy).is_file()


def test_ci_builds_and_runs_the_image():
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    runs = "\n".join(st.get("run", "") for st in wf["jobs"]["docker"]["steps"])
    for cmd in ("docker compose build", "docker compose run --rm test", "docker compose run --rm cli conformance",
                "docker compose up -d site", 'docker run --rm zip321-kit id -u)" = "10001"'):
        assert cmd in runs, cmd


def test_readme_docker_section_matches_compose():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Local development (Docker)", 1)[1].split("\n## ", 1)[0]
    for name in _compose():
        assert re.search(rf"docker compose (run --rm (-T )?|up ){name}\b", section), name
    assert "http://localhost:8000" in section and "not built on the machine" in section
