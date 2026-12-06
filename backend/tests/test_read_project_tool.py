"""agent.py's read_project tool: the floating help widget's own window into the database (see
ASK_TOOLS and tool_read_project's docstring), so a side question can look up the actual stored
roadmap/exercises instead of trusting the resumed conversation's own memory of them.

Exercised directly, like test_github_lookup.py exercises its own tools: the mock agent server
(_mock_agent_server.py) never actually runs model-driven tool calls, so a route-level test could never
reach this function at all."""

from __future__ import annotations

import json
from contextlib import contextmanager

from app import agent


def test_no_session_attached_is_reported_rather_than_guessed(store):
    """Outside _ask_session (e.g. a stray call this app never makes), there is no session id to read
    from -- this must say so, not raise or silently read someone else's last-set session."""
    assert agent.tool_read_project(what="roadmap") == "No project is attached to this question."


def test_roadmap_comes_back_as_the_actually_stored_page(store, user_factory):
    uid = user_factory("alice", 1)
    sid = store.new_session_id()
    store.create_session(sid, uid, "learn FastAPI")
    store.save_page(sid, {"title": "Build a tiny URL shortener", "blocks": [{"type": "roadmap"}]})

    with agent._ask_session(sid):
        result = agent.tool_read_project(what="roadmap")

    assert json.loads(result)["title"] == "Build a tiny URL shortener"


def test_an_unknown_sessions_roadmap_says_so(store):
    with agent._ask_session("no-such-session"):
        assert agent.tool_read_project(what="roadmap") == "This project has no roadmap yet."


def test_exercise_list_is_every_stored_exercises_title_and_open_action(store, user_factory):
    uid = user_factory("alice", 1)
    sid = store.new_session_id()
    store.create_session(sid, uid, "learn FastAPI")
    store.save_pages(
        sid,
        [
            {"title": "Exercise 1: Data model", "open_action": "open_ex1", "blocks": []},
            {"title": "Exercise 2: Base62 encoder", "open_action": "open_ex2", "blocks": []},
        ],
        ["open_ex1", "open_ex2"],
    )

    with agent._ask_session(sid):
        result = json.loads(agent.tool_read_project(what="exercise_list"))

    assert {(r["title"], r["open_action"]) for r in result} == {
        ("Exercise 1: Data model", "open_ex1"),
        ("Exercise 2: Base62 encoder", "open_ex2"),
    }


def test_one_exercise_by_its_open_action(store, user_factory):
    uid = user_factory("alice", 1)
    sid = store.new_session_id()
    store.create_session(sid, uid, "learn FastAPI")
    store.save_pages(
        sid,
        [{"title": "Exercise 1: Data model", "open_action": "open_ex1",
          "blocks": [{"type": "markdown", "content": "class Link: ..."}]}],
        ["open_ex1"],
    )

    with agent._ask_session(sid):
        found = json.loads(agent.tool_read_project(what="exercise", open_action="open_ex1"))
        missing = agent.tool_read_project(what="exercise", open_action="open_ex9")
        no_id = agent.tool_read_project(what="exercise")

    assert found["title"] == "Exercise 1: Data model"
    assert missing == "No exercise stored under 'open_ex9'."
    assert no_id == 'open_action is required when what="exercise".'


def test_an_unrecognised_what_is_reported_rather_than_crashing(store):
    with agent._ask_session("whatever"):
        result = agent.tool_read_project(what="feedback")
    assert "Unknown what='feedback'" in result


def test_asks_own_exchange_is_never_left_in_the_shared_conversation_file(store, monkeypatch, tmp_path):
    """run_turn resumes the same persisted conversation ask() does (see ask()'s docstring): if a tool
    call ask() made (read_project) stayed in it, the next run_turn would see it in its own history and
    try it again even though its own turn never offers it -- the bug this restore fixes."""
    conversation_file = tmp_path / "conversation.json"
    conversation_file.write_text('{"before": true}')

    class _FakeSession:
        pass

    fake_sess = _FakeSession()
    fake_sess.conversation_file = conversation_file

    @contextmanager
    def fake_agent_session(workspace, ui, tools, resume):
        yield fake_sess

    def fake_streamed_send(ui, message):
        conversation_file.write_text('{"after": "whatever this call wrote"}')
        ui.final_text = "the answer"
        return True

    monkeypatch.setattr(agent, "_agent_session", fake_agent_session)
    monkeypatch.setattr(agent, "_streamed_send", fake_streamed_send)

    workspace = store.workspaces_dir() / "ask-restore"
    workspace.mkdir(parents=True, exist_ok=True)

    answer = agent.ask(workspace, "why?", {})

    assert answer == "the answer"
    assert conversation_file.read_text() == '{"before": true}'
