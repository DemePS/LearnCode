"""Where a learning session lives: one project folder per session on disk (seedagent needs a real
directory, and keeps that project's conversation there for `resume=True`), and every page we have
rendered for it in the database.

The database is the authority on what a session is and who owns it. The folder is just a working
directory the agent reads and writes while it works -- which is exactly why the id is validated
before it is ever joined onto a path (see ensure_session_id)."""

from __future__ import annotations

import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from . import db

# The only shape a session id may have: 32 lowercase hex characters (uuid4().hex). Anchored, so
# ".." -- or "../../etc", or an absolute path, or a Windows drive letter, or anything with a
# separator in it -- cannot match. This is a whitelist rather than a blacklist of "..": a session id
# arrives straight from the URL, and workspace_for() joins it onto the workspaces directory, so
# without this a request for /api/learn/../action would hand the agent a workspace of backend/data/ --
# where read_file, grep, list_directory and delete_clone would expose every other learner's project.
SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _data_dir() -> Path:
    """The data directory, read from the environment on every call.

    Not a module constant: the value is configurable (LEARNCODE_DATA_DIR), and resolving it once at
    import would silently ignore any later change -- which is exactly the kind of bug that makes a
    test pass against one directory while the app writes to another."""
    return Path(os.environ.get("LEARNCODE_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))


def workspaces_dir() -> Path:
    return _data_dir() / "workspaces"


def new_session_id() -> str:
    return uuid.uuid4().hex


def ensure_session_id(session_id: str) -> str:
    """Return the id if it is well formed, else raise ValueError. Called before any filesystem or
    database access, so a malformed id can never reach either."""
    if not isinstance(session_id, str) or not SESSION_ID_RE.match(session_id):
        raise ValueError(f"Invalid session id: {session_id!r}")
    return session_id


def workspace_for(session_id: str) -> Path:
    """The session's working directory, created if needed.

    Raises ValueError for a malformed id rather than merely returning a odd path: callers turn that
    into a 404, and there is no legitimate reason for one to reach here."""
    ensure_session_id(session_id)
    root = workspaces_dir()
    path = root / session_id
    # Belt and braces: even with the id validated, prove where this resolved to. Path objects with an
    # absolute right-hand side discard the left, and a symlinked data directory could redirect outside
    # it, so the check is on the resolved target rather than on the string.
    resolved = path.resolve()
    if root.resolve() not in resolved.parents:
        raise ValueError(f"Session path escapes the workspace directory: {resolved}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def workspace_for_check(session_id: str) -> Path:
    """Like workspace_for, but never creates the folder -- used to answer "does this session exist"
    without side effects."""
    ensure_session_id(session_id)
    return workspaces_dir() / session_id


def create_session(session_id: str, user_id: int, objective: str) -> db.LearnSession:
    """Register a new session, owned by `user_id`. Ownership lives here rather than in the folder name
    so that "is this session mine?" is a row lookup instead of a guessable directory."""
    ensure_session_id(session_id)
    with db.session_scope() as s:
        row = db.LearnSession(id=session_id, user_id=user_id, objective=objective)
        s.add(row)
        s.commit()
        return row




def get_session(session_id: str) -> db.LearnSession | None:
    """The session row, or None for a malformed id or an unknown one -- callers answer 404 either way,
    so a bad id and a missing session are indistinguishable from outside."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return None
    with db.session_scope() as s:
        return s.get(db.LearnSession, session_id)


def owned_by(session_id: str, user_id: int) -> bool:
    row = get_session(session_id)
    return row is not None and row.user_id == user_id


def set_active_turn(session_id: str, turn_id: str) -> None:
    """Records that this turn is now running for this session (see routes._start_turn), so any tab --
    not just the one that started it -- can discover it later via sessions_for/SessionSummary and
    resume watching it."""
    with db.session_scope() as s:
        row = s.get(db.LearnSession, session_id)
        if row is not None:
            row.active_turn_id = turn_id
            s.commit()


def clear_active_turn(session_id: str) -> None:
    """Undoes set_active_turn once a turn finishes, success or failure (see
    routes._run_turn_in_background) -- a no-op if the session was deleted mid-turn."""
    with db.session_scope() as s:
        row = s.get(db.LearnSession, session_id)
        if row is not None:
            row.active_turn_id = None
            s.commit()


def sessions_for(user_id: int) -> list[db.LearnSession]:
    """The learner's sessions, most recently touched first."""
    with db.session_scope() as s:
        return (
            s.query(db.LearnSession)
            .filter(db.LearnSession.user_id == user_id)
            .order_by(db.LearnSession.updated_at.desc())
            .all()
        )


def sessions_with_roadmap(session_ids: list[str]) -> set[str]:
    """Which of these sessions already have a roadmap page saved -- i.e. are actually done designing,
    not just "has a title".

    `title` looked like the obvious signal (null until the roadmap turn completes -- see
    SessionSummary.title) until a session that predates the `title` column itself (added by the
    migration in db._ensure_columns, never backfilled) turned out to have the exact same null title as
    one still mid-turn: an already-finished project with no title on record read, to the project list,
    as still generating, forever. Whether a roadmap page exists is unaffected by that migration and
    cannot go stale the same way, so it is what store.sessions_for's caller should ask instead."""
    if not session_ids:
        return set()
    with db.session_scope() as s:
        rows = (
            s.query(db.Page.session_id)
            .filter(db.Page.session_id.in_(session_ids), db.Page.kind == "roadmap")
            .distinct()
            .all()
        )
    return {r[0] for r in rows}


def clone_template_for_guest(template_session_id: str, guest_hash: str, owner_user_id: int) -> str:
    """Copy a reference-roadmap template's full roadmap and every exercise -- and its on-disk
    workspace -- into a brand-new project tagged with this guest's hash, so a visitor who clicks
    "Continue with this roadmap" before signing in gets a real, independent project immediately: no
    model call, since the content already exists (see app/templates.py).

    Idempotent per (guest, template): a second call with the same guest_hash for the same template
    reuses the copy already made (matched by objective, which is copied verbatim from the template and
    distinct between the two templates) rather than creating another -- so clicking "Continue" twice
    before sign-in does not pile up duplicate projects. `owner_user_id` is the system account that
    holds a guest copy until auth.py's github_callback claims it (store.claim_guest_sessions); passed in
    rather than looked up here so this module stays independent of auth.py."""
    template_row = get_session(template_session_id)
    if template_row is None:
        raise ValueError(f"No such template session: {template_session_id!r}")

    with db.session_scope() as s:
        existing = (
            s.query(db.LearnSession)
            .filter(
                db.LearnSession.guest_token_hash == guest_hash,
                db.LearnSession.objective == template_row.objective,
            )
            .order_by(db.LearnSession.created_at.desc())
            .first()
        )
        if existing is not None:
            return existing.id

    new_id = new_session_id()
    with db.session_scope() as s:
        s.add(
            db.LearnSession(
                id=new_id,
                user_id=owner_user_id,
                objective=template_row.objective,
                title=template_row.title,
                guest_token_hash=guest_hash,
            )
        )
        s.commit()

    # Copy every page (roadmap + exercises) as fresh rows under the new session id, in the template's
    # own order -- a read then a normal save_pages, not a raw row copy, so seq is allocated the usual
    # way and this has to know nothing about the Page shape beyond what save_pages already takes.
    with db.session_scope() as s:
        template_pages = (
            s.query(db.Page)
            .filter(db.Page.session_id == template_session_id)
            .order_by(db.Page.seq)
            .all()
        )
        pages = [p.payload for p in template_pages]
        actions = [p.action for p in template_pages]
    if pages:
        save_pages(new_id, pages, actions)

    # The workspace (the cloned repository and files on disk): needed so the copy can still be
    # downloaded, and so the agent has something to resume from if an action past the free exercises
    # is triggered once the learner has signed in.
    template_workspace = workspace_for_check(template_session_id)
    if template_workspace.is_dir():
        shutil.copytree(template_workspace, workspace_for(new_id), dirs_exist_ok=True)

    return new_id


def claim_guest_sessions(guest_hash: str, user_id: int) -> list[str]:
    """Reassign every not-yet-claimed guest project tagged with this hash to the now-authenticated
    user, and return their ids. Called once, right after sign-in (see auth.py's github_callback) --
    this is the whole point of the guest cookie: a "Continue with this roadmap" copy made before
    sign-in shows up in the new account's own project list immediately, with nothing regenerated."""
    with db.session_scope() as s:
        rows = s.query(db.LearnSession).filter(db.LearnSession.guest_token_hash == guest_hash).all()
        ids = [r.id for r in rows]
        for row in rows:
            row.user_id = user_id
            row.guest_token_hash = None
        s.commit()
        return ids


def delete_session(session_id: str) -> bool:
    """Forget a session: its pages, its row, and the workspace folder with the clones in it.

    The caller must have established ownership first -- this erases whatever it is given, deliberately:
    deleting a project is the learner saying "I am done with this", so keeping the pages would leave
    rows no screen can reach, and keeping the folder would leave multi-megabyte clones nobody will
    open again. Returns False for an id that is malformed or already gone, which the caller answers
    with a 404 rather than pretending it deleted something."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return False
    with db.session_scope() as s:
        row = s.get(db.LearnSession, session_id)
        if row is None:
            return False
        # Everything that points at the session (db.Page.session_id and db.AskExchange.session_id,
        # both enforced foreign keys) first, or the database refuses the session row's own delete --
        # a real failure this once missed: AskExchange arrived after this function was written, and
        # deleting a session that had ever used "Ask AI" started failing with a ForeignKeyViolation
        # the caller never saw cleanly (it surfaced as a stuck-looking delete, not a clear error).
        s.query(db.Page).filter(db.Page.session_id == session_id).delete()
        s.query(db.AskExchange).filter(db.AskExchange.session_id == session_id).delete()
        s.delete(row)
        s.commit()
    shutil.rmtree(workspace_for_check(session_id), ignore_errors=True)
    return True


def save_pages(session_id: str, pages: list[dict], actions: list[str | None]) -> list[db.Page]:
    """Append several pages produced by one turn, in order, in a single transaction.

    The roadmap turn returns the roadmap plus every exercise it invented, so they must all be committed
    together: a learner clicking an exercise must never find the roadmap stored and its exercises
    missing. seq is allocated once and incremented here, and the unique constraint still guarantees it.
    """
    ensure_session_id(session_id)
    for attempt in (0, 1):
        with db.session_scope() as s:
            highest = (
                s.query(db.Page.seq)
                .filter(db.Page.session_id == session_id)
                .order_by(db.Page.seq.desc())
                .limit(1)
                .scalar()
            )
            rows = []
            for offset, page in enumerate(pages, 1):
                row = db.Page(
                    session_id=session_id,
                    seq=(highest or 0) + offset,
                    kind=db.classify_page(page),
                    action=actions[offset - 1] if offset - 1 < len(actions) else None,
                    payload=page,
                )
                s.add(row)
                rows.append(row)
            row_session = s.get(db.LearnSession, session_id)
            if row_session is not None:
                row_session.updated_at = datetime.now(timezone.utc)
            try:
                s.commit()
            except IntegrityError:
                if attempt:
                    raise
                continue  # someone took one of these seq values first; recompute and try once more
            return rows
    raise RuntimeError("unreachable")


# What agent.py's _cancelled_page looked like before it carried a "_cancelled" marker. Those rows are
# still in the database, so they are recognised by their exact content.
_OLD_CANCELLED_BLOCKS = [{"type": "markdown", "content": "This step was cancelled before it finished."}]


def _is_cancelled(page: object) -> bool:
    """Whether a stored page is only the stub of a turn the learner stopped mid-way."""
    if not isinstance(page, dict):
        return False
    return bool(page.get("_cancelled")) or (
        page.get("title") == "Cancelled" and page.get("blocks") == _OLD_CANCELLED_BLOCKS)


def page_for_action(session_id: str, action: str) -> dict | None:
    """The stored page for one action id, newest first, or None if no turn ever produced one.

    The stub of a cancelled turn is skipped: serving it back would block that step for good, since the
    caller only runs a turn when nothing is stored.

    What makes a roadmap item free to open: the exercise was generated with the roadmap, so this is a
    database read rather than a model call. None means "no stored page" and the caller runs a turn."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return None
    with db.session_scope() as s:
        rows = (
            s.query(db.Page)
            .filter(db.Page.session_id == session_id, db.Page.action == action)
            .order_by(db.Page.seq.desc())
            .all()
        )
        return next((row.payload for row in rows if not _is_cancelled(row.payload)), None)


def last_real_request(session_id: str) -> tuple[str, dict] | None:
    """The action id and payload the learner actually last triggered, skipping over any RETRY_ACTION
    rows -- a retry's own result is saved under that same literal id (see routes.py's /action), so it
    carries no payload of its own and is not what the learner meant to do.

    This is what lets clicking "Try again" on a later action's failure resend the real thing that was
    attempted, instead of the contentless "the learner triggered action 'retry'" a bare retry id would
    otherwise produce. None if this session has never saved a non-retry action (e.g. it's still on its
    very first, unfinished roadmap turn -- see routes.py, which handles that case by replaying the
    objective instead of calling this)."""
    from .page_schema import RETRY_ACTION

    try:
        ensure_session_id(session_id)
    except ValueError:
        return None
    with db.session_scope() as s:
        row = (
            s.query(db.Page)
            .filter(db.Page.session_id == session_id, db.Page.action.isnot(None),
                    db.Page.action != RETRY_ACTION)
            .order_by(db.Page.seq.desc())
            .first()
        )
    if row is None:
        return None
    return row.action, (row.request_payload or {})


def exercise_page(session_id: str, open_action: str) -> dict | None:
    """The stored exercise whose own open_action is this one, or None.

    An exercise is stored under its own open_action as soon as the roadmap turn writes it (see
    save_pages), so this is exactly page_for_action -- kept as its own name because "open this
    exercise" reads better than "the page for this action" at the call site."""
    return page_for_action(session_id, open_action)


def exercises(session_id: str) -> list[dict]:
    """Every stored exercise for this session, as the small row shape a list needs.

    The exercises were all written in one turn (the roadmap turn, while the clone was in context), so
    they are the rows carrying their own open_action (see db.classify_page); a page produced later by
    an action never is one. Read newest-first and keep the first sighting of each open_action, so a
    re-generated exercise wins over the one it replaced instead of both being listed."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return []
    with db.session_scope() as s:
        rows = (
            s.query(db.Page)
            .filter(db.Page.session_id == session_id, db.Page.kind == "exercise")
            .order_by(db.Page.seq.desc())
            .all()
        )
    seen: dict[str, dict] = {}
    for row in rows:
        payload = row.payload
        open_action = payload.get("open_action") if isinstance(payload, dict) else None
        if not isinstance(open_action, str) or not open_action or open_action in seen:
            continue
        seen[open_action] = {"open_action": open_action, "title": payload.get("title") or ""}
    # The roadmap's order, not the newest-first read order: this list is shown as the project's
    # exercises, and reversing a reverse would put a re-generated exercise first.
    return list(reversed(list(seen.values())))


def save_page(
    session_id: str, page: dict, action: str | None = None, request_payload: dict | None = None
) -> db.Page:
    """Append the page the agent just produced, as the next seq for this session.

    seq is allocated inside the write rather than from a counter kept in memory, so two turns can
    never hand out the same number. The unique constraint on (session_id, seq) is the real guarantee;
    the retry covers the narrow window where two writers read the same maximum.

    `request_payload` is the inbound payload that triggered this turn (not the page it produced --
    that's `page`), kept so a RETRY_ACTION page saved later can be traced back to it; see
    last_real_request."""
    ensure_session_id(session_id)
    for attempt in (0, 1):
        with db.session_scope() as s:
            highest = (
                s.query(db.Page.seq)
                .filter(db.Page.session_id == session_id)
                .order_by(db.Page.seq.desc())
                .limit(1)
                .scalar()
            )
            row = db.Page(
                session_id=session_id,
                seq=(highest or 0) + 1,
                kind=db.classify_page(page),
                action=action,
                payload=page,
                request_payload=request_payload,
            )
            s.add(row)
            row_session = s.get(db.LearnSession, session_id)
            if row_session is not None:
                row_session.updated_at = datetime.now(timezone.utc)
                # The roadmap turn's own short title for the project (see schemas.SessionSummary),
                # picked up here rather than passed in separately: this is the one place that already
                # sees the roadmap page the moment it is stored, and a session only ever gets one, at
                # the very start (see routes.py's /start).
                if row.kind == "roadmap":
                    title = page.get("title")
                    if isinstance(title, str) and title.strip():
                        row_session.title = title.strip()[:300]
            try:
                s.commit()
            except IntegrityError:
                if attempt:
                    raise
                continue  # someone took this seq first; recompute and try once more
            return row
    raise RuntimeError("unreachable")


def roadmap_page(session_id: str) -> dict | None:
    """The session's roadmap page, or None if no turn has produced one.

    "Back to roadmap" is navigation, not a request: the page is already stored, so it is read back
    instead of being regenerated. Without this the reserved action fell through to a full turn -- half a
    minute to redraw a screen that was in the database, and the regenerated copy was saved as a new page,
    pushing the learner's real history aside."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return None
    with db.session_scope() as s:
        rows = (
            s.query(db.Page)
            .filter(db.Page.session_id == session_id, db.Page.kind != "error")
            .order_by(db.Page.seq.desc())
            .all()
        )
    for row in rows:
        blocks = row.payload.get("blocks") if isinstance(row.payload, dict) else None
        if isinstance(blocks, list) and any(
            isinstance(b, dict) and b.get("type") == "roadmap" for b in blocks
        ):
            return row.payload
    return None


def latest_page(session_id: str) -> dict | None:
    """The newest page worth showing, or None if this session has none.

    Error pages are stored (they are the only trace of a failed turn) but skipped here, so a browser
    refresh after a model failure redraws the learner's last good screen instead of replacing it with
    "Something went wrong". A cancelled-turn page (agent.py's _cancelled_page, marked "_cancelled") is
    skipped the same way: it's a stub for the one step the learner stopped mid-way, not a replacement
    for whatever real content -- the roadmap, an earlier exercise -- this project already has. Filtered
    in Python, not SQL: the marker lives inside the JSON payload, and a session's page count is small
    enough that scanning it back-to-front costs nothing worth a database-specific JSON query for."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return None
    with db.session_scope() as s:
        rows = (
            s.query(db.Page)
            .filter(db.Page.session_id == session_id, db.Page.kind != "error")
            .order_by(db.Page.seq.desc())
            .all()
        )
        return next((row.payload for row in rows if not _is_cancelled(row.payload)), None)


# How many recent exchanges ask_history hands back to agent.ask(): enough for a short back-and-forth
# to make sense, bounded so a long-lived session asking many questions doesn't grow the prompt it's
# folded into without end.
ASK_HISTORY_LIMIT = 6


def save_ask_exchange(session_id: str, question: str, answer: str) -> None:
    """Record one Ask AI question/answer, read back later by ask_history. No retry-on-collision loop
    here (contrast save_pages): the /ask route already holds this session's turn lock for the whole
    call, so two exchanges for the same session can never race for the same seq.

    A malformed id is skipped rather than raised (same leniency as ask_history): this is best-effort
    memory for a side channel, not core functionality worth failing the whole answer over, and tests
    exercise agent.ask() directly against workspace names that are not real session ids."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return
    with db.session_scope() as s:
        highest = (
            s.query(db.AskExchange.seq)
            .filter(db.AskExchange.session_id == session_id)
            .order_by(db.AskExchange.seq.desc())
            .limit(1)
            .scalar()
        )
        s.add(db.AskExchange(
            session_id=session_id, seq=(highest or 0) + 1,
            question=question[:4000], answer=answer[:8000],
        ))
        s.commit()


def ask_history(session_id: str, limit: int = ASK_HISTORY_LIMIT) -> list[tuple[str, str]]:
    """The session's most recent Ask AI exchanges, oldest first -- what agent.ask() folds into the
    next question so the side channel has some memory of its own (see AskExchange's own docstring)."""
    try:
        ensure_session_id(session_id)
    except ValueError:
        return []
    with db.session_scope() as s:
        rows = (
            s.query(db.AskExchange)
            .filter(db.AskExchange.session_id == session_id)
            .order_by(db.AskExchange.seq.desc())
            .limit(limit)
            .all()
        )
        return [(row.question, row.answer) for row in reversed(rows)]
