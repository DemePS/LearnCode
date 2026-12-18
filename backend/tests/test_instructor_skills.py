"""This app's own situational teaching guidance, under app/skills/ -- handed to seedagent's own
load_skill mechanism through AGENT_SKILLS_DIR (see agent.py's import-time setdefault), rather than a
second, custom skill-loading tool. Exercised through seedagent.skills directly, the same way
test_github_lookup.py exercises github_lookup's own tools, since no route-level test drives a real,
model-controlled load_skill call."""

from __future__ import annotations

from pathlib import Path

from app import agent
from seedagent import skills as seedagent_skills


def test_agent_import_points_seedagent_at_this_apps_skills_dir():
    import os

    assert Path(os.environ["AGENT_SKILLS_DIR"]) == Path(__file__).parent.parent / "app" / "skills"


def test_load_skill_is_offered_to_the_instructor():
    assert "load_skill" in agent.INSTRUCTOR_TOOLS


def test_both_skill_folders_are_discovered_with_a_real_description():
    discovered = seedagent_skills.discover_skills()

    for name in ("persistence-and-migrations", "pre-commit-history-workflow"):
        assert name in discovered, f"{name} not discovered under AGENT_SKILLS_DIR"
        header = seedagent_skills.read_skill_header(discovered[name])
        assert header.get("name") == name
        assert header.get("description"), f"{name}'s SKILL.md has no description -- it won't be listed"


def test_persistence_skills_full_body_covers_orm_and_migrations():
    # Not tool_load_skill itself: it calls state.ui.status(), which needs a real session's UI attached
    # (see CaptureUI) -- this app never calls it directly either, only through the model's own
    # load_skill tool call inside a real turn. Reading the file straight is enough to check the
    # content made it into app/skills/ correctly.
    discovered = seedagent_skills.discover_skills()
    body = discovered["persistence-and-migrations"].read_text(encoding="utf-8")
    assert "ORM" in body
    assert "migration" in body.lower()
