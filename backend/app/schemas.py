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


class ClarifyAnswerRequest(BaseModel):
    """POST /{session_id}/clarify: the learner's answer to the question /start (or a previous call
    here) returned. Nothing else -- the backend already has the objective and the Q&A so far, keyed
    on the session id alone (see db.LearnSession.clarify_history)."""

    answer: str
    turn_id: str = ""


class ActionRequest(BaseModel):
    action: str
    payload: dict[str, Any] = {}
    turn_id: str = ""


class ProgressStep(BaseModel):
    text: str
    kind: str = "work"
    detail: str = ""
    ok: bool | None = None
    done: bool = False
    error: str = ""


class ProgressResponse(BaseModel):
    """What the activity feed polls while a turn runs. `steps` may be empty for the first moments,
    and a 404 means the turn id is unknown (finished long ago, or from a previous process)."""

    steps: list[ProgressStep] = []
    done: bool = False


class PageResponse(BaseModel):
    session_id: str
    page: dict[str, Any]


class StartResponse(BaseModel):
    """What /start and POST /{session_id}/clarify both return: `ready` says which of two outcomes
    this is. Not ready -- `question` is set, `page` is not; answer it with POST /{session_id}/clarify
    (the session already exists by then, so `session_id` is set either way). Ready -- the roadmap
    turn actually ran and `page` is the result."""

    ready: bool
    question: str | None = None
    session_id: str | None = None
    page: dict[str, Any] | None = None


class SessionSummary(BaseModel):
    """One row of the learner's project list -- enough to resume from a reload without naming the
    project by hand, and nothing more (the pages themselves are fetched per session)."""

    id: str
    objective: str
    updated_at: datetime


class SessionListResponse(BaseModel):
    sessions: list[SessionSummary] = []


class ExerciseSummary(BaseModel):
    """One row of a project's exercise list -- what the learner needs to pick an exercise, without
    the starter code (that arrives with the exercise itself). Read straight from stored pages, so
    listing exercises never costs a turn."""

    exercise_id: str
    title: str
    file_name: str
    language: str
    open_action: str


class ExerciseListResponse(BaseModel):
    exercises: list[ExerciseSummary] = []


class AskRequest(BaseModel):
    question: str
    context: dict[str, Any] = {}


class AskResponse(BaseModel):
    answer: str
