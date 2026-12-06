"""A turn that fails because the account paying for the AI is out of credit.

Every other failure _error_page covers is worth retrying -- a malformed stream, an empty reply, a
network blip. This one isn't: the request is well-formed and will fail again, identically, until
someone tops up the account, so the page must not dangle a "Try again" button that can never work.
Drives the real seedagent loop against a fake HTTP transport that returns the actual error shape
Anthropic's API sends for this case, the same pattern test_malformed_reply.py uses.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app import agent


def _events(blocks: list[tuple[str, dict]]) -> bytes:
    return "".join(f"event: {name}\ndata: {json.dumps(body)}\n\n" for name, body in blocks).encode()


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


def _no_credit_response() -> httpx.Response:
    body = {"type": "error", "error": {
        "type": "invalid_request_error",
        "message": "Your credit balance is too low to access the Claude API. Please go to Plans & "
                    "Billing to upgrade or purchase credits.",
    }}
    return httpx.Response(400, headers={"content-type": "application/json"}, content=json.dumps(body))


def test_no_credit_gets_its_own_page_that_can_still_be_retried_later(store, claude):
    """The turn must not be retried automatically (it's not transient, see
    test_is_billing_error_matches_both_providers_wording), but the learner still needs a way back to a
    working page once someone tops up the account -- pulling the button entirely would leave them with
    no route back short of starting an unrelated new project."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return _no_credit_response()

    claude(handler)
    workspace = store.workspaces_dir() / "no-credit"
    workspace.mkdir(parents=True, exist_ok=True)

    result = agent.run_turn(workspace, "propose the roadmap", resume=False)

    assert len(calls) == 1, "a billing error is not transient -- it must not be retried like a bad stream"
    assert result.page["title"] == "The AI service is out of credit"
    assert result.page["_error"] is True
    blocks = result.page["blocks"]
    actions = next(b for b in blocks if b.get("type") == "actions")
    assert actions["items"] == [{"action": "retry", "label": "Try again", "style": "primary"}]
    assert "top" in blocks[0]["content"].lower() or "credit" in blocks[0]["content"].lower()


def test_is_billing_error_matches_both_providers_wording():
    assert agent._is_billing_error(
        "Your Anthropic account has no credit left (HTTP 400): add credit at console.anthropic.com "
        "(Plans & Billing), then retry. Details: Your credit balance is too low ..."
    )
    assert agent._is_billing_error("The request was refused (HTTP 402): Insufficient Balance")
    assert not agent._is_billing_error("Too many requests (HTTP 429): the account's rate limit is reached")


def test_ask_reports_billing_errors_without_promising_a_retry(store, claude, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return _no_credit_response()

    claude(handler)
    workspace = store.workspaces_dir() / "ask-no-credit"
    workspace.mkdir(parents=True, exist_ok=True)

    answer = agent.ask(workspace, "why?", {})

    assert "try again in a moment" not in answer.lower(), "that promise does not hold for a billing error"
    assert "credit" in answer.lower()
