"""The reference roadmaps shown to a visitor before they sign in.

Generated once, by hand, through the real agent pipeline (see scripts/generate_templates.py) --
never regenerated per visitor, and never live: a visitor only ever reads rows this process already
wrote. That is what makes anonymous browsing free to serve (a database read, same as any stored page)
and "Continue with this roadmap" free to grant (a row copy, no model call) regardless of how many
people click it.

Three things a signed-out visitor can do here, none of them touching the model:
  - list the templates and read their roadmaps (every item's title and summary, including the
    locked ones -- nothing sensitive about a title)
  - read the first FREE_EXERCISES exercises of either one in full
  - ask to "Continue with this roadmap": copies the whole thing (all exercises, not just the free
    ones) into a real project tagged with a guest cookie, claimed into their account the moment they
    sign in (see auth.py's github_callback and store.claim_guest_sessions)
"""

from __future__ import annotations

import os
import secrets

from fastapi import APIRouter, HTTPException, Request, Response

from . import store
from .auth import GUEST_COOKIE_DAYS, GUEST_COOKIE_NAME, hash_session_id, system_user_id
from .schemas import ContinueTemplateResponse, TemplateListResponse, TemplatePageResponse, TemplateSummary

router = APIRouter(prefix="/api/templates")


def _secure_cookie() -> bool:
    """Whether the guest cookie should be marked Secure -- same rule as auth.py's own cookies
    (LEARNCODE_BASE_URL is https), duplicated rather than imported: auth._secure_cookies() is a
    private helper of that module, not part of what it exposes to the rest of the app."""
    return (os.environ.get("LEARNCODE_BASE_URL") or "").strip().startswith("https://")

# Filled in once, by scripts/generate_templates.py, after it runs each objective through the real
# roadmap turn and prints the session id it landed on -- not looked up by objective text at request
# time, so a route here never has to guess which of possibly several sessions with a similar objective
# is actually "the" reference template.
TEMPLATES: dict[str, dict[str, str]] = {
    "ai-agent-python": {
        "session_id": "f6c3df43b1ad4a3caf8bf0f1b8b7437a",
        "level": "Beginner Python",
        "category": "Agentic AI",
    },
    "fullstack-js-aws": {
        "session_id": "a1e2caa7e2b84a5dbb8c4e7c6c9b9b61",
        "level": "Beginner",
        "category": "Full-Stack Developer",
    },
    "ai-engineering-triagedesk": {
        "session_id": "becafe2a732645398713171e23d6bdc7",
        "level": "AI engineering",
        "category": "AI Engineering",
    },
}

# How many of a template's exercises a signed-out visitor may open. Enforced here, server-side, on
# get_template_exercise -- hiding the rest in the UI is presentation, not the actual gate.
FREE_EXERCISES = 3


def _template(slug: str) -> dict[str, str]:
    info = TEMPLATES.get(slug)
    if info is None:
        raise HTTPException(404, "No such template")
    return info


@router.get("", response_model=TemplateListResponse)
async def list_templates() -> TemplateListResponse:
    out = []
    for slug, info in TEMPLATES.items():
        row = store.get_session(info["session_id"])
        if row is None:
            continue  # not generated yet, or its row was lost -- skip rather than 500 the whole list
        out.append(
            TemplateSummary(
                slug=slug, objective=row.objective, title=row.title,
                level=info["level"], category=info["category"],
            )
        )
    return TemplateListResponse(templates=out)


@router.get("/{slug}/roadmap", response_model=TemplatePageResponse)
async def get_template_roadmap(slug: str) -> TemplatePageResponse:
    info = _template(slug)
    page = store.roadmap_page(info["session_id"])
    if page is None:
        raise HTTPException(404, "This template has no roadmap yet")
    return TemplatePageResponse(page=page)


@router.get("/{slug}/exercises/{exercise_id}", response_model=TemplatePageResponse)
async def get_template_exercise(slug: str, exercise_id: str) -> TemplatePageResponse:
    info = _template(slug)
    ordered = store.exercises(info["session_id"])
    index = next((i for i, e in enumerate(ordered) if e["open_action"] == exercise_id), None)
    if index is None:
        raise HTTPException(404, "No such exercise in this template")
    if index >= FREE_EXERCISES:
        raise HTTPException(403, "Sign in with GitHub to unlock this exercise")
    page = store.exercise_page(info["session_id"], exercise_id)
    if page is None:
        raise HTTPException(404, "No such exercise in this template")
    return TemplatePageResponse(page=page)


@router.post("/{slug}/continue", response_model=ContinueTemplateResponse)
async def continue_template(slug: str, request: Request, response: Response) -> ContinueTemplateResponse:
    """"Continue with this roadmap", before sign-in: copy the whole template (every exercise, not just
    the free ones) into a real project tagged with this browser's guest cookie, minting one first if
    this is its first time asking. The copy becomes the visitor's own project -- with nothing
    regenerated -- the moment they actually sign in (see auth.py's github_callback)."""
    info = _template(slug)
    raw = request.cookies.get(GUEST_COOKIE_NAME)
    if not raw:
        raw = secrets.token_urlsafe(32)
        response.set_cookie(
            GUEST_COOKIE_NAME, raw, max_age=GUEST_COOKIE_DAYS * 24 * 3600, httponly=True,
            samesite="lax", secure=_secure_cookie(),
        )
    new_id = store.clone_template_for_guest(info["session_id"], hash_session_id(raw), system_user_id())
    return ContinueTemplateResponse(session_id=new_id)
