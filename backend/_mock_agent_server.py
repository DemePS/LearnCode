"""Dev-only helper: monkeypatches seedagent.session so the FastAPI app can run (and be browser-tested)
without a live API key. Not part of the shipped app.

open_project takes a state.Session and binds it to the calling thread, and state.close_session drops
that binding -- this is what makes concurrent turns possible. This fake keeps none of that state -- it
accepts the session and ignores it -- but the argument has to be accepted here, or every test that
runs a turn would fail the moment the real signature changed."""

import json

from app import agent


class FakeSession:
    def open_project(self, workspace, ui, tools=None, system_prompt=None, resume=False, session=None):
        self.ui = ui
        self.session = session
        return workspace

    def send(self, message):
        # One of app.agent's per-exercise follow-ups (see _write_exercises) -- matched on its fixed
        # prefix before the generic "open_ex1"/"open_ex2" checks below, because the follow-up message
        # itself contains "open_action='open_ex1'" and would otherwise be mistaken for an action turn.
        if message.startswith("Now write the full exercise page"):
            if "open_action='open_ex1'" in message:
                page = {
                    "title": "Exercise 1: Data model",
                    "open_action": "open_ex1",
                    "blocks": [
                        {
                            "type": "markdown",
                            "content": "## models.py\n\n```python\nfrom dataclasses import dataclass\n\n\n"
                            "@dataclass\nclass Link:\n    original_url: str\n    code: str\n```\n\n"
                            "Run `python -c \"from models import Link\"` to check it imports cleanly.",
                        },
                        {
                            "type": "actions",
                            "items": [{"action": "open_ex2", "style": "primary"}],
                        },
                    ],
                }
            elif "open_action='open_ex2'" in message:
                page = {
                    "title": "Exercise 2: Base62 encoder",
                    "open_action": "open_ex2",
                    "blocks": [
                        {
                            "type": "markdown",
                            "content": "## encoding.py\n\n```python\ndef encode(n: int) -> str:\n"
                            "    digits = \"0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ\"\n"
                            "    out = \"\"\n    while n:\n        n, rem = divmod(n, 62)\n"
                            "        out = digits[rem] + out\n    return out or \"0\"\n```\n\n"
                            "Run `python -c \"from encoding import encode; print(encode(125))\"` and check "
                            "it prints a short code.\n\nNicely done -- that's the whole project!",
                        },
                        {
                            "type": "actions",
                            "items": [{"action": "show_roadmap", "style": "primary"}],
                        },
                    ],
                }
            else:
                page = {"title": "Unknown exercise", "blocks": [
                    {"type": "markdown", "content": "n/a"},
                    {"type": "actions", "items": [{"action": "show_roadmap"}]},
                ]}
        elif "roadmap" in message.lower():
            # A plain page, no {"roadmap": ..., "exercises": [...]} wrapper: the roadmap and its
            # exercises are now two separate conversation turns (see PAGE_SYSTEM_PROMPT), and
            # app.agent._write_exercises is what asks for each exercise next, one at a time.
            page = {
                "title": "Build a tiny URL shortener",
                "subtitle": "A scaled-down version of shlink/shlink",
                "blocks": [
                    {
                        "type": "markdown",
                        "content": "We'll build a small clone of **shlink/shlink**, a real open-source "
                        "URL shortener, one real component at a time.",
                    },
                    {
                        "type": "stat_row",
                        "stats": [{"label": "Exercises done", "value": "0 of 2"}],
                    },
                    {
                        "type": "roadmap",
                        "items": [
                            {
                                "id": "ex1",
                                "title": "Data model",
                                "summary": "Define the Link record (original_url, short code).",
                                "status": "available",
                                "open_action": "open_ex1",
                            },
                            {
                                "id": "ex2",
                                "title": "Base62 encoder",
                                "summary": "Turn an integer id into a short code.",
                                "status": "locked",
                                "open_action": "open_ex2",
                            },
                        ],
                    },
                ],
            }
        elif "open_ex1" in message:
            page = {
                "title": "Exercise 1: Data model",
                "open_action": "open_ex1",
                "blocks": [
                    {
                        "type": "markdown",
                        "content": "## models.py\n\n```python\nfrom dataclasses import dataclass\n\n\n"
                        "@dataclass\nclass Link:\n    original_url: str\n    code: str\n```",
                    },
                    {
                        "type": "actions",
                        "items": [{"action": "open_ex2", "style": "primary"}],
                    },
                ],
            }
        else:
            # Any action the store had nothing stored for (an id the model invented on the spot, or
            # one a test sends that was never one of the roadmap's own open_actions) falls through to
            # here -- a generic "continue the experience" reply, same shape as every other page.
            page = {
                "title": "Next step",
                "blocks": [
                    {"type": "markdown", "content": "Here's what's next."},
                    {"type": "actions", "items": [{"action": "show_roadmap", "style": "primary"}]},
                ],
            }
        self.ui.assistant_start()
        self.ui.assistant_text(json.dumps(page))
        self.ui.response_end("end_turn")
        return True


_fake = FakeSession()


# What this file replaces, kept so it can be put back. Importing it patches seedagent for the whole
# process, which is intended for the dev server (one fake, from start to finish) but leaks into any test
# running later in the same process -- tests that want the REAL loop would silently keep getting the fake.
# `uninstall()` restores the originals so those tests can run the library as it really is.
_PATCHED = {
    "open_project": agent.session.open_project,
    "send": agent.session.send,
    "close_session": agent.state.close_session,
}


def _apply(open_project, send, close_session) -> None:
    agent.session.open_project = open_project
    agent.session.send = send
    agent.state.close_session = close_session


_apply(_fake.open_project, _fake.send, lambda sess: None)


def uninstall() -> None:
    """Put seedagent's real functions back. Called by tests that need the genuine session."""
    _apply(_PATCHED["open_project"], _PATCHED["send"], _PATCHED["close_session"])


def install() -> None:
    """Put the fake back, undoing uninstall()."""
    _apply(_fake.open_project, _fake.send, lambda sess: None)
