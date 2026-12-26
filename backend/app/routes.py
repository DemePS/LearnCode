"""The whole API: starting a session, acting on its current page, and a page refetch. The backend
does not know what a "roadmap" or an "exercise" is -- it only ever
forwards a message to the agent and hands back whatever page JSON it returns; see agent.py's
PAGE_SYSTEM_PROMPT for the page shape and action semantics.

Every route here belongs to one learner: a session row records its owner, and a request for someone
else's session answers 404 rather than 403 so the API never confirms that an id exists."""

from __future__ import annotations

import io
import json
import logging
import os
import threading
import uuid
import zipfile
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import agent, progress, repo_cleanup, store
from .auth import current_user, optional_user
from .db import LearnSession, User
from .page_schema import RESERVED_ACTION as SHOW_ROADMAP_ACTION, RETRY_ACTION
from .schemas import (
    ActionRequest,
    AnswerRequest,
    AskRequest,
    AskResponse,
    ExerciseListResponse,
    ExerciseSummary,
    PageResponse,
    ProgressResponse,
    SessionListResponse,
    SessionSummary,
    StartRequest,
    TurnPending,
)

router = APIRouter(prefix="/api/learn")
_log = logging.getLogger(__name__)

# One turn at a time per session. seedagent keeps a session's conversation in a file inside its
# workspace, and two turns appending to it at once would interleave (or duplicate) messages, so this
# is about correctness, not throughput -- different sessions still run in parallel. Per-process: see
# the multi-instance note in TODO.md.
_turn_locks: dict[str, threading.Lock] = {}
_turn_locks_guard = threading.Lock()


def _turn_lock(session_id: str) -> threading.Lock:
    with _turn_locks_guard:
        return _turn_locks.setdefault(session_id, threading.Lock())


def _sync_grace_seconds() -> float:
    try:
        return max(0.0, float(os.environ.get("LEARNCODE_SYNC_GRACE_SECONDS", "2.5")))
    except ValueError:
        return 2.5


# How long /start and /action wait, synchronously, for the turn they just kicked off before giving up
# and telling the caller to poll instead (see _start_turn). A roadmap turn clones a repository and
# writes every exercise, which can run well past a minute -- and until this existed, that whole
# duration was spent holding one HTTP connection open, so a dropped wifi connection or a phone tab
# backgrounded partway through looked exactly like "the backend failed", even on a turn that was
# still working and would have finished fine. Short enough that it changes nothing observable for the
# common case this app is tested against (the mock agent, and every real turn this app's own test
# suite drives, answer in milliseconds -- comfortably inside this window), long enough that it is not
# itself the reason a fast turn would ever take the slow path. Overridable so a dev session can force
# the slow path on demand without waiting for a genuinely long turn.
_SYNC_GRACE_SECONDS = _sync_grace_seconds()


class _TurnOutcome:
    """Shared between the request handler and the background thread actually running the turn: a
    slot the thread fills in once it is done, and an Event the handler can wait on without polling.
    `page` is only meaningful once `done` is set and `error` is None."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.page: dict | None = None
        self.error: str | None = None


def _run_turn_in_background(
    session_id: str, turn_id: str, lock: threading.Lock, outcome: _TurnOutcome, work: Callable[[], dict]
) -> None:
    """Runs `work` -- a closure over whatever this call's own turn needs (session id, message,
    payload, ...) -- off the request thread, so a turn's own duration is never what keeps an HTTP
    connection open (see _start_turn). Always frees the per-session lock and signals `outcome`,
    whether `work` raised or not: nothing here has an HTTP response left to return a failure through,
    so an unhandled exception (store.save_page hitting a dead database, say) is logged and recorded on
    `outcome` instead of left to vanish into a daemon thread nobody is watching. agent.run_turn itself
    no longer raises for anything it anticipates (see its own docstring), so in practice this mostly
    guards the save that happens after it.

    progress.finish(turn_id) is called here, deliberately after `work` has already persisted its page
    -- not inside agent.run_turn, which no longer calls it itself. A poll that sees the feed marked
    done is this app's whole signal to go refetch the page; calling finish() any earlier would let
    that refetch race the save and sometimes read whatever page existed before this turn.

    Also where any clone left in this session's workspace is removed, success or failure, whether or
    not the agent itself called delete_clone -- see repo_cleanup.cleanup_clones. Before lock.release(),
    so a new turn for the same session never starts reading a clone this one is mid-way through
    deleting.

    And where store.clear_active_turn undoes _start_turn's set_active_turn -- same reasoning as
    progress.finish, just the persisted copy of it (see db.LearnSession.active_turn_id)."""
    try:
        outcome.page = work()
    except Exception as e:  # noqa: BLE001 -- last resort; see this function's own docstring
        _log.exception("turn %s failed in the background", turn_id)
        outcome.error = str(e)
    finally:
        try:
            repo_cleanup.cleanup_clones(store.workspace_for_check(session_id))
        except Exception:  # noqa: BLE001 -- tidying disk space is never a reason to fail the turn
            _log.exception("turn %s: cleanup of leftover clones failed", turn_id)
        store.clear_active_turn(session_id)
        progress.finish(turn_id)
        lock.release()
        outcome.done.set()


async def _start_turn(session_id: str, turn_id: str, user_id: int, work: Callable[[], dict]):
    """What /start and /action share: acquire this session's turn lock (409 if another turn already
    holds it), start the turn's progress feed, and run `work` in the background. Answers with the
    finished PageResponse directly when `work` completes inside _SYNC_GRACE_SECONDS (every mocked
    test, and most real turns too), or TurnPending otherwise -- see that model's docstring for what
    the caller does next."""
    lock = _turn_lock(session_id)
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "A turn is already running for this session")
    # Registered before the worker starts, so a poll arriving immediately finds the feed rather than
    # an unknown turn id.
    progress.start(turn_id, user_id)
    # Persisted too (not just the in-memory feed above), so a tab that did not start this turn --
    # a reload, another tab, "My projects" after navigating away -- can still discover and resume
    # watching it (see store.set_active_turn).
    await run_in_threadpool(store.set_active_turn, session_id, turn_id)
    outcome = _TurnOutcome()
    threading.Thread(
        target=_run_turn_in_background, args=(session_id, turn_id, lock, outcome, work), daemon=True
    ).start()
    finished = await run_in_threadpool(outcome.done.wait, _SYNC_GRACE_SECONDS)
    if finished:
        if outcome.error is not None:
            raise HTTPException(500, outcome.error)
        assert outcome.page is not None
        return PageResponse(session_id=session_id, page=_public(outcome.page))
    return TurnPending(session_id=session_id, turn_id=turn_id)


def _own_session(session_id: str, user: User) -> LearnSession:
    """The caller's session, or 404. A malformed id and a session belonging to someone else are
    deliberately the same answer (see the module docstring)."""
    row = store.get_session(session_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "No such session")
    return row


def _public(page: dict) -> dict:
    """Drop internal markers ("_error", read by db.classify_page; "_cancelled", read by
    store.latest_page) so the client always receives exactly the page shape it always has."""
    if "_error" in page or "_cancelled" in page:
        page = {k: v for k, v in page.items() if k not in ("_error", "_cancelled")}
    return page


@router.get("/progress/{turn_id}", response_model=ProgressResponse)
async def turn_progress(turn_id: str, user: User | None = Depends(optional_user)) -> ProgressResponse:
    """What the browser polls while /start or /action is still in flight, so the learner sees the
    agent searching, cloning and reading instead of a frozen button (see app/progress.py).

    Returns an empty, finished feed rather than a 404 for an unknown turn: a poll can legitimately
    arrive just after the turn's entry was pruned (or after a server restart), and that is not an
    error the frontend should have to handle -- it only ever means "nothing left to show".

    Deliberately not 401 for a signed-out caller: the feed is a cosmetic detail of a request that is
    already authenticated, and a poll must never be the thing that fails a turn. A turn belonging to
    someone else still reports an empty feed, so one learner cannot watch another's activity."""
    snap = progress.snapshot(turn_id, user.id if user is not None else None)
    if snap is None:
        return ProgressResponse(steps=[], done=True)
    return ProgressResponse(steps=snap["steps"], done=snap["done"], cancelled=snap["cancelled"])


@router.post("/progress/{turn_id}/cancel")
async def cancel_turn(turn_id: str, user: User = Depends(current_user)) -> dict:
    """Asks a running turn to stop (see progress.cancel() for how little that can promise: the worker
    notices at its next tool call, not instantly). 404 for a turn with no recorded owner or someone
    else's, same reasoning as answer_turn_question. Not an error if the turn already finished or was
    already cancelled -- the frontend calls this once the learner confirms, regardless of whether a
    last-second finish raced it, so that race must not surface as a failure."""
    if not progress.owns(turn_id, user.id):
        raise HTTPException(404, "No such turn")
    progress.cancel(turn_id)
    return {"ok": True}


@router.post("/progress/{turn_id}/answer")
async def answer_turn_question(
    turn_id: str, body: AnswerRequest, user: User = Depends(current_user)
) -> dict:
    """Answers a question the agent asked mid-turn with the ask_human tool, waking the worker thread
    that's blocked in progress.ask() so the turn can continue. 404 for a turn with no recorded owner
    or someone else's, same reasoning as _own_session; 409 if nothing is actually pending (already
    answered, timed out, or this turn never asked anything)."""
    if not progress.owns(turn_id, user.id):
        raise HTTPException(404, "No such turn")
    answer = body.answer.strip()
    if not answer:
        raise HTTPException(400, "answer must not be empty")
    if not progress.answer(turn_id, answer):
        raise HTTPException(409, "This turn has no question pending")
    return {"ok": True}


@router.get("", response_model=SessionListResponse)
async def list_sessions(user: User = Depends(current_user)) -> SessionListResponse:
    """The learner's own sessions, newest first -- what the frontend uses to resume after a reload
    (localStorage can be cleared, or hold an id belonging to a session that no longer exists)."""
    rows = await run_in_threadpool(store.sessions_for, user.id)
    with_roadmap = await run_in_threadpool(store.sessions_with_roadmap, [r.id for r in rows])
    return SessionListResponse(
        sessions=[
            SessionSummary(id=r.id, objective=r.objective, title=r.title,
                            has_roadmap=r.id in with_roadmap, active_turn_id=r.active_turn_id,
                            updated_at=r.updated_at)
            for r in rows
        ]
    )


@router.post("/start", response_model=None)
async def start(body: StartRequest, user: User = Depends(current_user)) -> PageResponse | TurnPending:
    """Creates a session and runs the roadmap turn directly -- no pre-pass. Anything the agent needs
    to ask before it can design a good roadmap, it asks itself, mid-turn, with the ask_human tool
    (see agent.py's INSTRUCTOR_TOOLS and PAGE_SYSTEM_PROMPT).

    The turn itself runs in the background (see _start_turn), not on this request -- a roadmap turn
    clones a repository and writes every exercise, and this is the one answer that can genuinely take
    over a minute."""
    objective = body.objective.strip()
    if not objective:
        raise HTTPException(400, "objective must not be empty")
    session_id = store.new_session_id()
    turn_id = body.turn_id or uuid.uuid4().hex
    await run_in_threadpool(store.create_session, session_id, user.id, objective)

    def work() -> dict:
        workspace = store.workspace_for(session_id)
        message = (
            f"Learning objective: {objective}\n\n"
            f"Propose the project roadmap page. {agent.variety_hint()}"
        )
        result = agent.run_turn(workspace, message, False, turn_id, user.token(), True,
                                "Thinking about your objective")
        # The exercises the roadmap turn invented are stored with it: each is answerable later by its
        # open_action, which is what makes clicking a roadmap item a database read instead of a turn.
        if result.exercises:
            store.save_pages(session_id, list(result.exercises.values()), list(result.exercises))
        store.save_page(session_id, result.page, turn_id)
        return result.page

    return await _start_turn(session_id, turn_id, user.id, work)


@router.get("/{session_id}", response_model=PageResponse)
async def get_session(session_id: str, user: User = Depends(current_user)) -> PageResponse:
    """The newest page for this session -- what a reload asks for. Served from the database, so
    redrawing a screen the agent already produced never costs a model call."""
    _own_session(session_id, user)
    page = await run_in_threadpool(store.latest_page, session_id)
    if page is None:
        raise HTTPException(404, "This session has no page yet")
    return PageResponse(session_id=session_id, page=_public(page))


@router.get("/{session_id}/roadmap", response_model=PageResponse)
async def get_roadmap(session_id: str, user: User = Depends(current_user)) -> PageResponse:
    """The stored roadmap page, whatever screen the learner is on now.

    A GET because this can only ever read: the roadmap was designed and saved by the /start turn, and
    asking for it again is a lookup, not a new generation."""
    _own_session(session_id, user)
    page = await run_in_threadpool(store.roadmap_page, session_id)
    if page is None:
        raise HTTPException(404, "This session has no roadmap yet")
    return PageResponse(session_id=session_id, page=_public(page))


@router.get("/{session_id}/exercises", response_model=ExerciseListResponse)
async def list_exercises(session_id: str, user: User = Depends(current_user)) -> ExerciseListResponse:
    """The project's exercises, in roadmap order, read from stored pages."""
    _own_session(session_id, user)
    rows = await run_in_threadpool(store.exercises, session_id)
    return ExerciseListResponse(exercises=[ExerciseSummary(**row) for row in rows])


@router.get("/{session_id}/exercises/{exercise_id}", response_model=PageResponse)
async def get_exercise(
    session_id: str, exercise_id: str, user: User = Depends(current_user)
) -> PageResponse:
    """One stored exercise, draft included -- opening an exercise from the roadmap.

    A bare GET is the point: opening an exercise the agent already wrote must never be able to reach
    the agent, so there is no action id and no turn on this path at all."""
    _own_session(session_id, user)
    page = await run_in_threadpool(store.exercise_page, session_id, exercise_id)
    if page is None:
        raise HTTPException(404, "No such exercise in this session")
    return PageResponse(session_id=session_id, page=_public(page))


@router.post("/{session_id}/action", response_model=None)
async def act(
    session_id: str, body: ActionRequest, user: User = Depends(current_user)
) -> PageResponse | TurnPending:
    session_row = _own_session(session_id, user)
    action = body.action.strip()
    if not action:
        raise HTTPException(400, "action must not be empty")

    # "Back to roadmap" is the frontend's own persistent button, and it sends this reserved id whatever
    # actions the page carries. It is pure navigation: the roadmap is already stored, so answer it from
    # there. Left to fall through, it ran a whole turn to redraw a stored screen and saved the redraw as
    # a new page, which is how a navigation click ended up costing half a minute and a model call.
    if action == SHOW_ROADMAP_ACTION:
        page = await run_in_threadpool(store.roadmap_page, session_id)
        if page is None:
            raise HTTPException(404, "This session has no roadmap yet")
        return PageResponse(session_id=session_id, page=_public(page))

    # Opening an exercise the roadmap turn already wrote costs nothing: the page was generated while the
    # cloned code was in context, so it is read back rather than regenerated. Every exercise is stored
    # under its own open_action (see store.save_pages), so this one lookup covers opening an exercise,
    # going back to a previous one, and any other action the agent already answered and stored earlier.
    #
    # Except RETRY_ACTION: every error page's "Try again" button sends this same literal id (see
    # page_schema.RETRY_ACTION), and a failed turn's result is saved under it just like any other
    # action's page (below). Answering it from storage would mean the *second* click of "Try again"
    # serves back the *first* retry's own failure forever -- never calling the model again, even once
    # whatever was wrong (no credit, a network blip) is fixed. It must always run a fresh turn.
    if action != RETRY_ACTION:
        stored = await run_in_threadpool(store.page_for_action, session_id, action)
        if stored is not None:
            return PageResponse(session_id=session_id, page=_public(stored))

    turn_id = body.turn_id or uuid.uuid4().hex

    if action == RETRY_ACTION:
        # A bare "the learner triggered action 'retry' with payload: {}" tells the model nothing --
        # not the objective, not what was actually being attempted -- because seedagent drops a failed
        # turn's own instruction from its saved conversation (see loop.py's _send), so a resumed turn
        # has nothing of the failed attempt left to read either. Reconstruct what was really being
        # asked instead of resending the placeholder.
        has_roadmap = await run_in_threadpool(store.sessions_with_roadmap, [session_id])
        if session_id not in has_roadmap:
            # Still on the very first turn -- the roadmap was never designed. Replay /start's own
            # request verbatim: the objective is what the learner actually wants, and is always on
            # the session row regardless of how many retries came before this one.
            objective = session_row.objective

            def work() -> dict:
                workspace = store.workspace_for(session_id)
                message = (
                    f"Learning objective: {objective}\n\n"
                    f"Propose the project roadmap page. {agent.variety_hint()}"
                )
                result = agent.run_turn(workspace, message, False, turn_id, user.token(), True,
                                        "Thinking about your objective",
                                        github_refresh=lambda: user.refresh_or_clear())
                if result.exercises:
                    store.save_pages(session_id, list(result.exercises.values()), list(result.exercises))
                store.save_page(session_id, result.page, turn_id)
                return result.page

            return await _start_turn(session_id, turn_id, user.id, work)

        # A roadmap exists, so this is a retry of some later action that failed. Resend the real
        # action and payload it was given, not the renamed "retry" -- found by walking back past any
        # earlier retry attempts to the last action that actually meant something (see
        # store.last_real_request).
        original = await run_in_threadpool(store.last_real_request, session_id)
        retry_action, retry_payload = original if original is not None else (action, body.payload)
        opening = "Working out the next step"

        def work() -> dict:
            workspace = store.workspace_for(session_id)
            message = (
                f"The learner triggered action '{retry_action}' with payload:\n"
                f"{json.dumps(retry_payload)}\n\n"
                "Continue the experience and return the next page JSON."
            )
            result = agent.run_turn(workspace, message, True, turn_id, user.token(), False, opening,
                                    github_refresh=lambda: user.refresh_or_clear())
            # Saved under RETRY_ACTION, not retry_action: this is a retry's own result, and must stay
            # skippable (never answered from storage) like every other retry attempt.
            store.save_page(session_id, result.page, action)
            return result.page

        return await _start_turn(session_id, turn_id, user.id, work)

    # The feed's first line, before any tool has run. These turns continue an existing project rather
    # than starting from an objective, so the generic wording fits every one of them -- there is no
    # longer a submission to call out specially, since nothing in this app grades code anymore.
    opening = "Working out the next step"

    def work() -> dict:
        workspace = store.workspace_for(session_id)
        message = (
            f"The learner triggered action '{action}' with payload:\n"
            f"{json.dumps(body.payload)}\n\n"
            "Continue the experience and return the next page JSON."
        )
        result = agent.run_turn(workspace, message, True, turn_id, user.token(), False, opening,
                                github_refresh=lambda: user.refresh_or_clear())
        # The action id is stored with the page: it is what lets a later "show me this screen again"
        # be a database read rather than a re-run of the turn that produced it. The payload is stored
        # too, so a later retry of *this* action (if it fails) can resend it -- see
        # store.last_real_request.
        store.save_page(session_id, result.page, action, body.payload)
        return result.page

    return await _start_turn(session_id, turn_id, user.id, work)


@router.delete("/{session_id}")
async def delete_session(session_id: str, user: User = Depends(current_user)) -> dict:
    """Forget one of the caller's projects, at their request: its pages, its session row and its
    workspace folder (see store.delete_session).

    Ownership is checked first, so a wrong id or someone else's is a 404 -- the same answer /get gives,
    and never a hint that the session exists. A turn in flight makes it a 409 rather than a race:
    deleting the folder under a running clone would leave the turn writing into a path that is gone,
    and the learner with a page for a project that no longer exists."""
    _own_session(session_id, user)
    lock = _turn_lock(session_id)
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "A step is already running for this project -- wait for it to finish, then delete it.")
    lock.release()
    if not await run_in_threadpool(store.delete_session, session_id):
        raise HTTPException(404, "No such session")
    return {"ok": True}


@router.get("/{session_id}/download")
async def download_session(session_id: str, user: User = Depends(current_user)) -> Response:
    """Zip the session's workspace so a learner can take the project to their own machine -- the
    backend never executes their code itself (some exercises, e.g. anything GPU-bound, can't run
    here at all). Paired with the "Run locally" preset in AskAI, which explains the setup/run
    commands for whatever's actually in the project; this endpoint is just the file transfer half.

    .git directories are skipped: an exercise that clones a real upstream repo can carry a large
    history that isn't needed to run the project, only the working tree is."""
    _own_session(session_id, user)
    workspace = store.workspace_for_check(session_id)
    if not workspace.is_dir():
        raise HTTPException(404, "No such session")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in workspace.rglob("*"):
            if path.is_dir() or ".git" in path.relative_to(workspace).parts:
                continue
            zf.write(path, path.relative_to(workspace))
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{session_id}.zip"'},
    )


@router.post("/{session_id}/ask", response_model=AskResponse)
async def ask(session_id: str, body: AskRequest, user: User = Depends(current_user)) -> AskResponse:
    """The floating help widget: unlike /action, this never touches the session's page history --
    the answer is shown alongside whatever page is already on screen, not in place of it."""
    _own_session(session_id, user)
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "question must not be empty")
    workspace = store.workspace_for(session_id)
    lock = _turn_lock(session_id)
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "A turn is already running for this session")
    try:
        # user.token() can make a blocking refresh-token request to GitHub (see auth.User.token()), so
        # it goes inside the threadpool call too, not evaluated here on the event loop.
        answer = await run_in_threadpool(
            lambda: agent.ask(workspace, question, body.context, user.token(),
                              github_refresh=lambda: user.refresh_or_clear())
        )
    finally:
        lock.release()
    return AskResponse(answer=answer)


@router.post("/{session_id}/ask/warmup", status_code=204)
async def ask_warmup(session_id: str, user: User = Depends(current_user)) -> None:
    """Fired once by the frontend when a project page opens (see AskAI.tsx), before the learner has
    asked anything: pays agent.warmup()'s one-time, process-wide setup cost now rather than on their
    first real question. Not gated by the turn lock -- it never touches a turn or the page history,
    so it is safe to run alongside a /start or /action already in flight for this session."""
    _own_session(session_id, user)
    workspace = store.workspace_for(session_id)
    await run_in_threadpool(agent.warmup, workspace)
