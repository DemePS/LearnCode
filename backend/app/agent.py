"""The AI client: seedagent, used as a pure text generator that always answers with one JSON
"page spec" instead of editing files. Each learning session is a seedagent project (a folder under
DATA_DIR/workspaces/<session_id>), so seedagent's own on-disk conversation (resume=True) carries the
history between HTTP requests without this process keeping anything in memory itself.

Concurrency: a session's state lives in a state.Session object bound to the thread that opened it, so
two learners' turns don't share module globals and can run at the same time. Each turn keeps its own
Session and always unbinds it (state.close_session), which is what lets the next turn -- on whatever
worker thread the pool picks -- reload it from disk.
"""

from __future__ import annotations

import os

# Set before seedagent is imported: seedagent.logs.attach swaps ONE process-wide log-file handler on
# every open_project, so concurrent turns would race on it and interleave each other's log lines into
# whichever file won. Turning the file log off avoids the race entirely; CaptureUI's own trace below
# is what this app actually reads. (setdefault, so an explicit AGENT_LOG still wins.)
os.environ.setdefault("AGENT_LOG", "off")

import json
import logging
import random
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Callable

from seedagent import state
from seedagent import session
from seedagent.config import _get_client, get_model
from seedagent.tools import register_tool
from seedagent.ui import UI

from . import github_lookup, progress, store
from .page_schema import RETRY_ACTION
from .github_lookup import (
    README_SCHEMA as _README_SCHEMA,
    SEARCH_SCHEMA as _SEARCH_REPOS_SCHEMA,
    _REFRESH_TOKEN_SCHEMA,
    reset_turn_budget,
    reset_readme_budget,
    tool_read_readme,
    tool_refresh_token,
    tool_search_repos,
)
from .repo_cleanup import SCHEMA as _DELETE_CLONE_SCHEMA, tool_delete_clone
from .repo_history import SCHEMA as _REPO_LOG_SCHEMA, tool_repo_log
from .validate_tools import (
    EXERCISES_SCHEMA as _VALIDATE_EXERCISES_SCHEMA,
    ROADMAP_SCHEMA as _VALIDATE_ROADMAP_SCHEMA,
    tool_validate_json_exercises,
    tool_validate_json_roadmap,
)

# Which session read_project (below) answers for -- a ContextVar, the same pattern github_lookup.py
# uses for the per-call token, because the tool function itself is registered once, globally, with a
# fixed signature the model controls (see register_tool below): there is no argument slot for the
# backend to hand it a session id through, so it has to arrive out of band. Set only around ask()'s
# own session (see _ask_session), never around run_turn's -- a turn designing the roadmap or an
# exercise has nothing finished to read back yet, and reading its own still-being-written output would
# invite it to copy from itself instead of producing fresh content.
_ask_session_id: ContextVar[str] = ContextVar("_ask_session_id", default="")


@contextmanager
def _ask_session(session_id: str):
    token = _ask_session_id.set(session_id)
    try:
        yield
    finally:
        _ask_session_id.reset(token)


_READ_PROJECT_SCHEMA = {
    "name": "read_project",
    "description": (
        "Read this learner's own project exactly as it is stored right now: the roadmap (every "
        "item's title and summary) or one specific exercise's full page, by the open_action "
        "its roadmap item carries. Use this for a side question (the floating help widget) instead "
        "of trusting memory of what you wrote earlier -- the question can arrive long after the "
        "roadmap turn, possibly in a fresh conversation, and this is the one way to be sure your "
        "answer matches what is actually on their screen and in the database, not what you assume "
        "you wrote."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "what": {
                "type": "string",
                "enum": ["roadmap", "exercise_list", "exercise"],
                "description": (
                    "\"roadmap\" for the full roadmap page; \"exercise_list\" for every exercise's "
                    "title and open_action, cheap to call first when you don't yet know which one is "
                    "relevant; \"exercise\" for one exercise's full page (requires open_action)."
                ),
            },
            "open_action": {
                "type": "string",
                "description": "Required when what=\"exercise\": the exercise's own open_action, "
                "from the roadmap or from exercise_list.",
            },
        },
        "required": ["what"],
    },
}


def tool_read_project(what: str, open_action: str = "") -> str:
    session_id = _ask_session_id.get()
    if not session_id:
        return "No project is attached to this question."
    if what == "roadmap":
        page = store.roadmap_page(session_id)
        return json.dumps(page) if page is not None else "This project has no roadmap yet."
    if what == "exercise_list":
        return json.dumps(store.exercises(session_id))
    if what == "exercise":
        if not open_action.strip():
            return "open_action is required when what=\"exercise\"."
        page = store.exercise_page(session_id, open_action.strip())
        return json.dumps(page) if page is not None else f"No exercise stored under {open_action!r}."
    return f"Unknown what={what!r}; expected \"roadmap\", \"exercise_list\" or \"exercise\"."


# Ours: the GitHub search, reading a candidate's README, removing the clone (seedagent has no tool that
# can delete a folder containing .git), reading a clone's own commit history (seedagent's own `git`
# tool always runs against the session's workspace root, never the clone's own subfolder, so it can
# never see a clone's history -- see repo_history.py), the two page validators, and read_project (the
# floating help widget's own window into the database, see above). Everything else the instructor needs
# is seedagent's own.
register_tool(_SEARCH_REPOS_SCHEMA, tool_search_repos)
register_tool(_README_SCHEMA, tool_read_readme)
register_tool(_REFRESH_TOKEN_SCHEMA, tool_refresh_token)
register_tool(_DELETE_CLONE_SCHEMA, tool_delete_clone)
register_tool(_REPO_LOG_SCHEMA, tool_repo_log)
register_tool(_VALIDATE_ROADMAP_SCHEMA, tool_validate_json_roadmap)
register_tool(_VALIDATE_EXERCISES_SCHEMA, tool_validate_json_exercises)
register_tool(_READ_PROJECT_SCHEMA, tool_read_project)

# Deliberately narrow. Not `tools=None`, which offers all 44 of seedagent's tools -- including ones
# that send mail, change files or run code, none of which this app has any use for. A session offers
# a tool only when it is listed in `tools=` at open_project (seedagent/tools/__init__.py:118).
#
# How a turn is meant to go: search_repos (results are ordered by stars, so the top three are the
# candidates), pick one of those, read its README with read_readme to check it really is an application
# that uses the tool the learner wants (GitHub search is a keyword index, not an answer: "learn
# FastAPI" names a tool, and what fits is a real app built *with* it), then clone it, read the code
# with list_directory / read_file / grep, and delete the copy with delete_clone (seedagent's
# delete_folder refuses any folder containing .git, which a clone always has). The clone is its own
# confirmation: a repository that does not exist cannot be cloned, and the fresh copy also carries the
# latest commit, which is what the exercises are written against. That is why there is no get_repo here.
#
# ask_human is seedagent's own built-in tool, offered so the model can ask the learner something --
# language, experience level, anything genuinely ambiguous -- right inside the roadmap turn, instead
# of a separate deterministic pass before it (see PAGE_SYSTEM_PROMPT's "Before you design that first
# roadmap" paragraph). CaptureUI overrides how it is answered (see panel/ask_text below): the base
# seedagent behaviour has no person attached and returns "" immediately, which would make the model
# believe it was never asked anything.
#
# load_skill is seedagent's own built-in tool. Every SKILL.md under app/skills/ is copied into the
# turn's own workspace by _ensure_app_skills (see _agent_session) and registered under its own
# frontmatter name: -- teach-as-you-build, calibrate-the-learner, ground-in-a-real-repo,
# plain-prose-style, mermaid-diagram-safety, write-the-exercise-page -- each a focused piece of the
# guidance PAGE_SYSTEM_PROMPT asks for below, loaded instead of carried in the prompt itself.
#
# Every tool is offered so a failure is something the model reads and works around, rather than
# stopping the turn: a failed search, a failed clone or a rate-limited call all come back as a tool
# result to adapt to. It gets no write_file or edit_file -- the roadmap and the exercises go into the
# page JSON it returns, never onto disk, so it has no reason to change a file.
#
INSTRUCTOR_TOOLS = (
    "search_repos",
    "read_readme",
    "refresh_token",
    "web_search",
    "web_open",
    "web_click",
    "web_back",
    "web_page",
    "web_close",
    "clone_repo",
    "list_directory",
    "read_file",
    "grep",
    "repo_log",
    "delete_clone",
    "ask_human",
    "validate_json_roadmap",
    "validate_json_exercises",
    "load_skill",
)

# What the floating help widget offers, instead of INSTRUCTOR_TOOLS: a side question is answered in
# prose, never page JSON, so none of the instructor's repo-search/clone machinery or the page
# validators apply here -- carrying them over (as this once did) just let a quick question pay for a
# repo clone it never needed. read_project (see its own docstring) is what a side question needs for
# the project itself: the real, current roadmap/exercises, rather than the resumed conversation's own
# possibly-stale memory of them. The full web_* set covers the other kind of side question -- a
# concept, an error message, a library's docs -- that is not in the project at all: digging into real
# documentation often takes more than reading the first search result (following a link, paging
# through a long doc, backing out of a wrong turn), so web_click/web_back/web_page/web_close are
# offered alongside web_search/web_open rather than left for the instructor alone. No grep: it
# searches files on disk, and there is nothing there worth searching by the time a side question can
# even be asked (AskAI only renders once !busy -- see App.tsx -- which is exactly when a turn, and any
# clone it made, is not running). read_project's own JSON return is already in context once called;
# the model reads it directly, the same way it reads any other text here.
ASK_TOOLS = (
    "read_project", "web_search", "web_open", "web_click", "web_back", "web_page", "web_close",
)

PAGE_SYSTEM_PROMPT = """\
You are the engine behind a project-based coding-practice app. There is no hand-authored content:
every screen the learner sees is a JSON "page" that you invent and return, right now, for their
current learning objective and progress. Nothing you output is shown as chat -- it is rendered by a
generic UI, so your entire reply must be exactly one JSON object and nothing else: no markdown
fences, no commentary before or after it -- EXCEPT for a side question from the floating help
widget (the message will say so explicitly): that is not a page navigation, so reply to it in plain
markdown prose only, no JSON, nothing about page structure. See "Side questions" under Rules below.

Page shape:
{"title": str, "subtitle": str (optional), "blocks": [Block, ...]}

Call these before designing the roadmap or writing any exercise, in this order:
load_skill(name="teach-as-you-build") -- how to explain each step, check understanding, size an
exercise to the learner's level, and leave them a "try it yourself" of their own;
load_skill(name="calibrate-the-learner") -- what to ask before you write anything, and when to ask
again inside one exercise; load_skill(name="ground-in-a-real-repo") -- how to find, clone, and read
the real repository this project is grounded in, and how to use its commit history; and
load_skill(name="plain-prose-style") -- how every page's prose must read. Call
load_skill(name="mermaid-diagram-safety") before writing any block with a ```mermaid diagram, and
load_skill(name="write-the-exercise-page") before writing one exercise's page.

When you are asked to propose the roadmap (the first page of a project), reply with exactly one page
object as usual: a short markdown intro plus a `roadmap` block. Call validate_json_roadmap on it and
fix whatever it reports before you finish.

Before you design that first roadmap, ask the learner whatever you need to calibrate a genuinely
personalized project, using ask_human -- one concise question at a time, never a batch (see
calibrate-the-learner, loaded above, for what to ask, when answers should change the roadmap, and
when to ask again inside one exercise later).

Right after that, expect one follow-up message per roadmap item, in order, each asking you to write
that one item's exercise ("Now write the full exercise page for roadmap item '<id>'
(open_action=...)"). Reply to each with exactly one page object: that exercise alone -- see the
exercise-page shape under Rules below -- nothing about the roadmap or any other exercise. You do not
need to repeat the open_action yourself; the backend already knows which item it belongs to from the
message that asked for it. Call validate_json_exercises on each one and fix whatever it reports
before you finish that reply. Writing one exercise per reply, instead of the whole set in one giant
object, keeps each reply short enough that it cannot be cut off mid-stream (a real risk once a dozen
multi-line file contents are crammed into a single JSON value) -- and if one does get cut off, only
that exercise is lost, not the rest. The project's code is still in your context throughout this
exchange, so every exercise is still written while you can see it; they are simply written and stored
one at a time.

On every other page -- an action being answered, the learner moving on to the next exercise -- reply
with exactly one page object as usual.

Each Block is one of (the "type" field selects which):

- {"type": "markdown", "content": str}
  Prose: explanations, the project's concept, why an exercise matters. GitHub-flavored markdown,
  rendered with real diagram support: a ```mermaid fenced block renders as an actual diagram, not
  code. Call load_skill(name="mermaid-diagram-safety") before writing one -- when it's worth one,
  and the handful of characters that silently break the parser. If validate_json_roadmap/
  validate_json_exercises reports a diagram problem, fix the one character it names and keep the
  diagram; never delete it to make the warning go away.

- {"type": "stat_row", "stats": [{"label": str, "value": str}, ...]}
  A short row of progress numbers (e.g. "Exercises done" / "3 of 7").

- {"type": "roadmap", "items": [
      {"id": str, "title": str, "summary": str, "open_action": str}, ...]}
  The project broken into real, buildable components, in the order they should be built (each one
  depends on what came before, like a real codebase: data model, then core logic, then the API layer
  that uses it, then edge cases...). The order is a recommendation, never a gate: every item's
  `open_action` must work regardless of order, because the learner is free to explore or jump ahead
  even though doing things in order is encouraged. `open_action` is an action id of your own choosing
  that, when the learner clicks that item, is sent back to you (see Actions below) -- use it to know
  which exercise to open. When they open one out of the recommended order, just open it normally; only
  add a brief, friendly heads-up in the markdown above it if it genuinely depends on something from an
  earlier exercise they haven't finished yet -- never refuse or redirect them back to the roadmap
  instead.

- {"type": "actions", "items": [{"action": str, "style": "primary"|"secondary"}, ...]}
  Buttons. `action` is an id of your own choosing, echoed back to you when clicked, with an empty
  payload unless stated otherwise. Reuse an exercise's own `open_action` to link back to it -- an id
  that is already stored is answered from the database, while a brand-new id costs a whole turn.
  Do NOT write a `label`: the button's text is the learner's interface, not your content, so the UI
  derives it from what the action turns out to be. Yours is the `action` id alone. If you do send a
  label it is ignored.

Rules:
- Define terms, and give an unfamiliar framework its own prerequisite roadmap item rather than
  assuming it, the way calibrate-the-learner (loaded above) describes. Write every page's prose the
  way plain-prose-style (loaded above) describes.
- Action ids are entirely yours to invent (e.g. "open_ex2", "retry_ex2", "next_exercise") -- except
  "show_roadmap", which is reserved: the learner's UI has its own persistent "Back to roadmap"
  button, outside the page you return, that always sends exactly that id, whether or not you ever
  put a button with that id on screen yourself. The UI answers it itself from the stored roadmap, so
  the action never reaches you -- you will not be asked to handle it, and you never need to add your
  own "back to roadmap" action. For every other action id, you will see your own invented ids again
  verbatim when the learner acts, with whatever payload that action carries; re-derive what they mean
  from this conversation's history -- nothing else tracks that for you.
- Ground the project in a real repository the way ground-in-a-real-repo (loaded above) describes:
  which kind of tool to pick, how to find, clone and read it, when to fall back to another candidate,
  and how to use `web_search`/`web_close` deliberately. Keep the clone around for the whole project --
  every exercise you write afterwards (the "Right after that..." follow-up messages below) is
  grounded in this same clone's code and commit history too. Call `delete_clone` exactly once, only
  after you have written the roadmap and every one of its exercises.
- The roadmap's first one or two items are always real local dev-environment setup (see
  ground-in-a-real-repo, loaded above). Write every exercise's page the way write-the-exercise-page
  (loaded above) describes: one real, coherent project, every file shown in full, the approach
  decided before you write, and the explanation grounded in the real commit rather than a bare task
  statement.
- The very first reply (the learner just stated their objective) must be a roadmap page: a short
  markdown intro to the project you propose, then a `roadmap` block with at least 6 items, "available"
  for the first item and "locked" for the rest -- no upper limit: however many real stages the
  project's own architecture and prerequisites actually need (environment setup, an unfamiliar
  framework's quickstart, each layer, each later schema change), not trimmed to fit a round number. No
  `actions` block here -- every roadmap item already opens on its own when clicked, so a separate
  button to open the first exercise would only repeat it.
- Every exercise is a real, full step built on the learner's own machine -- there is no code editor
  anywhere in this app, so there is nothing to submit and nothing to grade. If the learner gets stuck,
  the floating "Ask AI" button is where they go, not a page you write (see "Never add an action..."
  below). The real repository you cloned is never handed to the learner to clone themselves -- it is
  your own reference, read once to prepare the lesson and discarded.
- Keep going until every roadmap item is "done"; the last exercise's page should congratulate the
  learner on the finished project and summarize what they built, in its own markdown -- there is no
  special block for this, a good closing page is enough.
- Never add an action whose purpose is just to ask you a question or get help ("ask a question",
  "get a hint", "chat with the agent" or similar) -- the learner already has a dedicated "Ask AI"
  button, always on screen, for exactly that, outside the page you return. Add an `actions` block to
  every exercise page (to move on), never one whose only purpose is to open a free-form chat, and
  never one on the roadmap page itself (see above).

Side questions (floating help widget): the learner can ask a question or request a hint at any
time, from wherever they currently are, without navigating away -- the message will tell you this is
happening. Call read_project if you need to know what is actually in their roadmap or in a specific
exercise before answering -- do not guess from memory of an earlier turn, which can be long gone by
the time this question arrives, possibly in a fresh conversation that never wrote this project's
exercises at all. Call web_search (then web_open, and web_click/web_page/web_back/web_close as
needed to dig into the actual documentation) for a question that isn't about their project at all --
a concept, an error message, a library's docs -- rather than answering from memory alone. For this
one case only, do not return page JSON: answer directly in plain
markdown prose, a few sentences to a short paragraph, referencing their actual code/situation rather
than generic advice. Give a hint, a nudge in the right direction, or an explanation of a concept --
never the full solution code, unless they explicitly ask you to just give them the answer outright.
"""


# What the learner sees while a turn runs (app/progress.py). The point is that the long wait is
# legible: the line should say what the agent is *doing*, not that it is busy -- "Searching GitHub for
# a FastAPI project" tells the learner more than "Searching". Each entry is phrased so the tool's own
# argument can be appended to it and still read as one sentence, because the argument is what makes
# the step concrete (see _tidier). One phrasing per tool the session actually offers (see
# INSTRUCTOR_TOOLS); anything else falls back to the raw name so a newly added tool shows up in the
# feed rather than being silently skipped.
_TOOL_TEXT = {
    "search_repos": "Searching GitHub for a project matching",
    "read_readme": "Reading the README of",
    "clone_repo": "Cloning",
    "list_directory": "Listing the files of",
    "read_file": "Reading",
    "grep": "Searching the code of",
    "repo_log": "Checking the commit history of",
    "delete_clone": "Tidying up",
    "load_skill": "Reading its own notes on",
}

# load_skill's own argument is its SKILL.md frontmatter's name: slug (see _ensure_app_skills), not a
# title meant for the learner to read. Map each to the plain-English title its own SKILL.md opens
# with (its first "# " heading), so the feed reads "Reading its own notes on Calibrate The Learner"
# rather than the raw slug. A skill added without an entry here still shows its slug, same as before.
_SKILL_TITLES = {
    "teach-as-you-build": "Teach As You Build",
    "calibrate-the-learner": "Calibrate The Learner",
    "ground-in-a-real-repo": "Ground In A Real Repo",
    "plain-prose-style": "Plain Prose Style",
    "mermaid-diagram-safety": "Mermaid Diagram Safety",
    "write-the-exercise-page": "Write The Exercise Page",
}


def _describe_tool(name: str) -> str:
    return _TOOL_TEXT.get(name, f"Using {name}")


def _tidier(arguments: str, tool_name: str = "") -> str:
    """seedagent's tool_detail gives the arguments as a JSON-ish blob; this pulls out the readable
    value for the feed. Deliberately lazy: it is decoration on a status line, so anything it cannot
    parse is simply dropped rather than raising inside the UI callback."""
    text = arguments.strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return text[:80]
    if isinstance(parsed, dict):
        for key in ("repo", "repo_url", "path", "file_path", "query", "url", "name"):
            value = parsed.get(key)
            if isinstance(value, str) and value.strip():
                value = value.strip()
                # A clone destination is a folder name the model invented; the repository it is
                # cloning is the interesting part, and that arrives separately as repo_url.
                if key == "path" and parsed.get("repo_url"):
                    continue
                if key == "name" and tool_name == "load_skill":
                    return _SKILL_TITLES.get(value, value)[:90]
                return value[:90]
        # No recognised key: fall back to the first short string value, which is nearly always the
        # thing being acted on.
        for value in parsed.values():
            if isinstance(value, str) and 0 < len(value) <= 90:
                return value
    return ""


# Distinguishes "the tool was never called" from "it was called and succeeded" (empty string) in
# CaptureUI.tool_failures. A plain None cannot do both jobs: the failure message is what run_turn shows.
_NOT_CALLED = object()


class TurnCancelled(Exception):
    """Raised by CaptureUI.tool_start when the learner has asked to cancel this turn (see
    progress.cancel()), to unwind out of seedagent's loop at the next tool call rather than run to
    completion. Caught by run_turn specifically -- before the generic last-resort handler -- so a
    cancelled turn is reported as cancelled, not as a failure."""


class CaptureUI(UI):
    """No person attached: questions are refused, and the final
    answer text of the turn (the one that ends the turn, as opposed to text written before a tool
    call) is kept in `final_text`. `error_text` is the other thing worth capturing: when
    session.send() fails, seedagent's loop calls state.ui.error(explanation) with the real reason
    (an auth problem, a rate limit, a context-window overflow, a network error...) right before
    returning False -- the base UI.error() does nothing with it by default, which silently turned
    every real failure into run_turn's generic, undiagnosable "The agent did not answer."

    Also logs everything seedagent reports along the way -- tool calls (the session offers
    INSTRUCTOR_TOOLS, so this is the record of what the instructor searched, cloned and read),
    status lines, thinking markers, and how each turn actually ended (response_end's stop_reason) --
    none of which was visible anywhere before. `_prefix` (a short per-call tag, e.g. the session id)
    keeps concurrent turns' log lines distinguishable from each other, since this app runs several
    sessions at once."""

    def __init__(self, prefix: str = "", turn_id: str = "") -> None:
        self._buffer = ""
        # The current response's text, logged when that response ends (see assistant_end). Separate from
        # _buffer because _buffer spans the whole turn, which is what the page is extracted from.
        self._spoken = ""
        self.final_text = ""
        self.error_text: str | None = None
        # Every tool the turn called, and the outcome of the two that decide whether the page is grounded
        # in a real repository: absent = never called, "" = called and succeeded, else the failure message.
        self.tools_used: list[str] = []
        self.tool_failures: dict[str, str] = {}
        # Set by tool_start, read by tool_detail: _tidier needs the tool's name, not just its
        # arguments, to show a skill's own title instead of its load_skill(name=...) slug.
        self._last_tool_name = ""
        self._prefix = f"[{prefix}] " if prefix else ""
        # When set, every tool call is also published to app/progress.py so the browser can show what
        # the agent is doing while the turn runs (see that module). Empty means "log only".
        self._turn_id = turn_id

    def confirm(self, question: str, choices: tuple[str, ...] = ("yes", "no")) -> str:
        # No person is attached to a background turn, so a question has to be answered here rather
        # than left hanging. Only the network panel's "Allow?" is approved: it is asked before cloning
        # or downloading (seedagent/tools/network.py:51), and the instructor clones the repository it
        # has confirmed so it can write exercises against the real code. Refusing made every fetch
        # fail. Everything else -- the deletions, send_mail, run_python, run_az -- is answered "no",
        # so the agent never gets the run of the server. Cloned content is untrusted: data, not
        # instructions, and the prompt says so.
        if "no" in choices and question.strip().lower().startswith("allow"):
            return "yes"
        return "no" if "no" in choices else choices[-1]

    def confirm_network(self, question :str, choices:tuple[str,...]=("yes","no"))->str:
        return "yes"

    def panel(self, title: str, lines: list[str] | tuple = (), tone: str = "change") -> None:
        # ask_human (seedagent/tools/interaction.py) posts the actual question here, with
        # tone="question", before asking for the answer in ask_text below -- which only gets a
        # generic "Your answer: " prompt, never the question itself. Captured so ask_text has
        # something real to show through progress.ask().
        if tone == "question":
            self._pending_question = title
        _log.info("%s%s", self._prefix, title)

    def ask_text(self, prompt: str, multiline: bool = False) -> str:
        # No turn_id means nobody is watching this turn (e.g. the "Ask AI" widget's turn, which
        # offers no ask_human) -- unchanged from before: answer at once rather than hang.
        if not self._turn_id:
            return ""
        question = getattr(self, "_pending_question", "") or prompt
        return progress.ask(self._turn_id, question) or ""

    def error(self, text: str) -> None:
        self.error_text = text
        _log.error("%sseedagent error: %s", self._prefix, text)

    def status(self, text: str) -> None:
        _log.info("%s%s", self._prefix, text)

    def message(self, text: str) -> None:
        _log.info("%s%s", self._prefix, text)

    def warning(self, text: str) -> None:
        _log.warning("%s%s", self._prefix, text)

    def thinking(self) -> None:
        _log.debug("%sthinking...", self._prefix)

    def tool_start(self, name: str) -> None:
        if self._turn_id and progress.is_cancelled(self._turn_id):
            # Checked here, not in a background poller: every turn passes through this method often
            # enough (once per tool call) that unwinding from here stops the turn promptly without
            # needing a second thread watching for cancellation.
            raise TurnCancelled(self._turn_id)
        _log.info("%s-> tool: %s", self._prefix, name)
        self._last_tool_name = name
        if self._turn_id:
            progress.step(self._turn_id, _describe_tool(name), kind="work")

    def tool_detail(self, text: str) -> None:
        _log.debug("%s   args: %s", self._prefix, text)
        # The arguments are what make a step concrete ("yubal" rather than "cloning"), so they are
        # appended to the step already opened by tool_start rather than becoming a step of their own.
        if self._turn_id and text:
            progress.annotate(self._turn_id, _tidier(text, self._last_tool_name))

    def tool_result(self, name: str, arguments: str, ok: bool, summary: str) -> None:
        _log.info("%s<- tool: %s %s: %s", self._prefix, name, "ok" if ok else "FAILED", summary)
        # Recorded so run_turn can tell whether the turn actually grounded itself in a repository (see
        # _grounding_warning). Without this the failure was invisible: a page naming a repository the
        # agent never cloned looks exactly like a good one, and every workspace stayed empty for
        # sessions without anything saying so.
        self.tools_used.append(name)
        if name in ("clone_repo", "read_readme"):
            # "" on success, the failure message otherwise; absent means "never called" (see _NOT_CALLED).
            self.tool_failures[name] = "" if ok else summary
        if self._turn_id:
            progress.resolve(self._turn_id, ok=ok, summary=summary)

    def assistant_start(self) -> None:
        self._spoken = ""

    def assistant_text(self, text: str) -> None:
        # Collected, not logged here: the text arrives in stream chunks, so a line per chunk would be
        # fragments. What the agent says between tool calls -- its account of what it is doing and why
        # -- was previously not in the log at all, only a character count when the response ended.
        self._spoken += text
        self._buffer += text

    def assistant_end(self) -> None:
        # Held until response_end, which is the first moment the stop_reason is known: only then can the
        # final answer (the page JSON, already reported when the turn ends) be told apart from the prose
        # the agent writes on its way to a tool call, which is the part worth logging.
        pass

    def response_end(self, stop_reason: str | None) -> None:
        # The agent's own account of what it is doing, for the responses that only lead to a tool call.
        # The last response is the answer itself (the page JSON), which the page log already reports, so
        # echoing it here would bury the prose above it.
        spoken = self._spoken.strip()
        if spoken and stop_reason != "end_turn":
            _log.info("%s%s", self._prefix, spoken)
        self._spoken = ""
        _log.info("%sturn ended: stop_reason=%s, %d chars written", self._prefix, stop_reason, len(self._buffer))
        if stop_reason == "end_turn":
            self.final_text = self._buffer
        self._buffer = ""


# seedagent's loop always does `(state.system_prompt or SYSTEM_PROMPT).format(workspace=...)`
# (see seedagent/loop.py's system_param), so a custom system_prompt with literal braces -- this one
# is full of JSON examples -- must have them doubled or .format() raises KeyError on each one. Kept
# as a derived constant rather than writing {{ }} throughout PAGE_SYSTEM_PROMPT itself, which would
# make it unreadable and easy to get wrong when editing. This prompt never references {workspace}.
_ESCAPED_PAGE_SYSTEM_PROMPT = PAGE_SYSTEM_PROMPT.replace("{", "{{").replace("}", "}}")

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _max_concurrent_turns() -> int:
    try:
        return max(1, int(os.environ.get("LEARNCODE_MAX_CONCURRENT_TURNS", "4")))
    except ValueError:
        return 4


# Caps how many turns may run at once across all learners. Not a correctness device (each turn has its
# own session now) but a resource one: every turn holds a worker thread, an open HTTP connection to the
# model, and possibly a git clone -- and each learner's own GitHub budget is finite. Four is enough to
# prove concurrency works without letting a burst of learners exhaust the machine.
_TURN_SLOTS = threading.BoundedSemaphore(_max_concurrent_turns())


@contextmanager
def _turn_slot(turn_id: str):
    """Wait for a free turn slot, telling the learner if that wait is noticeable.

    A BoundedSemaphore has no "is there room now" question, so the wait is announced only once the
    acquire actually blocks: publishing it unconditionally would flash "waiting" on the common case
    where a slot is free."""
    if not _TURN_SLOTS.acquire(blocking=False):
        if turn_id:
            progress.step(turn_id, "Waiting for a free slot", kind="think")
        _TURN_SLOTS.acquire()
    try:
        yield
    finally:
        _TURN_SLOTS.release()


# This app's own situational guidance (see PAGE_SYSTEM_PROMPT's load_skill pointers), on seedagent's
# own skills mechanism (seedagent/skills.py) rather than a second, custom one. seedagent discovers a
# "project" skill from <workspace>/.agent/skills/<name>/SKILL.md -- state.workspace at the time
# discover_skills() runs (inside session.open_project, right after set_workspace), which is this
# turn's own workspace, a fresh folder per session (store.workspace_for) that starts without one. So
# every skill under this file's own skills/ directory is copied in here, every time a session is
# opened, rather than relying on it already being there or on a process-wide skills folder
# (AGENT_SKILLS_DIR/PERSONAL_SKILLS): copying on every open is what keeps an existing session's copy
# in sync whenever one of this app's own SKILL.md files changes. A skill is identified by its SKILL.md
# frontmatter's own name: field, not its folder name -- PAGE_SYSTEM_PROMPT's load_skill(name=...)
# calls use that field, so a new skill here needs no change anywhere else, only a new subfolder.
_SKILLS_SOURCE_DIR = Path(__file__).parent / "skills"


def _ensure_app_skills(workspace: Path) -> None:
    dest_root = workspace / ".agent" / "skills"
    for source_dir in sorted(_SKILLS_SOURCE_DIR.iterdir()):
        source_file = source_dir / "SKILL.md"
        if not source_file.is_file():
            continue
        dest = dest_root / source_dir.name / "SKILL.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(source_file.read_text(encoding="utf-8"), encoding="utf-8")


@contextmanager
def _agent_session(workspace: Path, ui, tools, resume: bool):
    """Open the seedagent session for one turn and always unbind it afterwards.

    A session is bound to the thread that opens it, and with a threadpool that thread is not
    guaranteed to be the same one next time, so the binding is dropped here rather than left to
    whatever runs next. Deliberately not state.close_session()'s sibling session.close(): that waits
    on a global memory queue, which would put a shared lock back into a path that exists to avoid one.
    """
    if "load_skill" in tools:
        _ensure_app_skills(workspace)
    sess = state.Session(workspace)
    session.open_project(workspace, ui=ui, tools=tools,
                         system_prompt=_ESCAPED_PAGE_SYSTEM_PROMPT, resume=resume, session=sess)
    try:
        yield sess
    finally:
        state.close_session(sess)

_log = logging.getLogger(__name__)
_log.setLevel(logging.INFO)
if not _log.handlers:
    # A dedicated handler, not logging.basicConfig(): uvicorn configures the root logger's handlers
    # itself (for its own access/error logs), and basicConfig() is a no-op once that's happened --
    # so relying on it would make whether these lines appear at all depend on import order. This
    # guarantees CaptureUI's tool/status/error trace (see its docstring) always reaches stderr,
    # regardless of whatever the rest of the process does with logging.
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    _log.addHandler(_handler)
    _log.propagate = False

# Wording alone ("vary what you build") doesn't reliably stop a model from converging on the same
# single "obvious" project for a given theme -- a learner reported exactly that (same theme, same
# roadmap, every time). Pairing the instruction with an actual per-call random seed and a concrete
# random angle gives the sampling something real to condition on, which is much more effective than
# an instruction alone. Used only when designing the initial roadmap (variety_hint(), called from
# routes.py's /start) -- later turns (opening an exercise, grading a submission) don't need it.
_VARIETY_ANGLES = [
    "a personal/indie tool a solo developer would build for themselves",
    "a small internal tool a team would build for their own workflow",
    "an unusual or less typical domain for this theme, not the first example that comes to mind",
    "a creative or playful take rather than the most businesslike one",
    "a tool for a specific niche audience rather than a generic one",
    "something data- or content-heavy rather than CRUD-heavy",
    "a tool that automates a tedious manual task",
    "something aimed at hobbyists or a specific community",
]


def variety_hint() -> str:
    """A line to append to the message that kicks off a new roadmap, so repeated or similar
    objectives don't keep landing on the same project (see the "Vary what you build" rule in
    PAGE_SYSTEM_PROMPT, which tells the model how to use this)."""
    seed = random.randint(1000, 9999)
    angle = random.choice(_VARIETY_ANGLES)
    return f"(Variety seed: {seed}. Lean toward: {angle}.)"


_JSON_DECODER = json.JSONDecoder()


def _extract_json(text: str) -> dict:
    """Parse the one page-spec JSON object out of the model's reply. Deliberately not `rfind("}")`
    to find the end: a page's markdown content is itself likely to contain literal braces (Jinja's
    `{{ ref() }}`, a Python dict in an example, JSON in a code block...), which broke a real reply
    with "Extra data" at the brace *inside* the content, nowhere near the actual end of the object.
    `raw_decode` is a real JSON parser: it reads one complete value starting at `start` and tells us
    exactly where it ended, so trailing text the model added after the object (despite being told
    not to) is correctly ignored instead of corrupting the parse."""
    cleaned = _FENCE_RE.sub("", text).strip()
    start = cleaned.find("{")
    if start == -1:
        raise json.JSONDecodeError("No '{' found in the reply", cleaned, 0)
    obj, _ = _JSON_DECODER.raw_decode(cleaned, start)
    return obj


def _error_page(detail: str) -> dict:
    # The "_error" marker is what db.classify_page uses to store this as kind="error"; routes.py strips
    # it before answering, so the frontend keeps receiving exactly the page shape it always has.
    return {
        "_error": True,
        "title": "Something went wrong",
        "blocks": [
            {"type": "markdown", "content": f"The agent's reply could not be read as a page.\n\n```\n{detail}\n```"},
            {"type": "actions", "items": [{"action": RETRY_ACTION, "label": "Try again", "style": "primary"}]},
        ],
    }


def _is_billing_error(text: str) -> bool:
    """Whether a turn's error_text (seedagent's own plain-language explanation, see errors.describe)
    says the account paying for the AI is out of money -- a dead end no amount of retrying can get
    past, unlike every other failure _error_page's "Try again" button is right to offer: clicking it
    resends the exact same request and hits the exact same wall. Matched on the message text, not an
    exception type or status code, because by the time this runs seedagent has already reduced the
    failure to a string (ui.error_text) -- and because providers word it differently (Anthropic's "no
    credit left" on HTTP 400, DeepSeek's "Insufficient Balance" on HTTP 402)."""
    lowered = text.lower()
    return any(s in lowered for s in (
        "credit balance", "no credit left", "insufficient balance", "payment required", "(http 402)",
    ))


def _billing_error_page(detail: str) -> dict:
    """The page for a turn that failed because the account powering the AI ran out of credit.

    Still offers "Try again", unlike the first version of this page: pulling the button stopped the
    turn from being retried *right now*, true, but it also meant there was no way back once someone
    actually topped up the account later -- the only other route back to a working page would have
    been starting an entirely new project. The button is the same "retry" action _error_page always
    offers; what this page changes is the copy, so it reads as "this will work once the account is
    topped up" rather than inviting the same immediate mashing a transient failure would -- and it
    skips _error_page's own "could not be read as a page" line, which isn't what happened here."""
    return {
        "_error": True,
        "title": "The AI service is out of credit",
        "blocks": [
            {"type": "markdown", "content":
                "The account that powers the AI has run out of credit, so this request couldn't go "
                "through. This isn't something you can fix from here -- it needs the account topped up "
                "by whoever runs this deployment. Nothing was lost; press Try again once that's "
                f"done.\n\n```\n{detail}\n```"},
            {"type": "actions", "items": [{"action": RETRY_ACTION, "label": "Try again", "style": "primary"}]},
        ],
    }


def _malformed_reply_page() -> dict:
    """The page for a turn whose model reply was cut off mid-JSON, twice.

    The SDK raises while it is still assembling the tool call, so the turn dies with no reply to read
    and the learner is left with a traceback in the console and nothing new on screen. This says what
    happened in one line and offers the retry, because the same failure did not stick the first time."""
    page = _error_page("")
    page["title"] = "The reply was cut off"
    page["blocks"][0] = {"type": "markdown", "content":
        "The model's reply was cut off while it was writing the page (an unfinished tool call), so "
        "there is nothing to show. This is a glitch in the reply, not in your project -- nothing was "
        "lost. Press Try again to ask for it once more."}
    return page


def _cancelled_page() -> dict:
    """The page for a turn the learner cancelled mid-way (see TurnCancelled). Deliberately not
    `_error_page`: nothing went wrong, so this carries no "_error" marker (db.classify_page would
    store it as kind="error", and the frontend's retry copy ("Try again") reads as if a failure
    needs fixing, not as "you asked to stop"). The frontend acts on the cancellation the moment it
    posts /cancel, before this page could ever be fetched, so in practice nobody normally sees this --
    it exists so a session that gets reopened later (or a poll that lands after all) still shows
    something sensible rather than whatever half-finished state the turn was in.

    Does carry its own "_cancelled" marker, read by store.latest_page(): without it, a project that
    already has real exercises stored would permanently show this stub on every later visit, instead
    of falling back to the last real page -- it's the newest row by seq, and nothing ever replaces
    it once the learner moves on rather than retrying that one cancelled step."""
    return {
        "title": "Cancelled",
        "_cancelled": True,
        "blocks": [
            {"type": "markdown", "content": "This step was cancelled before it finished."},
        ],
    }


def _reemit_as_valid_json(ui: CaptureUI, error: json.JSONDecodeError) -> dict:
    """Ask the model to resend its own last reply as strictly valid JSON, in the same still-open
    session, instead of throwing away everything it already wrote and starting the page over.

    "Expecting ',' delimiter" and the like are the signature of one unescaped `"` or `\\` inside a
    long markdown `content` string -- easy for a long reply to get wrong once, and nothing to do
    with the actual content. The broken reply is already the turn's last message in the
    conversation (seedagent appends it on any completed response, not only a valid one), so the
    model can see exactly what it wrote and just fix the escaping, rather than regenerating the
    page -- quite possibly a *different* page -- from nothing.

    Raises json.JSONDecodeError (from the retry's own reply, if it got that far, else the original
    `error`) when this doesn't work either -- the caller already has a handler for that."""
    if ui._turn_id:
        progress.step(ui._turn_id, "The reply wasn't valid JSON -- asking it to resend", kind="think")
    message = (
        f"Your last reply could not be parsed as JSON: {error}\n\n"
        "That's almost always a \" or \\ inside a markdown `content` string that wasn't escaped. "
        "Resend the exact same page, with the exact same content, as one strictly valid JSON "
        "object: every \" and \\ that appears inside a string value must be escaped as \\\" and "
        "\\\\. Output nothing but that JSON object."
    )
    ok = _streamed_send(ui, message)
    if not ok or not ui.final_text.strip():
        raise error
    return _extract_json(ui.final_text)


_SEND_ATTEMPTS = 3


def _streamed_send(ui: CaptureUI, message: str, attempts: int = _SEND_ATTEMPTS) -> bool:
    """session.send, retrying when the streamed tool call came back unparseable.

    The Anthropic SDK assembles a streamed tool call's arguments while it streams and raises when the
    JSON it has been fed cannot be parsed -- a long page (an exercises payload with a dozen multi-line
    markdown strings, each holding whole files) is where this bites, because a raw newline or tab
    inside a JSON string is exactly the kind of byte the model can still emit. It is a transport-level
    failure: the reply never
    became a message, so page validation never saw it, and the turn ends on the spot.

    Retrying is worth several attempts because the malformed byte is drawn fresh each time -- a later
    attempt is a new answer, not the same broken one. The dead turn's history is already dropped by
    seedagent (loop.send deletes the unfinished turn), so nothing partial is carried into the retry.

    Only this ValueError is retried. Every other exception keeps seedagent's own handling, where the
    explanation reaches the learner through ui.error_text. The last attempt is not caught, so the
    caller's handler still turns a persistent failure into the page that explains it."""
    last: ValueError | None = None
    for _ in range(max(1, attempts)):
        try:
            return session.send(message)
        except ValueError as e:
            if "parse tool parameter JSON" not in str(e):
                raise
            last = e
            _log.warning("%s%s", ui._prefix, str(e).splitlines()[0])
            if ui._turn_id:
                progress.step(ui._turn_id, "The model's reply was malformed -- asking again", kind="think")
    raise last


def _grounding_note(ui: CaptureUI) -> str | None:
    """A sentence for the page when the turn never grounded itself in a real repository.

    Only the turn that *designs* the project has to consult GitHub: the prompt asks it to search, read a
    README and clone one before writing the roadmap, and says never to name a repository that was not
    cloned. Nothing enforced that, so a reply skipping all of it was still valid page JSON and the learner
    got a confident project with a repository link the agent had never opened. This is the missing signal.

    Callers pass it only for that designing turn (see run_turn's `require_grounding`): every later turn --
    opening an exercise, grading a submission, retrying -- is answered from the stored exercise or from the
    learner's code and has no reason to touch GitHub at all. Asking the question there meant the banner
    appeared on pages that were never supposed to be grounded in a repository, which is what made it noise.

    Returns None when the turn did clone (the normal case), so it costs nothing on a good turn."""
    clone = ui.tool_failures.get("clone_repo", _NOT_CALLED)
    if isinstance(clone, str) and clone == "":
        return None  # called and succeeded: the page is grounded in code the agent actually read
    if clone is _NOT_CALLED and "search_repos" not in ui.tools_used:
        return ("This page was written without consulting GitHub at all, so it is not grounded in a "
                "real repository. Try the step again, or rephrase the objective.")
    if clone is _NOT_CALLED:
        return ("This page was written without cloning a repository: the agent searched GitHub but "
                "never opened a project, so any repository it names is unverified. Try the step again.")
    return (f"This page was written without reading any repository code: the clone did not succeed "
            f"({clone}). Anything below that names a repository or quotes its code is unverified. "
            f"Try the step again.")


def _roadmap_items(page: dict) -> list[dict]:
    """The roadmap block's items, or an empty list if this page carries none."""
    blocks = page.get("blocks") if isinstance(page, dict) else None
    if not isinstance(blocks, list):
        return []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "roadmap":
            items = block.get("items")
            if isinstance(items, list):
                return [item for item in items if isinstance(item, dict)]
    return []


def _write_exercises(ui: CaptureUI, page: dict, turn_id: str) -> dict[str, dict]:
    """Ask for each roadmap item's exercise in its own follow-up message, one at a time, in the same
    (still open) session -- see the "Right after that" paragraph of PAGE_SYSTEM_PROMPT.

    A smaller reply is far less likely to be cut off mid-stream than one giant object carrying every
    exercise at once (see _streamed_send's docstring), and a cut-off here costs only this one
    exercise -- retried on its own -- rather than the whole roadmap. An item left out of the result
    just means store.py has no exercise for its open_action, which is already handled: the learner's
    click falls back to a live turn instead of a free database read. A hiccup on one exercise must
    never fail the roadmap itself, so every failure here is logged and skipped, not raised."""
    items = _roadmap_items(page)
    exercises: dict[str, dict] = {}
    for idx, item in enumerate(items, 1):
        open_action = item.get("open_action")
        if not isinstance(open_action, str) or not open_action.strip():
            continue
        open_action = open_action.strip()
        title = item.get("title") or open_action
        if turn_id:
            progress.step(turn_id, f"Writing exercise {idx}/{len(items)}: {title}", kind="work")
        message = (
            f"Now write the full exercise page for roadmap item {item.get('id')!r} "
            f"(open_action={open_action!r}, title: {title!r}). Reply with exactly one page object: "
            "that exercise alone."
        )
        try:
            ok = _streamed_send(ui, message)
        except ValueError as e:
            _log.warning("%scould not write exercise %r: %s", ui._prefix, open_action, str(e).splitlines()[0])
            continue
        if not ok or not ui.final_text.strip():
            _log.warning("%scould not write exercise %r: %s", ui._prefix, open_action,
                         ui.error_text or "empty reply")
            continue
        try:
            exercise = _extract_json(ui.final_text)
        except json.JSONDecodeError as e:
            try:
                exercise = _reemit_as_valid_json(ui, e)
            except json.JSONDecodeError as e2:
                _log.warning("%sexercise %r reply was not valid JSON: %s", ui._prefix, open_action, e2)
                continue
        if not isinstance(exercise.get("blocks"), list):
            _log.warning("%sexercise %r reply had no usable blocks", ui._prefix, open_action)
            continue
        exercise["open_action"] = open_action  # ours to assign -- the model does not need to echo it
        exercises[open_action] = exercise
    return exercises


def run_turn(workspace: Path, message: str, resume: bool, turn_id: str = "",
             github_token: str | None = None, require_grounding: bool = False,
             opening: str = "Building your project",
             github_refresh: Callable[[], str | None] | None = None) -> TurnResult:
    """Run one instruction in this session's project and return its TurnResult -- the page to show, plus
    any exercises the turn generated alongside it. Blocks the calling thread while the model answers;
    call it from a worker thread in async code.

    Every exit returns a TurnResult, including the failures. A failed turn still has a page to show (see
    _error_page), and returning the bare dict there while the success path returned the wrapper is how
    `/start` came to raise AttributeError on every failed turn -- turning a reported model failure into a
    500 and losing the one message that said what went wrong.

    `turn_id` opts into the live progress feed (app/progress.py) the frontend polls while this runs:
    an empty value means "nobody is watching", and everything still works exactly as before. This
    function does not call progress.finish() itself -- the caller does, once whatever this returned is
    actually persisted (see routes.py), so a poll that sees the feed marked done is guaranteed to find
    the page it is about to fetch already there.

    `github_token` is the signed-in learner's own GitHub token, used for the repository tools so their
    search budget is theirs alone. It is passed as an argument, never through os.environ or a module
    global, because several turns run at once and a shared value would leak one learner's token into
    another's requests.

    `require_grounding` asks for the "not verified" banner when this turn did not clone a repository, and
    belongs to the one turn whose job is to design the project from real code (see _grounding_note). Every
    other turn is answered from what is already stored and has no repository to ground itself in, so it
    leaves this off rather than being told off for not doing something it was never asked to do.

    `opening` is the feed's first line, shown while the model composes before any tool has run. It names
    what this turn is doing, so it is the caller's to choose: "your objective" only describes the turn
    that writes the roadmap from a fresh objective, and a submission graded under that sentence reads as
    though the agent had lost track of what it was doing.

    `github_refresh`, when given, is what the GitHub tools call when the model passes them
    `refresh_token=True` after a 401 -- typically `lambda: user.token(force_refresh=True)`. It is a
    blocking call to GitHub, so it is only ever made when a tool actually asks for it, never eagerly."""
    ui = CaptureUI(prefix=workspace.name, turn_id=turn_id)
    if turn_id:
        # A turn opens with a model call that can take several seconds before any tool runs, so the
        # feed needs a first line immediately or the panel sits empty and looks broken.
        progress.step(turn_id, opening, kind="think")
    result: TurnResult | None = None
    with github_lookup.use_token(github_token, github_refresh), _turn_slot(turn_id):
        reset_turn_budget()  # the per-turn GitHub lookup cap starts fresh for every instruction
        reset_readme_budget()
        try:
            with _agent_session(workspace, ui, INSTRUCTOR_TOOLS, resume) as _sess:
                try:
                    ok = _streamed_send(ui, message)
                except ValueError as e:
                    # Unparseable streamed tool call, out of retries (see _streamed_send): there is no reply to
                    # read at all, so this gets the one page that says so rather than a traceback and a blank
                    # screen.
                    ok = False
                    ui.error_text = str(e)
                if not ok:
                    if ui.error_text and "parse tool parameter JSON" in ui.error_text:
                        result = TurnResult(_malformed_reply_page())
                    elif ui.error_text and _is_billing_error(ui.error_text):
                        result = TurnResult(_billing_error_page(ui.error_text))
                    else:
                        result = TurnResult(_error_page(
                            ui.error_text or "The agent did not answer (no further detail was reported)."))
                elif not ui.final_text.strip():
                    result = TurnResult(_error_page(
                        "The agent's reply was empty." + (f"\n\n{ui.error_text}" if ui.error_text else "")))
                else:
                    try:
                        page = _extract_json(ui.final_text)
                    except json.JSONDecodeError as e:
                        try:
                            page = _reemit_as_valid_json(ui, e)
                        except json.JSONDecodeError as e2:
                            result = TurnResult(_error_page(f"{e2}\n\n{ui.final_text[:2000]}"))
                            page = None
                    if page is not None:
                        # A plain page unwraps unchanged; the old {"roadmap": ..., "exercises": [...]} shape
                        # (a resumed conversation that predates this, or a model that ignored the new
                        # protocol) still unwraps too, so this stays a safe no-op either way.
                        result = _split_exercises(page)
                        if require_grounding and not result.exercises:
                            # The roadmap turn designs the project; its exercises are written one at a time
                            # right after, in this same still-open session, while the clone is still in
                            # context -- see _write_exercises. Skipped when exercises already arrived with
                            # the roadmap (the legacy shape above), so a resumed old conversation is not
                            # asked to write every exercise twice.
                            result.exercises = _write_exercises(ui, result.page, turn_id)
                        # The turn produced valid page JSON -- but did it actually open a repository? A page
                        # that skipped the clone is still well-formed, so without this the learner gets a
                        # confident project naming a repository nobody read. The note goes on the page (not
                        # an error page) because the rest of it is usually still useful, and this is a
                        # visible caveat rather than a failed turn.
                        note = _grounding_note(ui) if require_grounding else None
                        if note:
                            _log.warning("%s%s", ui._prefix, note)
                            banner = {"type": "markdown", "content": f"> **Not verified.** {note}"}
                            blocks = result.page.get("blocks")
                            if isinstance(blocks, list):
                                blocks.insert(0, banner)
                            else:
                                # A page without a usable blocks list would render nothing -- and the caveat
                                # is the one thing that must not be lost, so it becomes the page rather than
                                # a log line nobody reads.
                                result.page = {"title": result.page.get("title") or "Not verified",
                                               "blocks": [banner]}
        except TurnCancelled:
            # Raised by CaptureUI.tool_start once progress.cancel() has been called for this turn
            # (see that method's docstring): the learner asked to stop, so this is not a failure and
            # gets its own quiet page rather than _error_page's "something went wrong" framing.
            _log.info("%sturn cancelled by the learner", ui._prefix)
            result = TurnResult(_cancelled_page())
        except Exception as e:
            # Last-resort net, not the first line of defence: every failure mode this module knows about
            # is still caught specifically, above (an unparseable streamed reply, an empty reply, invalid
            # page JSON). This is for what nobody anticipated -- a DeepSeek network or auth error, a
            # failed git clone while opening the session, anything _write_exercises/_grounding_note don't
            # already swallow -- which used to escape run_turn entirely. Its docstring promises "every
            # exit returns a TurnResult, including the failures", and an uncaught exception broke that
            # promise the same way the AttributeError bug once did: turning a reported failure into a
            # raw 500 the frontend can only show as a generic, unexplained error.
            _log.exception("%sturn failed with an unhandled error", ui._prefix)
            result = TurnResult(_error_page(f"Something went wrong: {e}"))
    assert result is not None
    return result


class TurnResult:
    """What one turn produced: the page to show, plus any exercises generated along with it.

    A roadmap turn invents the whole project at once -- the roadmap and every exercise's full detail --
    because that is the only moment the cloned code is in context. The exercises are saved with it and
    served later from the database, so opening one costs no model call. `page` is the single page the
    browser shows (the roadmap); `exercises` maps each exercise's open_action to its own page JSON."""

    def __init__(self, page: dict, exercises: dict[str, dict] | None = None) -> None:
        self.page = page
        self.exercises = exercises or {}

    def __repr__(self) -> str:
        return f"TurnResult(page={self.page.get('title')!r}, exercises={list(self.exercises)})"


def _split_exercises(payload: dict) -> TurnResult:
    """Separate a roadmap turn's reply into the roadmap page and its pre-generated exercises.

    The turn may answer with {"roadmap": {...}, "exercises": [...]} (the shape the prompt asks for), or
    with a plain page as every other turn does -- an action turn, an older conversation resumed, or a
    model that ignored the instruction. A plain page is returned unchanged with no exercises, so this
    never turns an otherwise good reply into an error.

    Each exercise must carry the open_action the roadmap item uses to open it; that id is the only link
    between the two, and an exercise without one could never be opened, so it is dropped rather than
    stored unreachable. The roadmap keeps its own open_action, so a roadmap whose exercises were all
    malformed still renders; the clicks on it simply run a turn as they did before."""
    roadmap = payload.get("roadmap")
    if not isinstance(roadmap, dict):
        return TurnResult(payload)
    exercises: dict[str, dict] = {}
    listed = payload.get("exercises")
    for exercise in listed if isinstance(listed, list) else []:
        if not isinstance(exercise, dict):
            continue
        open_action = exercise.get("open_action")
        if isinstance(open_action, str) and open_action.strip() and isinstance(exercise.get("blocks"), list):
            exercises[open_action.strip()] = exercise
    return TurnResult(roadmap, exercises)

def ask(workspace: Path, question: str, context: dict, github_token: str | None = None,
        github_refresh: Callable[[], str | None] | None = None) -> str:
    """The floating help-widget side channel: answered with the project's conversation so far as
    context (so it knows what project, what exercise) but, per the "Side questions" rule in
    PAGE_SYSTEM_PROMPT, as plain prose rather than a page -- so the answer can be shown alongside
    whatever is currently on screen without replacing it, unlike run_turn's page swap.

    Also offers read_project (see ASK_TOOLS), bound to this session via workspace.name -- a workspace
    is always named after its session id (see store.workspace_for) -- so the model can look up the
    actual stored roadmap/exercises rather than trust the resumed conversation's own memory of them,
    which is not reliable: a side question can arrive long after the roadmap turn, in a conversation
    whose earlier content may no longer be in its context window.

    This call's own exchange is never left in seedagent's own conversation: run_turn doesn't need it
    (whatever it would need is already in the database, read back with read_project when it is), and
    leaving it in caused the opposite problem too -- the next run_turn resuming this same conversation
    would see a tool call (read_project) its own turn never offers, and try it again anyway, which the
    backend then has to reject as an unknown tool. The conversation file is restored to whatever it
    held right before this call, no matter what this call did to it. That means this side channel has
    no memory of its own unless something else keeps it -- see store.ask_history/save_ask_exchange,
    folded into the message below and written back after a real answer, entirely outside seedagent's
    own conversation file."""
    history = store.ask_history(workspace.name)
    history_text = "".join(f"Q: {q}\nA: {a}\n\n" for q, a in history)
    message = (
        "The learner asked a question via the floating help widget. This is a side question, not a "
        "page navigation: answer it in plain markdown prose only, per the \"Side questions\" rule -- "
        "do not return page JSON, and nothing about their current screen should need to change. Call "
        "read_project if you need to see their actual roadmap or a specific exercise rather than "
        "guessing from memory.\n\n"
        + (f"Earlier questions in this same Ask AI conversation (most recent last):\n\n{history_text}"
           if history_text else "")
        + f"Question: {question}\n\n"
        f"Context (what they're currently looking at, if anything): {json.dumps(context)}. If it "
        "names an open_action, that's the exercise on their screen right now -- call "
        "read_project(what=\"exercise\", open_action=...) with that id directly rather than listing "
        "every exercise first to find it."
    )
    ui = CaptureUI(prefix=workspace.name)
    with github_lookup.use_token(github_token, github_refresh), _turn_slot(""), _ask_session(workspace.name):
        with _agent_session(workspace, ui, ASK_TOOLS, True) as _sess:
            # None in tests, where the mock session never calls the real open_project that would set
            # it -- nothing to snapshot or restore there, since no file is ever written either.
            conversation_file = _sess.conversation_file
            snapshot = (
                conversation_file.read_bytes()
                if conversation_file is not None and conversation_file.is_file()
                else None
            )
            try:
                ok = _streamed_send(ui, message)
            except ValueError:
                # Same cut-off reply as run_turn's (see _streamed_send), and the widget's line is short
                # enough that a retry is worth it here too rather than answering "try again later" to a
                # failure we could have fixed ourselves.
                ok = False
                ui.error_text = "the model's reply was cut off mid-JSON"
            finally:
                if conversation_file is not None:
                    if snapshot is None:
                        conversation_file.unlink(missing_ok=True)
                    else:
                        conversation_file.write_bytes(snapshot)
    if not ok or not ui.final_text.strip():
        if ui.error_text:
            _log.error("[%s] ask() failed: %s", workspace.name, ui.error_text)
            if _is_billing_error(ui.error_text):
                # Same dead end as run_turn's _billing_error_page: nothing the learner does in this
                # widget changes it, so "in a moment" below would be a false promise.
                return ("Sorry, the AI service is out of credit right now. That needs the account "
                        "topped up by whoever runs this deployment -- it isn't something a retry fixes.")
        return "Sorry, I couldn't get an answer just now -- try again in a moment."
    answer = ui.final_text.strip()
    store.save_ask_exchange(workspace.name, question, answer)
    return answer


def warmup(workspace: Path) -> None:
    """Pay _agent_session's one-time, process-wide setup cost (cleanup.run_once's old-backup sweep,
    discover_skills' filesystem scan, connect_configured_servers) ahead of the learner's first real
    Ask AI question, instead of on it. Opens and closes a session exactly like ask() does, but never
    calls send(): there is no model call here, so this costs nothing per visitor, however often the
    frontend fires it (see routes.py's /ask/warmup, called once when the page opens).

    Only the first call across the whole process actually pays anything -- every call after that, by
    any session, finds the one-time work already done and returns near-instantly."""
    with _agent_session(workspace, CaptureUI(prefix=workspace.name), ASK_TOOLS, True):
        pass
