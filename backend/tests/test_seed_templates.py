"""app/seed_templates.py: loading the committed template fixtures into the database at startup.

Each test builds its own tiny fixture directory rather than depending on the real generated ones in
app/template_fixtures/, so this suite never needs a model call and never touches the real content."""

from __future__ import annotations

import json

import pytest

from app import seed_templates, store, templates

PAGE = {
    "title": "Learn seeding",
    "blocks": [
        {
            "type": "roadmap",
            "items": [{"id": "1", "title": "Step 1", "summary": "First", "open_action": "ex1"}],
        },
    ],
}

EXERCISE = {
    "title": "Step 1",
    "blocks": [{"type": "markdown", "content": "Body"}],
    "open_action": "ex1",
}


def _write_fixture(fixtures_dir, slug: str, session_id: str, objective: str, with_workspace: bool = True):
    out_dir = fixtures_dir / slug
    out_dir.mkdir(parents=True)
    pages = [{"action": "ex1", "page": EXERCISE}, {"action": "", "page": PAGE}]
    (out_dir / "pages.json").write_text(json.dumps(pages), encoding="utf-8")
    (out_dir / "meta.json").write_text(json.dumps({"objective": objective}), encoding="utf-8")
    if with_workspace:
        workspace = out_dir / "workspace"
        workspace.mkdir()
        (workspace / "README.md").write_text("hello", encoding="utf-8")
    return session_id


@pytest.fixture()
def fixtures_dir(tmp_path, monkeypatch):
    root = tmp_path / "fixtures"
    root.mkdir()
    monkeypatch.setattr(seed_templates, "FIXTURES_DIR", root)
    return root


def test_seed_creates_the_session_pages_and_workspace(database, data_dir, fixtures_dir, monkeypatch):
    session_id = store.new_session_id()
    _write_fixture(fixtures_dir, "test-seed", session_id, "Learn to seed")
    monkeypatch.setitem(templates.TEMPLATES, "test-seed", {"session_id": session_id, "level": "Test"})

    seed_templates.seed_templates()

    row = store.get_session(session_id)
    assert row is not None
    assert row.objective == "Learn to seed"
    assert row.title == "Learn seeding"  # picked up from the roadmap page, same as any real turn
    assert [e["open_action"] for e in store.exercises(session_id)] == ["ex1"]
    assert (store.workspace_for(session_id) / "README.md").read_text(encoding="utf-8") == "hello"


def test_seed_is_idempotent(database, data_dir, fixtures_dir, monkeypatch):
    session_id = store.new_session_id()
    _write_fixture(fixtures_dir, "test-seed", session_id, "Learn to seed")
    monkeypatch.setitem(templates.TEMPLATES, "test-seed", {"session_id": session_id, "level": "Test"})

    seed_templates.seed_templates()
    seed_templates.seed_templates()

    with_db = store.get_session(session_id)
    assert with_db is not None
    assert len(store.exercises(session_id)) == 1  # not doubled


def test_seed_skips_a_template_with_no_fixture_yet(database, data_dir, fixtures_dir, monkeypatch):
    """A template declared in TEMPLATES before its fixture is generated/committed must not crash
    startup -- list_templates already skips it the same way (no row to read)."""
    monkeypatch.setitem(
        templates.TEMPLATES, "not-generated-yet", {"session_id": store.new_session_id(), "level": "Test"}
    )

    seed_templates.seed_templates()  # must not raise

    info = templates.TEMPLATES["not-generated-yet"]
    assert store.get_session(info["session_id"]) is None


def test_seed_without_a_workspace_folder_still_seeds_the_pages(database, data_dir, fixtures_dir, monkeypatch):
    session_id = store.new_session_id()
    _write_fixture(fixtures_dir, "test-seed", session_id, "Learn to seed", with_workspace=False)
    monkeypatch.setitem(templates.TEMPLATES, "test-seed", {"session_id": session_id, "level": "Test"})

    seed_templates.seed_templates()

    assert store.get_session(session_id) is not None
