"""app/templates.py: the public reference-roadmap endpoints and the guest-cookie "continue" flow.

The read routes take no auth dependency at all -- that is the point -- so LEARNCODE_AUTH=off here is
irrelevant to anything under test. Each test wires its own fake template into templates.TEMPLATES
rather than depending on the real generated fixtures, so this suite never needs a model call."""

from __future__ import annotations

import importlib
import sys

import pytest
from fastapi.testclient import TestClient

from app import db, store, templates

ROADMAP_PAGE = {
    "title": "Learn Testing",
    "blocks": [
        {
            "type": "roadmap",
            "items": [
                {"id": "1", "title": "Step 1", "summary": "First", "open_action": "ex1"},
                {"id": "2", "title": "Step 2", "summary": "Second", "open_action": "ex2"},
                {"id": "3", "title": "Step 3", "summary": "Third", "open_action": "ex3"},
                {"id": "4", "title": "Step 4", "summary": "Fourth", "open_action": "ex4"},
            ],
        },
    ],
}


def _exercise_page(action: str, title: str) -> dict:
    return {
        "title": title,
        "blocks": [{"type": "markdown", "content": f"Body of {title}"}],
        "open_action": action,
    }


@pytest.fixture()
def client(database, data_dir, monkeypatch):
    monkeypatch.setenv("LEARNCODE_AUTH", "off")
    if "app.main" not in sys.modules:
        importlib.import_module("_mock_agent_server")
    main = importlib.import_module("app.main")
    return TestClient(main.app)


@pytest.fixture()
def template_session(user_factory, monkeypatch):
    """A fake "test-template", with 4 exercises (3 free, 1 locked), wired into templates.TEMPLATES so
    the routes read it instead of the real generated fixtures."""
    system_user_id = user_factory("learncode-system", -2)
    session_id = store.new_session_id()
    store.create_session(session_id, system_user_id, "Learn testing, for real")
    store.save_page(session_id, ROADMAP_PAGE)
    store.save_pages(
        session_id,
        [_exercise_page(f"ex{i}", f"Step {i}") for i in range(1, 5)],
        [f"ex{i}" for i in range(1, 5)],
    )
    monkeypatch.setitem(
        templates.TEMPLATES, "test-template",
        {"session_id": session_id, "level": "Test level", "category": "Test category"},
    )
    monkeypatch.setattr(templates, "FREE_EXERCISES", 3)
    return session_id


def test_list_templates(client, template_session):
    response = client.get("/api/templates")
    assert response.status_code == 200
    by_slug = {t["slug"]: t for t in response.json()["templates"]}
    assert by_slug["test-template"]["objective"] == "Learn testing, for real"
    assert by_slug["test-template"]["level"] == "Test level"
    assert by_slug["test-template"]["category"] == "Test category"


def test_roadmap_is_public_and_shows_every_item(client, template_session):
    """Every item's title and summary, including the locked ones -- only a locked item's own full
    exercise page is gated, never its place on the roadmap."""
    response = client.get("/api/templates/test-template/roadmap")
    assert response.status_code == 200
    items = response.json()["page"]["blocks"][0]["items"]
    assert [i["open_action"] for i in items] == ["ex1", "ex2", "ex3", "ex4"]


def test_free_exercise_is_readable(client, template_session):
    response = client.get("/api/templates/test-template/exercises/ex1")
    assert response.status_code == 200
    assert response.json()["page"]["title"] == "Step 1"


def test_locked_exercise_is_refused(client, template_session):
    """Enforced here, server side -- the frontend hiding it is presentation, not the actual gate."""
    response = client.get("/api/templates/test-template/exercises/ex4")
    assert response.status_code == 403


def test_unknown_exercise_is_404_not_403(client, template_session):
    assert client.get("/api/templates/test-template/exercises/nope").status_code == 404


def test_unknown_template_is_404(client):
    assert client.get("/api/templates/nope/roadmap").status_code == 404
    assert client.get("/api/templates/nope/exercises/ex1").status_code == 404


def test_continue_copies_every_exercise_and_sets_a_cookie(client, template_session):
    """The copy carries the whole template, not just the free exercises -- it belongs to whoever
    claims it on sign-in, not to a signed-out visitor still gated by FREE_EXERCISES."""
    response = client.post("/api/templates/test-template/continue")
    assert response.status_code == 200
    new_id = response.json()["session_id"]
    assert new_id != template_session
    assert "learncode_guest" in response.cookies

    with db.session_scope() as s:
        pages = s.query(db.Page).filter(db.Page.session_id == new_id).all()
        new_row = s.get(db.LearnSession, new_id)
    assert len(pages) == 5  # 1 roadmap + 4 exercises
    assert new_row.guest_token_hash is not None
    assert new_row.objective == "Learn testing, for real"


def test_continue_twice_reuses_the_same_copy(client, template_session):
    """The same browser (the same guest cookie) asking twice before sign-in must not pile up
    duplicate projects."""
    first = client.post("/api/templates/test-template/continue")
    second = client.post("/api/templates/test-template/continue")
    assert first.json()["session_id"] == second.json()["session_id"]


def test_continue_for_an_unknown_template_is_404(client):
    assert client.post("/api/templates/nope/continue").status_code == 404
