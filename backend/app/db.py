"""The database: accounts, learning sessions, and every page the agent has produced.

Deliberately synchronous. The agent's turns are blocking anyway (seedagent's loop is sync and the
routes already push it onto a worker thread), so an async driver would only add a second concurrency
model to reason about without making anything faster. Routes call these helpers through
run_in_threadpool for the same reason.

SQLite is the default because a single server process needs no more than that, but nothing here is
SQLite-specific -- LEARNCODE_DATABASE_URL swaps in Postgres (see configure())."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

DATA_DIR = Path(os.environ.get("LEARNCODE_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))

_DEFAULT_PATH = DATA_DIR / "learncode.db"


def _default_url() -> str:
    _DEFAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{_DEFAULT_PATH}"


class Base(DeclarativeBase):
    pass


class User(Base):
    """One GitHub account. `token_encrypted` holds the Fernet ciphertext of their OAuth token: the
    plaintext exists only for the duration of a turn, because several turns run at once and a shared
    token would leak one learner's rate limit (and identity) into another's requests.

    `refresh_token_encrypted` and `token_expires_at` are only ever set when GitHub's OAuth App has
    expiring tokens turned on -- plain, non-expiring OAuth tokens leave both None forever, and nothing
    here behaves any differently for them. When they are set, auth.User.token() exchanges the refresh
    token for a new access token shortly before expiry, so a turn never spends a token GitHub is about
    to (or already does) reject with 401 -- see auth.py's module docstring for why that mattered."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    github_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    login: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255))
    avatar_url: Mapped[str | None] = mapped_column(String(1024))
    token_encrypted: Mapped[str | None] = mapped_column(String(2048))
    refresh_token_encrypted: Mapped[str | None] = mapped_column(String(2048))
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The source of truth for who can reach /api/admin/*. LEARNCODE_BOOTSTRAP_ADMIN_LOGIN (see
    # auth.py's github_callback) is only how the first row gets this set to True -- granting or
    # revoking it afterwards is a row update, not an env var.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AuthSession(Base):
    """A signed-in browser. The cookie carries a random value; only its SHA-256 is stored, so a dump
    of this table cannot be replayed as a login (the same reason passwords are hashed, not encrypted:
    nothing ever needs to read the original back)."""

    __tablename__ = "auth_sessions"

    id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class LearnSession(Base):
    """A learner's project. The id doubles as the seedagent workspace folder name on disk; the row is
    the authority on who owns it, so a request can no longer reach someone else's workspace just by
    guessing a directory name.

    The row exists from the moment /start is first called -- before the roadmap turn has ever run."""

    __tablename__ = "learn_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    objective: Mapped[str] = mapped_column(String(2000), nullable=False)
    # The roadmap turn's own short title for this project (see store.set_title), null until that turn
    # completes -- the row exists from /start, before the roadmap has ever run.
    title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # SHA-256 of an anonymous visitor's guest cookie (see app/templates.py), same hashing idea as
    # AuthSession.id_hash and for the same reason -- a dump of this table must not be replayable as
    # the guest who can claim the project. Set only on a project created by "Continue with this
    # roadmap" before sign-in, under the system account (see store.SYSTEM_GITHUB_ID); cleared the
    # moment it is claimed into a real account on sign-in (see auth.py's github_callback), at which
    # point user_id already points at the real owner and this column goes back to null for good.
    guest_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # The turn currently running for this session, if any -- set right before the background thread
    # starts (see routes._start_turn) and cleared once it finishes, success or failure (see
    # routes._run_turn_in_background). Persisted rather than kept only in the frontend's own memory so
    # that *any* tab (a reload, a different device, "My projects" in another tab) can discover and
    # resume watching a turn it did not itself start -- progress.py's in-memory feed already has the
    # turn's live steps, this is just the pointer to find it by.
    active_turn_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Page(Base):
    """Every page the agent has produced, in order. Keeping the whole history rather than only the
    last one is what lets a learner go back to an exercise they already reached without paying for
    another model call. `kind` is derived from the blocks (see classify_page) so error pages can be
    skipped when answering "what is on screen" but kept for diagnostics."""

    __tablename__ = "pages"
    # One exercise per open_action: the roadmap turn generates them all ahead of time, and a click on a
    # roadmap item is answered by reading the row back instead of running a turn, so that lookup is by
    # (session_id, action) and needs the index rather than a scan of the session's whole history.
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_pages_session_seq"),
        Index("ix_pages_session_action", "session_id", "action"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("learn_sessions.id"), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str | None] = mapped_column(String(255))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    # The inbound payload of the action that produced this page (None for /start's own roadmap turn,
    # which has no payload to speak of). Kept so a later RETRY_ACTION page -- which carries no payload
    # of its own -- can be resolved back to what the learner actually asked for; see
    # store.last_real_request.
    request_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class AskExchange(Base):
    """One question-and-answer pair from the floating help widget ("Ask AI"), kept so a later
    question in the same session can build on an earlier one.

    agent.ask() deliberately never persists its own exchange into the session's main seedagent
    conversation (see that function's own docstring: leaving it there would make the next run_turn,
    resuming the same conversation, see a tool call -- read_project -- its own turn never offers).
    That means the side channel has no memory of its own unless something else keeps it -- this table
    is that something else: store.ask_history reads the last few rows back and agent.ask() folds them
    into the question it sends, as plain text, entirely separate from seedagent's own conversation
    file."""

    __tablename__ = "ask_exchanges"
    __table_args__ = (Index("ix_ask_exchanges_session_seq", "session_id", "seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("learn_sessions.id"), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(String(4000), nullable=False)
    answer: Mapped[str] = mapped_column(String(8000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


def classify_page(page: dict) -> str:
    """Which shape of page this is.

    The backend deliberately never interprets what a roadmap or an exercise *means* (the agent invents
    both at runtime -- see PAGE_SYSTEM_PROMPT). The one exception is this label, which exists only so
    "show me the newest non-broken page" can tell a failure apart from a real screen. An exercise is
    told apart by its own `open_action` (set only on the pages the roadmap turn writes alongside the
    roadmap -- see store.save_pages), not by its block types: every exercise is markdown-and-actions,
    the same shape a later action's own reply can have, so the block types alone cannot tell the two
    apart. A roadmap block takes priority over open_action (the roadmap page itself never carries one,
    so this is belt and braces)."""
    if page.get("_error"):
        return "error"
    types = {b.get("type") for b in page.get("blocks") or [] if isinstance(b, dict)}
    if "roadmap" in types:
        return "roadmap"
    if page.get("open_action"):
        return "exercise"
    return "page"


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_initialised = False


def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        # check_same_thread=False because each turn runs on a worker thread, and the app may answer
        # several at once; SQLAlchemy's pool is what actually keeps that safe.
        engine = create_engine(url, connect_args={"check_same_thread": False}, future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - driver callback
            # WAL lets a reader (a page refetch) run while a turn is writing a page, instead of
            # blocking on SQLite's default whole-file lock. foreign_keys is off by default in SQLite,
            # so the FKs declared above would otherwise not be enforced. busy_timeout absorbs the
            # brief overlap of two concurrent writes rather than raising "database is locked".
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        return engine
    return create_engine(url, future=True)


def configure(url: str | None = None) -> None:
    """Point the module at `url` (or the environment's default) and dispose the previous engine.

    Tests call this to get an isolated database, and init() calls it lazily so importing this module
    never touches the filesystem -- which matters because tests build a TestClient without a
    lifespan, so no startup hook would ever run."""
    global _engine, _SessionLocal, _initialised
    if _engine is not None:
        _engine.dispose()
    _engine = _make_engine(url or os.environ.get("LEARNCODE_DATABASE_URL") or _default_url())
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    _initialised = False


def _ensure_columns() -> None:
    """One-off migration for columns a running deployment's table already has but the current model
    doesn't, or vice versa: create_all() only creates missing TABLES, it never alters one that's
    already there, so without this a column retired from the model would linger forever on the RDS
    Postgres instance in production (and on any local sqlite db from before the retirement) -- dead
    weight no ORM query ever reads but that stays in every row forever otherwise -- and a column the
    model just gained (like `title` below) would never exist there at all, making every query against
    it fail on a deployment that predates this change.

    Drops clarify_question/clarify_history, left over from a deterministic pre-roadmap clarifying pass
    that no longer exists (see git history): the agent now asks whatever it needs with the ask_human
    tool, inside the roadmap turn itself, so nothing persists that state anymore.

    Adds `title`, nullable so every row already there (including ones from before this column existed)
    reads back as None rather than failing -- store.sessions_for falls back to `objective` for those.

    Adds `pages.request_payload` the same way, nullable so existing rows (and the roadmap turn, which
    has none) read back as None -- store.last_real_request skips rows where it is missing rather than
    treating that as an empty payload that's actually meaningful.

    Adds `learn_sessions.guest_token_hash` the same way: nullable, so every existing row (owned by a
    real signed-in learner already) reads back as None, which is exactly "not a guest-created, unclaimed
    project" -- the only state those rows could ever have been in anyway.

    Adds `users.refresh_token_encrypted` and `users.token_expires_at`, both nullable, so every account
    that signed in before these existed reads back as None -- exactly the same as an account whose
    OAuth token simply never expires, which is the only state auth.py treats differently (it refreshes
    only when `token_expires_at` is set).

    Adds `learn_sessions.active_turn_id` the same way: nullable, so every existing row reads back as
    None, which is exactly "no turn running right now" -- the only state any of them could be in, since
    this column did not exist to record one before."""
    inspector = inspect(_engine)
    if "users" in inspector.get_table_names():
        existing_user_cols = {c["name"] for c in inspector.get_columns("users")}
        with _engine.begin() as conn:
            if "refresh_token_encrypted" not in existing_user_cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN refresh_token_encrypted VARCHAR(2048)")
            if "token_expires_at" not in existing_user_cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN token_expires_at TIMESTAMP")
    if "learn_sessions" in inspector.get_table_names():
        existing = {c["name"] for c in inspector.get_columns("learn_sessions")}
        with _engine.begin() as conn:
            for column in ("clarify_question", "clarify_history"):
                if column in existing:
                    conn.exec_driver_sql(f"ALTER TABLE learn_sessions DROP COLUMN {column}")
            if "title" not in existing:
                conn.exec_driver_sql("ALTER TABLE learn_sessions ADD COLUMN title VARCHAR(300)")
            if "guest_token_hash" not in existing:
                conn.exec_driver_sql("ALTER TABLE learn_sessions ADD COLUMN guest_token_hash VARCHAR(64)")
            if "active_turn_id" not in existing:
                conn.exec_driver_sql("ALTER TABLE learn_sessions ADD COLUMN active_turn_id VARCHAR(64)")
    if "pages" in inspector.get_table_names():
        existing_page_cols = {c["name"] for c in inspector.get_columns("pages")}
        if "request_payload" not in existing_page_cols:
            with _engine.begin() as conn:
                conn.exec_driver_sql("ALTER TABLE pages ADD COLUMN request_payload JSON")


def _ready() -> sessionmaker[Session]:
    """The session factory, creating the schema first if need be. Idempotent: create_all() checks
    what already exists, so calling this on every request costs one cheap query, and calling it twice
    in a process is harmless."""
    global _initialised
    if _SessionLocal is None:
        configure()
    assert _SessionLocal is not None
    if not _initialised:
        Base.metadata.create_all(_engine)
        _ensure_columns()
        _initialised = True
    return _SessionLocal


def init_db() -> None:
    """Create any missing tables. Called lazily by _ready(); exposed for tests and startup."""
    _ready()


def session_scope() -> Session:
    """A new Session. Callers own commit/close (see the `with db.session_scope() as s:` idiom)."""
    return _ready()()
