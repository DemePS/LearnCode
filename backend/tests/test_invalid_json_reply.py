"""A model reply that completed normally but whose JSON is invalid: a long page's markdown content
holds a `"` or `\\` the model forgot to escape, which is enough to break `json.loads` partway through
the object (classically "Expecting ',' delimiter" right after the string that ended early).

Unlike test_malformed_reply.py's symptom (the SDK itself cannot assemble the streamed tool call, so
there is no message at all), this reply did complete: the full, broken text is sitting right there in
`ui.final_text`, and seedagent has already appended it to the conversation as the turn's last message.
The fix asks the model to resend that same content as valid JSON, in the same still-open session,
rather than throwing it away and asking for the page from nothing -- these tests pin that it recovers
without a second model call seeing it, and that it still fails safely (one retry, not a loop) when the
resend is no better.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app import agent

PAGE = {"title": "Recovered", "blocks": [{"type": "markdown", "content": "Second try worked."}]}

# An unescaped `"` inside the markdown content -- the real-world shape of the bug (see the two
# production error pages this was diagnosed from): the string value ends early, and the parser then
# chokes on whatever follows, with exactly this message.
BROKEN_PAGE_JSON = (
    '{"title": "Step 8", "blocks": [{"type": "markdown", '
    '"content": "Open the "config.json" file"}]}'
)


def _events(blocks: list[tuple[str, dict]]) -> bytes:
    return "".join(f"event: {name}\ndata: {json.dumps(body)}\n\n" for name, body in blocks).encode()


def _text_page(text: str) -> bytes:
    """One complete streamed message whose only content is `text`."""
    return _events([
        ("message_start", {"type": "message_start", "message": {
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-test",
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 0},
        }}),
        ("content_block_start", {"type": "content_block_start", "index": 0,
                                 "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                 "delta": {"type": "text_delta", "text": text}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta",
                           "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                           "usage": {"output_tokens": 20}}),
        ("message_stop", {"type": "message_stop"}),
    ])


@pytest.fixture()
def claude(monkeypatch):
    """A real Anthropic client on a fake transport, plus the real seedagent session."""
    import anthropic
    from seedagent import config, session as session_module

    holder: dict = {}

    def fake_client():
        transport = httpx.MockTransport(lambda request: holder["handler"](request))
        return anthropic.Anthropic(api_key="test-key", base_url="https://api.test",
                                   http_client=httpx.Client(transport=transport))

    monkeypatch.setattr(config, "_get_client", fake_client)
    monkeypatch.setattr(session_module, "_get_client", fake_client)

    def install(handler):
        holder["handler"] = handler

    return install


@pytest.fixture(autouse=True)
def real_seedagent_session(tmp_path, monkeypatch):
    """Undo the process-wide mock the route tests install, and keep memory writes in tmp_path."""
    from seedagent import config, memory, session as session_module

    import _mock_agent_server

    home = tmp_path / "memory"
    home.mkdir()
    monkeypatch.setattr(config, "MEMORY_HOME", home)
    monkeypatch.setattr(session_module, "MEMORY_HOME", home)
    monkeypatch.setattr(config, "MEMORY_UPDATES", False)
    monkeypatch.setattr(memory, "MEMORY_UPDATES", False)
    monkeypatch.setattr(agent, "MEMORY_UPDATES", False, raising=False)

    _mock_agent_server.uninstall()
    yield
    _mock_agent_server.install()


def test_invalid_json_is_repaired_without_a_fresh_page(store, claude):
    """The whole point: a broken-but-complete reply must not cost the learner the turn, or get
    replaced by a differently-written page -- the second call recovers the same content."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  content=_text_page(BROKEN_PAGE_JSON))
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=_text_page(json.dumps(PAGE)))

    claude(handler)
    workspace = store.workspaces_dir() / "json-repair"
    workspace.mkdir(parents=True, exist_ok=True)

    result = agent.run_turn(workspace, "propose the roadmap", resume=False)

    assert len(calls) == 2, "the invalid JSON was not sent back for repair"
    assert result.page["title"] == "Recovered", result.page


def test_a_healthy_json_reply_is_never_sent_back_for_repair(store, claude):
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=_text_page(json.dumps(PAGE)))

    claude(handler)
    workspace = store.workspaces_dir() / "json-healthy"
    workspace.mkdir(parents=True, exist_ok=True)

    result = agent.run_turn(workspace, "propose the roadmap", resume=False)

    assert len(calls) == 1
    assert result.page["title"] == "Recovered"


def test_a_repair_that_is_still_invalid_falls_back_to_the_error_page_once(store, claude):
    """The retry is spent once, not looped: a second bad reply must still end the turn with a page
    the learner can act on, not hang resending forever."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=_text_page(BROKEN_PAGE_JSON))

    claude(handler)
    workspace = store.workspaces_dir() / "json-still-broken"
    workspace.mkdir(parents=True, exist_ok=True)

    result = agent.run_turn(workspace, "propose the roadmap", resume=False)

    assert len(calls) == 2, "exactly one repair attempt, not a retry loop"
    assert result.page["_error"] is True
    assert result.page["title"] == "Something went wrong"
    blocks = result.page["blocks"]
    actions = next(b for b in blocks if b.get("type") == "actions")
    assert actions["items"] == [{"action": "retry", "label": "Try again", "style": "primary"}]


def test_reemit_as_valid_json_asks_in_the_same_session_and_parses_the_resend(monkeypatch):
    """A direct unit test of the helper itself: it must send a message describing the parse error,
    and return whatever the resend actually parses to -- not the original broken text."""
    sent: list[str] = []

    def fake_streamed_send(ui, message):
        sent.append(message)
        ui.final_text = json.dumps(PAGE)
        return True

    monkeypatch.setattr(agent, "_streamed_send", fake_streamed_send)

    ui = agent.CaptureUI()
    ui.final_text = BROKEN_PAGE_JSON
    try:
        agent._extract_json(ui.final_text)
        pytest.fail("the fixture JSON should actually be invalid")
    except json.JSONDecodeError as e:
        error = e

    page = agent._reemit_as_valid_json(ui, error)

    assert page == PAGE
    assert len(sent) == 1
    assert str(error) in sent[0]
