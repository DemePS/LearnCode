"""Signing in with GitHub, and the per-learner identity every other route depends on.

A GitHub OAuth App (not a GitHub App: an app installation token only sees the repositories the app is
installed on, so it cannot search public projects). No scopes are requested -- identity and public
search need none, and asking for `repo` would demand far more trust than this app can justify.

The token never leaves the server: the browser holds only an opaque random cookie, and the token is
used on the learner's behalf inside a turn. That is deliberate and load-bearing -- a token handed to
the browser (or accepted from a client header) would make this server a credential passthrough
proxy, and any caller could replay a stolen token through our app.
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select

from . import db

_log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth")

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"

COOKIE_NAME = "learncode_session"
STATE_COOKIE_NAME = "learncode_oauth_state"
SESSION_DAYS = 1

# An anonymous visitor's identity, set by app/templates.py the moment they click "Continue with this
# roadmap" (never just for browsing) -- long-lived like the real session cookie, not httpOnly-only by
# necessity but set the same way, since it must survive the full round trip to GitHub and back. Named
# here, not in templates.py, so github_callback can read it without that module importing this one
# back (templates.py already imports auth.py, for system_user_id and hash_session_id).
GUEST_COOKIE_NAME = "learncode_guest"
GUEST_COOKIE_DAYS = 7

# The fixed identity used when auth is switched off, so a local run has a stable owner for its
# sessions. Never a real GitHub id, so it cannot collide with a signed-in learner's account.
_LOCAL_GITHUB_ID = -1

# The fixed identity that owns the two reference-roadmap templates (see app/templates.py) and, in
# between "Continue with this roadmap" and sign-in, a visitor's not-yet-claimed copy of one. Never a
# real GitHub id, and distinct from _LOCAL_GITHUB_ID so the two sentinels can never collide with each
# other either.
_SYSTEM_GITHUB_ID = -2


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def auth_disabled() -> bool:
    return _env("LEARNCODE_AUTH").lower() in ("off", "0", "false", "no")


def _fernet() -> Fernet:
    """The key that protects stored GitHub tokens. Built on first use rather than at import, so
    importing this module (as tests do) never requires the full configuration."""
    key = _env("LEARNCODE_SECRET_KEY")
    if not key:
        raise RuntimeError(
            "LEARNCODE_SECRET_KEY is not set. Generate one with:\n"
            '  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )
    return Fernet(key.encode())


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt_token(blob: str | None) -> str | None:
    """The plaintext token, or None if there is none or it cannot be read (a key that changed since
    the row was written). Returns None rather than raising: a missing token just means the GitHub
    tools fall back to the shared anonymous budget, which is a degradation, not a failure."""
    if not blob:
        return None
    try:
        return _fernet().decrypt(blob.encode()).decode()
    except (InvalidToken, ValueError):
        _log.warning("Stored GitHub token could not be decrypted; treating the user as tokenless.")
        return None


def _clear_token(row: "db.User") -> None:
    """Wipe every stored GitHub credential on this row (not committed -- the caller owns the session,
    since both call sites already have other changes or none to make in the same transaction)."""
    row.token_encrypted = None
    row.refresh_token_encrypted = None
    row.token_expires_at = None


def _refresh_access_token(user_id: int) -> str | None:
    """Exchanges this user's stored refresh token for a new access token and persists the result,
    returning the new plaintext access token.

    Only ever called when `token_expires_at` is set (see User.token()), i.e. only for an OAuth App
    with expiring tokens turned on -- so `refresh_token_encrypted` is expected to be set too. Returns
    None, with every stored token cleared, when it isn't (nothing to refresh with) or GitHub refuses
    the refresh token itself (revoked, or past its own, longer expiry): that is not recoverable here,
    and clearing it means the account falls back cleanly to anonymous GitHub access instead of this
    same doomed refresh being retried on every subsequent turn. The learner's own fix is to sign in
    again -- see github_lookup.py's 401 message, which already says so."""
    with db.session_scope() as s:
        row = s.get(db.User, user_id)
        if row is None:
            return None
        refresh_token = decrypt_token(row.refresh_token_encrypted)
        if not refresh_token:
            return None
        try:
            response = httpx.post(
                GITHUB_TOKEN_URL,
                data={
                    "client_id": _env("GITHUB_CLIENT_ID"),
                    "client_secret": _env("GITHUB_CLIENT_SECRET"),
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
                headers={"Accept": "application/json"},
                timeout=20,
            )
            body = response.json() if response.status_code == 200 else {}
        except httpx.HTTPError:
            body = {}
        new_token = body.get("access_token")
        if not new_token:
            _clear_token(row)
            s.commit()
            return None
        row.token_encrypted = encrypt_token(new_token)
        new_refresh = body.get("refresh_token")
        if new_refresh:
            row.refresh_token_encrypted = encrypt_token(new_refresh)
        expires_in = body.get("expires_in")
        row.token_expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=int(expires_in)) if expires_in else None
        )
        s.commit()
        return new_token


def hash_session_id(raw: str) -> str:
    """SHA-256 of the cookie value. Only this is stored: a dump of auth_sessions cannot be replayed
    as a login, for the same reason passwords are hashed rather than encrypted."""
    return hashlib.sha256(raw.encode()).hexdigest()


def _base_url(request: Request) -> str:
    return (_env("LEARNCODE_BASE_URL") or str(request.base_url)).rstrip("/")


def _secure_cookies() -> bool:
    return _base_url_configured().startswith("https://")


def _base_url_configured() -> str:
    return _env("LEARNCODE_BASE_URL")


def ensure_auth_configured() -> None:
    """Fail fast at startup with one clear message rather than a confusing 500 on the first sign-in.

    Skipped entirely when auth is off, which is what makes a local run possible without registering
    an OAuth app."""
    if auth_disabled():
        _log.warning(
            "LEARNCODE_AUTH=off: every request runs as a single local user with no GitHub identity. "
            "This is for local development only -- never deploy with it."
        )
        return
    missing = [n for n in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "LEARNCODE_BASE_URL",
                           "LEARNCODE_SECRET_KEY") if not _env(n)]
    if missing:
        raise RuntimeError(
            "GitHub sign-in is not configured. Set " + ", ".join(missing) + " (see backend/.env.example), "
            "or set LEARNCODE_AUTH=off for local development without accounts."
        )


class User:
    """The signed-in learner, as the routes see them: the database row plus the one method routes
    actually need. A thin wrapper rather than returning the ORM row itself, so the token is only ever
    obtained by explicitly asking for it (see the invariants in the module docstring)."""

    def __init__(self, row: db.User):
        self._row = row
        self.id = row.id
        self.login = row.login
        self.name = row.name
        self.avatar_url = row.avatar_url
        self.is_admin = row.is_admin

    def token(self) -> str | None:
        """The plaintext GitHub token to send right now. Refreshes first if `token_expires_at` is set
        and close to (or past) expiry -- only accounts whose OAuth App has expiring tokens turned on
        ever have that set at all, so a classic, non-expiring token is returned exactly as stored,
        with no extra request. A 2-minute margin so a turn that reads this and then spends minutes
        calling GitHub never crosses the real expiry mid-turn."""
        expires_at = self._row.token_expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at is not None and expires_at <= datetime.now(timezone.utc) + timedelta(minutes=2):
            return _refresh_access_token(self._row.id)
        return decrypt_token(self._row.token_encrypted)

    def refresh_or_clear(self) -> str | None:
        """Called mid-turn, from github_lookup's refresh_token tool, after a GitHub call came back 401
        despite token() handing it a token that looked fine. Unlike token()'s own proactive refresh,
        this is never a no-op: an expiring token is refreshed (GitHub revoked it early, for a reason
        `token_expires_at` could not see); a classic, non-expiring token has nothing to refresh, so it
        is wiped outright -- a 401 is proof enough that it is dead, and only signing in again can fix
        that. Either way, the result is persisted (see _refresh_access_token and _clear_token) and
        reused: this account starts its *next* turn from the same outcome, not from the same doomed
        token read back out of the database."""
        if self._row.token_expires_at is not None:
            return _refresh_access_token(self._row.id)
        with db.session_scope() as s:
            row = s.get(db.User, self._row.id)
            if row is not None:
                _clear_token(row)
                s.commit()
        return None


def _local_user() -> db.User:
    """The single user used when auth is off, created on first sighting."""
    with db.session_scope() as s:
        row = s.scalar(select(db.User).where(db.User.github_id == _LOCAL_GITHUB_ID))
        if row is None:
            row = db.User(github_id=_LOCAL_GITHUB_ID, login="local", name="Local development")
            s.add(row)
            s.commit()
        return row


def system_user_id() -> int:
    """The id of the fixed account that owns the reference-roadmap templates and any not-yet-claimed
    guest copy of one (see app/templates.py), created on first sighting. Never signed in to and never
    shown anywhere a learner's own account would be, so there is no `User` wrapper for it -- callers
    only ever need the row's id, as a foreign key."""
    with db.session_scope() as s:
        row = s.scalar(select(db.User).where(db.User.github_id == _SYSTEM_GITHUB_ID))
        if row is None:
            row = db.User(github_id=_SYSTEM_GITHUB_ID, login="learncode-system", name="LearnCode")
            s.add(row)
            s.commit()
        return row.id


def current_user(request: Request) -> User:
    """FastAPI dependency: the caller, or 401.

    Reads the opaque cookie, looks up its hash, and checks the expiry. The raw cookie value is never
    stored anywhere, so this is the only way back to a user."""
    if auth_disabled():
        return User(_local_user())

    raw = request.cookies.get(COOKIE_NAME)
    if not raw:
        raise HTTPException(401, "Not signed in")
    with db.session_scope() as s:
        row = s.get(db.AuthSession, hash_session_id(raw))
        if row is None:
            raise HTTPException(401, "Not signed in")
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            s.delete(row)  # a stale cookie is cleaned up on use, so the table cannot grow forever
            s.commit()
            raise HTTPException(401, "Session expired")
        user = s.get(db.User, row.user_id)
        if user is None:
            raise HTTPException(401, "Not signed in")
        return User(user)


def require_admin(user: User = Depends(current_user)) -> User:
    """FastAPI dependency: the caller, or 403 if they are not an admin.

    Built on current_user (not a separate cookie check), so an admin route still 401s a signed-out
    caller rather than a misleading 403 -- "not an admin" and "not signed in at all" are different
    facts, and current_user already tells them apart."""
    if not user.is_admin:
        raise HTTPException(403, "Admin access required")
    return user


def optional_user(request: Request) -> User | None:
    """The caller if they are signed in, else None -- for the one endpoint that must answer anonymously
    (the progress poll: a turn can be watched from a page that loaded before sign-in state was known, and
    an unknown turn is not an error). Ownership is still enforced there: a signed-in learner only ever
    sees their own turn's feed (progress.owns), so this is not an opening for one learner to watch
    another's activity. Every route that does real work uses current_user and 401s instead."""
    try:
        return current_user(request)
    except HTTPException:
        return None


@router.get("/github/login")
async def github_login(request: Request) -> RedirectResponse:
    """Send the learner to GitHub. The random `state` is kept in a short-lived httpOnly cookie and
    checked on the way back, which is what stops an attacker from feeding us someone else's code."""
    if auth_disabled():
        raise HTTPException(400, "Sign-in is disabled (LEARNCODE_AUTH=off)")
    state = secrets.token_urlsafe(24)
    redirect_uri = f"{_base_url(request)}/api/auth/github/callback"
    url = (
        f"{GITHUB_AUTHORIZE_URL}?client_id={_env('GITHUB_CLIENT_ID')}"
        f"&redirect_uri={redirect_uri}&state={state}"
        # No `scope` parameter at all: identity and public repository search need no permission.
    )
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        STATE_COOKIE_NAME, state, max_age=600, httponly=True, samesite="lax",
        secure=_secure_cookies(),
    )
    return response


@router.get("/github/callback")
async def github_callback(request: Request, code: str = "", state: str = "") -> RedirectResponse:
    """Exchange the code for a token, identify the learner, and start a session.

    The exchange happens here, server-side, because it needs the client secret -- which is also why
    the token can stay on this side of the wire."""
    if auth_disabled():
        raise HTTPException(400, "Sign-in is disabled (LEARNCODE_AUTH=off)")
    expected = request.cookies.get(STATE_COOKIE_NAME)
    if not state or not expected or not secrets.compare_digest(state, expected):
        # 400 rather than a redirect: a mismatched state means the flow did not start here, and
        # silently continuing would be the actual vulnerability.
        raise HTTPException(400, "OAuth state did not match")
    if not code:
        raise HTTPException(400, "Missing authorization code")

    redirect_uri = f"{_base_url(request)}/api/auth/github/callback"
    async with httpx.AsyncClient(timeout=20) as client:
        token_response = await client.post(
            GITHUB_TOKEN_URL,
            data={
                "client_id": _env("GITHUB_CLIENT_ID"),
                "client_secret": _env("GITHUB_CLIENT_SECRET"),
                "code": code,
                "redirect_uri": redirect_uri,
            },
            headers={"Accept": "application/json"},
        )
        if token_response.status_code != 200:
            raise HTTPException(400, "GitHub rejected the authorization code")
        token_body = token_response.json()
        token = token_body.get("access_token")
        if not token:
            raise HTTPException(400, "GitHub did not return an access token")
        # Present only when this OAuth App has "expiring user tokens" turned on; absent, these stay
        # None forever and auth.User.token() never tries to refresh (see its own docstring).
        refresh_token = token_body.get("refresh_token")
        expires_in = token_body.get("expires_in")

        user_response = await client.get(
            GITHUB_USER_URL,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "User-Agent": "learncode"},
        )
        if user_response.status_code != 200:
            raise HTTPException(400, "Could not read the GitHub profile")
        profile = user_response.json()

    github_id = profile.get("id")
    login = profile.get("login")
    if github_id is None or not login:
        raise HTTPException(400, "GitHub profile was missing an id or login")

    now = datetime.now(timezone.utc)
    with db.session_scope() as s:
        row = s.scalar(select(db.User).where(db.User.github_id == int(github_id)))
        if row is None:
            row = db.User(github_id=int(github_id), login=login)
            s.add(row)
        row.login = login
        row.name = profile.get("name")
        row.avatar_url = profile.get("avatar_url")
        row.token_encrypted = encrypt_token(token)
        row.refresh_token_encrypted = encrypt_token(refresh_token) if refresh_token else None
        row.token_expires_at = (
            now + timedelta(seconds=int(expires_in)) if expires_in else None
        )
        row.last_login_at = now
        # One-time bootstrap: the only way an is_admin row ever starts out True. Checked on every
        # login (not just creation) so setting the env var after someone's first sign-in still works,
        # and left in place indefinitely -- it is a no-op once the row already matches.
        bootstrap_login = _env("LEARNCODE_BOOTSTRAP_ADMIN_LOGIN")
        if bootstrap_login and login == bootstrap_login:
            row.is_admin = True
        s.commit()
        user_id = row.id

        raw = secrets.token_urlsafe(32)
        s.add(
            db.AuthSession(
                id_hash=hash_session_id(raw),
                user_id=user_id,
                expires_at=now + timedelta(days=SESSION_DAYS),
            )
        )
        s.commit()

    # A guest copy made by "Continue with this roadmap" before this sign-in (see app/templates.py):
    # claim it into the account that just signed in, so it shows up in their own project list with
    # nothing regenerated. Local import: store.py must not import auth.py back (auth.system_user_id is
    # what templates.py calls to create the guest copy in the first place).
    from . import store

    landing = "/"
    guest_raw = request.cookies.get(GUEST_COOKIE_NAME)
    if guest_raw:
        claimed = store.claim_guest_sessions(hash_session_id(guest_raw), user_id)
        if len(claimed) == 1:
            # Land them straight back on the roadmap they asked to continue, not the project list --
            # claiming more than one guest project at once has no single "the" roadmap to land on, so
            # that case (two "Continue" clicks before ever signing in) falls back to the list below.
            landing = f"/projects/{claimed[0]}/roadmap"

    response = RedirectResponse(landing, status_code=302)
    response.set_cookie(
        COOKIE_NAME, raw, max_age=SESSION_DAYS * 24 * 3600, httponly=True, samesite="lax",
        secure=_secure_cookies(),
    )
    # The state cookie and the guest cookie have both done their job: the state cookie proved this
    # callback started here, and the guest cookie (if any) has already been read above -- there is
    # nothing left to claim, and leaving either would let a stale value sit in the browser.
    response.delete_cookie(STATE_COOKIE_NAME)
    if guest_raw:
        response.delete_cookie(GUEST_COOKIE_NAME)
    return response


@router.post("/logout")
async def logout(request: Request) -> Response:
    """Drop the server-side session, and the cookie that points to it. Deleting the row (not just the
    cookie) is the part that matters -- the cookie is useless on its own, but leaving the row would
    leave a working credential behind -- and clearing the cookie too means the browser's next request
    can't resurrect a 401 from a value that no longer resolves to anything."""
    raw = request.cookies.get(COOKIE_NAME)
    if raw:
        with db.session_scope() as s:
            row = s.get(db.AuthSession, hash_session_id(raw))
            if row is not None:
                s.delete(row)
                s.commit()
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE_NAME)
    return response


@router.get("/me")
async def me(user: User = Depends(current_user)) -> dict[str, str | bool | None]:
    """Who the browser is signed in as, or 401. Never includes the token (module docstring)."""
    return {
        "login": user.login,
        "name": user.name,
        "avatar_url": user.avatar_url,
        "is_admin": user.is_admin,
    }
