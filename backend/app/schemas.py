"""API request/response shapes. A `Page` is left as a free-form dict on purpose: its blocks are
produced by seedagent at runtime (see app/agent.py's PAGE_SYSTEM_PROMPT for the schema the model
follows), and the frontend renders whatever block types come back. The backend only needs to pass
it through, not know its shape."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class StartRequest(BaseModel):
    objective: str
    # Optional id the browser invents for this turn, so it can poll /progress/{turn_id} while the
    # request is still in flight (the turn itself returns nothing until it is finished). Absent when
    # the caller does not want progress.
    turn_id: str = ""


class ActionRequest(BaseModel):
    action: str
    payload: dict[str, Any] = {}
    turn_id: str = ""


class AnswerRequest(BaseModel):
    """POST /progress/{turn_id}/answer: the learner's answer to a question the agent asked mid-turn
    with the ask_human tool (see app/progress.py's ask()/answer())."""

    answer: str


class ProgressStep(BaseModel):
    text: str
    kind: str = "work"
    detail: str = ""
    ok: bool | None = None
    done: bool = False
    error: str = ""
    # Only meaningful for kind="question" (an ask_human call): False while the frontend should show
    # the answer form, True once the learner has answered (or the question timed out).
    answered: bool = False
    # The learner's own reply, once answered (see progress.py's ask()) -- empty while still pending,
    # and empty forever if the question timed out unanswered. Lets the frontend show a past question
    # alongside what was actually said back, as a conversation, rather than just "answered: true".
    answer: str = ""


class ProgressResponse(BaseModel):
    """What the activity feed polls while a turn runs. `steps` may be empty for the first moments,
    and a 404 means the turn id is unknown (finished long ago, or from a previous process)."""

    steps: list[ProgressStep] = []
    done: bool = False
    # True once the learner has asked to cancel this turn (see progress.cancel()). Set as soon as the
    # request arrives, independently of `done`: the worker thread may still be mid-tool-call for a
    # moment after this turns true, so the frontend can stop showing "Working on it" and navigate away
    # immediately rather than waiting for the backend to actually unwind.
    cancelled: bool = False


class PageResponse(BaseModel):
    session_id: str
    page: dict[str, Any]


class TurnPending(BaseModel):
    """What /start or /action answers instead of a PageResponse when the turn they kicked off is
    still running after a short synchronous wait (see routes.py's _SYNC_GRACE_SECONDS) -- there is no
    page yet. The frontend polls GET /progress/{turn_id} until it reports done, then refetches the
    session's current page (a plain GET), which by then is the page this turn produced."""

    session_id: str
    turn_id: str
    pending: bool = True



class SessionSummary(BaseModel):
    """One row of the learner's project list -- enough to resume from a reload without naming the
    project by hand, and nothing more (the pages themselves are fetched per session)."""

    id: str
    objective: str
    # The roadmap turn's own short title for this project (see store.set_title), shown instead of the
    # raw objective where there is one -- a learner's stated objective can run to a full paragraph,
    # and the agent already writes a concise title for the roadmap page itself. None until that turn
    # has completed (a session can exist with no roadmap yet -- the very first request creates the row
    # before the turn ever runs), so the frontend falls back to `objective` until then.
    title: str | None = None
    # Whether a roadmap page has actually been saved for this session -- see
    # store.sessions_with_roadmap for why this, and not "title is set", is what tells a project still
    # being designed apart from one that is simply done and has no title on record.
    has_roadmap: bool = False
    # The turn currently running for this session, or None -- lets the frontend resume watching (and
    # answer any question it's paused on) a turn it did not itself start in this tab (see
    # store.set_active_turn).
    active_turn_id: str | None = None
    updated_at: datetime


class SessionListResponse(BaseModel):
    sessions: list[SessionSummary] = []


class ExerciseSummary(BaseModel):
    """One row of a project's exercise list -- what the learner needs to pick an exercise, without
    its full content (that arrives with the exercise itself). Read straight from stored pages, so
    listing exercises never costs a turn."""

    title: str
    open_action: str


class ExerciseListResponse(BaseModel):
    exercises: list[ExerciseSummary] = []


class TemplateSummary(BaseModel):
    """One of the reference roadmaps shown to a visitor before they sign in (see
    app/templates.py) -- enough to render the tab that picks it, not its content."""

    slug: str
    objective: str
    title: str | None = None
    level: str
    category: str


class TemplateListResponse(BaseModel):
    templates: list[TemplateSummary] = []


class TemplatePageResponse(BaseModel):
    """A template's roadmap or one of its free exercises -- the page dict alone, unlike PageResponse:
    there is no session_id a signed-out visitor owns yet for this to belong to."""

    page: dict[str, Any]


class ContinueTemplateResponse(BaseModel):
    """Answers "Continue with this roadmap": the id of the guest-owned project copy, which becomes
    the visitor's own project the moment they sign in (see auth.py's github_callback)."""

    session_id: str


class AskRequest(BaseModel):
    question: str
    context: dict[str, Any] = {}


class AskResponse(BaseModel):
    answer: str


class ContactRequest(BaseModel):
    """POST /api/contact: the contact page's own form, open to signed-out visitors too, so this
    carries its own name/email rather than reading them off a logged-in user (see contact.py)."""

    name: str = ""
    email: str
    message: str
