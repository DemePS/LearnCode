"""agent.clarify in isolation -- no session, no workspace, no FastAPI app, just the stateless model
call /start runs before ever creating one.

A model that keeps finding a new reason to ask would otherwise stall /start forever for a learner who
already answered in good faith: there is nothing else pushing it toward ready=True, since CLARIFY_SYSTEM_PROMPT
only ever advises the model, it doesn't bind it. CLARIFY_MAX_QUESTIONS is the deterministic ceiling that makes
"answer enough questions and you're through" true regardless of what any given model call decides."""

from __future__ import annotations

from app import agent


class _TextBlock:
    type = "text"

    def __init__(self, text: str) -> None:
        self.text = text


class _FakeResponse:
    def __init__(self, text: str) -> None:
        self.content = [_TextBlock(text)]


def _client_that_always_asks(calls: list[int]):
    class _Messages:
        def create(self, **kwargs):
            calls.append(1)
            return _FakeResponse('{"ready": false, "question": "Another one?"}')

    class _Client:
        messages = _Messages()

    return _Client()


def test_ready_is_forced_true_once_the_cap_is_reached(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(agent, "_get_client", lambda: _client_that_always_asks(calls))

    history = [{"question": "Which language?", "answer": "Python"},
               {"question": "Have you coded before?", "answer": "Yes, for a year"}]

    result = agent.clarify("build something cool", history)

    assert result == {"ready": True}
    assert calls == [], "the model must not even be asked once the cap is reached"


def test_the_model_still_gets_a_say_below_the_cap(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(agent, "_get_client", lambda: _client_that_always_asks(calls))

    result = agent.clarify("build something cool", [])

    assert result == {"ready": False, "question": "Another one?"}
    assert calls == [1]
