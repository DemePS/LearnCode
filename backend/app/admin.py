"""The admin panel's API: usage stats, every user and their sessions, and the ability to inspect or
delete any session regardless of who owns it.

Every route here requires require_admin (see auth.py) -- is_admin lives on the user row, and the only
way a row ever starts out True is the LEARNCODE_BOOTSTRAP_ADMIN_LOGIN check in github_callback."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from starlette.concurrency import run_in_threadpool

from . import db, store
from .auth import require_admin

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


@router.get("/stats")
async def stats() -> dict[str, int]:
    def _run() -> dict[str, int]:
        with db.session_scope() as s:
            return {
                "users": s.query(func.count(db.User.id)).scalar() or 0,
                "sessions": s.query(func.count(db.LearnSession.id)).scalar() or 0,
                "pages": s.query(func.count(db.Page.id)).scalar() or 0,
            }

    return await run_in_threadpool(_run)


@router.get("/users")
async def list_users() -> list[dict]:
    def _run() -> list[dict]:
        with db.session_scope() as s:
            counts = dict(
                s.query(db.LearnSession.user_id, func.count(db.LearnSession.id))
                .group_by(db.LearnSession.user_id)
                .all()
            )
            rows = s.query(db.User).order_by(db.User.created_at.desc()).all()
            return [
                {
                    "id": row.id,
                    "login": row.login,
                    "name": row.name,
                    "avatar_url": row.avatar_url,
                    "is_admin": row.is_admin,
                    "created_at": row.created_at.isoformat(),
                    "last_login_at": row.last_login_at.isoformat() if row.last_login_at else None,
                    "session_count": counts.get(row.id, 0),
                }
                for row in rows
            ]

    return await run_in_threadpool(_run)


@router.get("/users/{user_id}/sessions")
async def list_user_sessions(user_id: int) -> list[dict]:
    def _run() -> list[dict]:
        with db.session_scope() as s:
            if s.get(db.User, user_id) is None:
                raise HTTPException(404, "No such user")
            rows = (
                s.query(db.LearnSession)
                .filter(db.LearnSession.user_id == user_id)
                .order_by(db.LearnSession.updated_at.desc())
                .all()
            )
            counts = dict(
                s.query(db.Page.session_id, func.count(db.Page.id))
                .filter(db.Page.session_id.in_([row.id for row in rows]))
                .group_by(db.Page.session_id)
                .all()
            )
            return [
                {
                    "id": row.id,
                    "objective": row.objective,
                    "created_at": row.created_at.isoformat(),
                    "updated_at": row.updated_at.isoformat(),
                    "page_count": counts.get(row.id, 0),
                }
                for row in rows
            ]

    return await run_in_threadpool(_run)


@router.get("/sessions/{session_id}")
async def session_detail(session_id: str) -> dict:
    def _run() -> dict:
        with db.session_scope() as s:
            row = s.get(db.LearnSession, session_id)
            if row is None:
                raise HTTPException(404, "No such session")
            owner = s.get(db.User, row.user_id)
            pages = (
                s.query(db.Page)
                .filter(db.Page.session_id == session_id)
                .order_by(db.Page.seq.asc())
                .all()
            )
            return {
                "id": row.id,
                "user_id": row.user_id,
                "user_login": owner.login if owner else None,
                "objective": row.objective,
                "created_at": row.created_at.isoformat(),
                "updated_at": row.updated_at.isoformat(),
                "pages": [
                    {
                        "seq": p.seq,
                        "kind": p.kind,
                        "action": p.action,
                        "created_at": p.created_at.isoformat(),
                        "payload": p.payload,
                    }
                    for p in pages
                ],
            }

    return await run_in_threadpool(_run)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    """Delete any learner's session -- store.delete_session takes an id alone, with no ownership
    check, which is exactly right for an admin route (see routes.py's own delete for the owned one)."""
    if not await run_in_threadpool(store.delete_session, session_id):
        raise HTTPException(404, "No such session")
    return {"ok": True}
