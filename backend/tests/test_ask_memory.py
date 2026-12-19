"""agent.ask()'s own memory (store.ask_history/save_ask_exchange): a question answered via the
floating help widget is never left in seedagent's own conversation file (see
test_read_project_tool.py's test_asks_own_exchange_is_never_left_in_the_shared_conversation_file), so
without this the side channel would have no memory of its own at all -- see AskExchange's own
docstring in db.py and ask()'s own docstring in agent.py.

Exercised the same way test_asks_own_exchange_is_never_left_in_the_shared_conversation_file is: a fake
_agent_session/_streamed_send, since the mock agent server never runs model-driven turns."""

from __future__ import annotations

from contextlib import contextmanager

from app import agent


def _fake_session(monkeypatch, *, answer: str = "the answer"):
    """Wires _agent_session/_streamed_send to answer `answer` without a real model call, capturing
    every message _streamed_send was sent to on `sent`."""
    sent: list[str] = []

    class _FakeSession:
        conversation_file = None

    @contextmanager
    def fake_agent_session(workspace, ui, tools, resume):
        yield _FakeSession()

    def fake_streamed_send(ui, message):
        sent.append(message)
        ui.final_text = answer
        return True

    monkeypatch.setattr(agent, "_agent_session", fake_agent_session)
    monkeypatch.setattr(agent, "_streamed_send", fake_streamed_send)
    return sent


def test_a_second_question_sees_the_first_as_history(store, user_factory, monkeypatch):
    uid = user_factory("alice", 1)
    sid = store.new_session_id()
    store.create_session(sid, uid, "learn fastapi")
    workspace = store.workspaces_dir() / sid
    workspace.mkdir(parents=True, exist_ok=True)

    sent = _fake_session(monkeypatch, answer="first answer")
    first = agent.ask(workspace, "what is dependency injection?", {})
    assert first == "first answer"
    assert "Earlier questions" not in sent[0], "nothing to fold in yet on the very first question"

    sent2 = _fake_session(monkeypatch, answer="second answer")
    second = agent.ask(workspace, "can you give an example?", {})
    assert second == "second answer"
    assert "what is dependency injection?" in sent2[0]
    assert "first answer" in sent2[0]
    assert "can you give an example?" in sent2[0]


def test_each_exchange_is_persisted_for_later(store, user_factory, monkeypatch):
    uid = user_factory("alice", 1)
    sid = store.new_session_id()
    store.create_session(sid, uid, "learn fastapi")
    workspace = store.workspaces_dir() / sid
    workspace.mkdir(parents=True, exist_ok=True)

    _fake_session(monkeypatch, answer="42")
    agent.ask(workspace, "what is the answer?", {})

    assert store.ask_history(sid) == [("what is the answer?", "42")]


def test_a_failed_turn_is_not_remembered_as_an_exchange(store, user_factory, monkeypatch):
    """Nothing worth folding into a later question -- "sorry, try again" is not an answer."""
    uid = user_factory("alice", 1)
    sid = store.new_session_id()
    store.create_session(sid, uid, "learn fastapi")
    workspace = store.workspaces_dir() / sid
    workspace.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def failing_agent_session(workspace, ui, tools, resume):
        yield type("S", (), {"conversation_file": None})()

    def failing_streamed_send(ui, message):
        ui.final_text = ""
        ui.error_text = "network blip"
        return False

    monkeypatch.setattr(agent, "_agent_session", failing_agent_session)
    monkeypatch.setattr(agent, "_streamed_send", failing_streamed_send)

    answer = agent.ask(workspace, "what happened?", {})

    assert "try again" in answer.lower()
    assert store.ask_history(sid) == []
