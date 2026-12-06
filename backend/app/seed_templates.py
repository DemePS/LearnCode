"""Loads the two reference-roadmap fixtures (see scripts/generate_templates.py) into the database
at startup, so app/templates.py's TEMPLATES exist on any fresh deployment without ever needing
direct access to a production database -- the same "fix up the schema on startup" shape as
db._ensure_columns(), just inserting rows instead of altering columns.

Idempotent and cheap to call on every startup: skipped per template the instant its fixed
session_id already has a row, so a deployment that already seeded them (or a local dev db from
before this existed) does nothing here."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import store
from .auth import system_user_id
from .templates import TEMPLATES

FIXTURES_DIR = Path(__file__).resolve().parent / "template_fixtures"


def seed_templates() -> None:
    for slug, info in TEMPLATES.items():
        session_id = info["session_id"]
        if store.get_session(session_id) is not None:
            continue
        fixture_dir = FIXTURES_DIR / slug
        pages_file = fixture_dir / "pages.json"
        meta_file = fixture_dir / "meta.json"
        if not pages_file.is_file() or not meta_file.is_file():
            continue  # not generated yet -- list_templates already skips a template with no row
        objective = json.loads(meta_file.read_text(encoding="utf-8"))["objective"]
        pages = json.loads(pages_file.read_text(encoding="utf-8"))

        store.create_session(session_id, system_user_id(), objective)
        for entry in pages:
            store.save_page(session_id, entry["page"], entry.get("action") or None)

        workspace_src = fixture_dir / "workspace"
        if workspace_src.is_dir():
            shutil.copytree(workspace_src, store.workspace_for(session_id), dirs_exist_ok=True)
