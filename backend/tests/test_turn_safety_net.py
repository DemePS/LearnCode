"""run_turn's own safety net: a failure nobody anticipated must come back as an error page, not
escape as a raw exception -- that was an unhandled-exception-as-500 bug the same shape as the
AttributeError one run_turn's docstring already warns about for the failures it does anticipate
(an unparseable streamed reply, an empty reply, invalid page JSON).

A network error talking to the model is not actually such a failure: seedagent already catches that
itself and reports it through CaptureUI.error() (see agent.py's `if not ok:` branch), so it was never
what could escape. What this guards is anything upstream or downstream of that call that seedagent has
no opinion on -- opening the session itself (session.open_project, e.g. a failed git-backed workspace
setup) is where that most plausibly happens, so that is what is faked here."""

from __future__ import annotations

import pytest

from app import agent


@pytest.fixture()
def broken_session(monkeypatch):
    """Makes opening the agent's session blow up with something that is neither a ValueError nor a
    json.JSONDecodeError -- the two exceptions run_turn already knows how to turn into a page -- to
    stand in for whatever nobody has specifically anticipated yet."""
    from seedagent import session as session_module

    def boom(*args, **kwargs):
        raise RuntimeError("workspace is unreadable")

    monkeypatch.setattr(session_module, "open_project", boom)


def test_an_unanticipated_failure_still_returns_an_error_page(store, broken_session):
    """The whole point: run_turn's docstring promises every exit is a TurnResult, including the
    failures -- this is what used to break that promise for anything other than the specific
    exceptions it was written to expect."""
    workspace = store.workspaces_dir() / "unanticipated"
    workspace.mkdir(parents=True, exist_ok=True)

    result = agent.run_turn(workspace, "propose the roadmap", resume=False)

    assert isinstance(result, agent.TurnResult)
    assert "workspace is unreadable" in str(result.page), result.page
    actions = [b for b in result.page.get("blocks", []) if b.get("type") == "actions"]
    assert any(item.get("action") == "retry" for b in actions for item in b.get("items", [])), \
        "an unanticipated failure should still offer the learner a way to try again"
