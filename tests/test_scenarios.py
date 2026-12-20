"""The tricky questions of docs/SCENARIOS.md: one test each, the same command lines `python -m zip321 scenarios` runs."""

from pathlib import Path

import pytest

from zip321 import scenarios
from zip321.cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("s", scenarios.SCENARIOS, ids=[s.id for s in scenarios.SCENARIOS])
def test_scenario(s):
    ok, out = scenarios.run(s)
    assert ok, out


def test_fifteen_distinct_questions():
    ids = [s.id for s in scenarios.SCENARIOS]
    assert len(ids) == 15 == len(set(ids)) == len({s.question for s in scenarios.SCENARIOS})


def test_doc_is_generated_from_the_list():
    assert (ROOT / "docs" / "SCENARIOS.md").read_text(encoding="utf-8") == scenarios.markdown()


def test_one_command_all_pass(capsys):
    assert main(["scenarios"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == f"{len(scenarios.SCENARIOS)}/{len(scenarios.SCENARIOS)} PASS"


def test_readme_points_to_it():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "python -m zip321 scenarios" in readme and "docs/SCENARIOS.md" in readme


def test_a_broken_answer_fails():
    s = scenarios.SCENARIOS[3]
    wrong = scenarios.Scenario(s.id, s.question, s.answer, s.runs, 0, s.expect)
    assert not scenarios.run(wrong)[0]
