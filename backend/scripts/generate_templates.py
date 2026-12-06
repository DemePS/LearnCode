"""One-off: run the real roadmap turn for each reference-roadmap template and export its pages and
workspace as fixtures bundled with the app (see app/seed_templates.py, which seeds them into any
fresh database at startup).

Run once, by hand, from backend/:
    uv run python -m scripts.generate_templates

Not part of the app's runtime at all -- this is how the fixtures in app/template_fixtures/ were
produced in the first place, kept so they can be regenerated later if the two objectives ever change.
Needs a model configured (DEEPSEEK_API_KEY or ANTHROPIC_API_KEY); LEARNCODE_AUTH can be left off, and
LEARNCODE_DATA_DIR should point somewhere throwaway -- this writes a real session via the real turn,
then reads it back out to fixture files, and the database/workspace it wrote to are not reused for
anything else.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Must run before importing app.db: DATA_DIR is computed at that module's import time, so setting
# this any later (as a previous version of this script did, inside the __main__ block below) is a
# no-op and silently writes to the real dev database instead of a throwaway one.
os.environ.setdefault("LEARNCODE_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data" / "_template_gen"))

from app import agent, db, store  # noqa: E402

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "app" / "template_fixtures"

# slug -> (fixed session id baked into app/templates.py's TEMPLATES, the learning objective)
TEMPLATES = {
    "ai-agent-python": (
        "f6c3df43b1ad4a3caf8bf0f1b8b7437a",
        "Build an AI agent with Python, for a complete beginner to Python",
    ),
    "fullstack-js-aws": (
        "a1e2caa7e2b84a5dbb8c4e7c6c9b9b61",
        "Build a full-stack web app with JavaScript, deployed on AWS with CI/CD, for a complete beginner",
    ),
}


def generate_one(slug: str, session_id: str, objective: str) -> None:
    print(f"\n=== {slug}: {objective!r} ===")
    store.create_session(session_id, user_id=_system_user_id(), objective=objective)
    workspace = store.workspace_for(session_id)
    message = f"Learning objective: {objective}\n\nPropose the project roadmap page. {agent.variety_hint()}"
    result = agent.run_turn(workspace, message, False, "", None, True, "Thinking about your objective")
    if result.exercises:
        store.save_pages(session_id, list(result.exercises.values()), list(result.exercises))
    store.save_page(session_id, result.page, "")

    out_dir = FIXTURES_DIR / slug
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    with db.session_scope() as s:
        rows = (
            s.query(db.Page)
            .filter(db.Page.session_id == session_id)
            .order_by(db.Page.seq)
            .all()
        )
        pages = [{"action": r.action, "page": r.payload} for r in rows]
    (out_dir / "pages.json").write_text(json.dumps(pages, indent=2), encoding="utf-8")
    (out_dir / "meta.json").write_text(json.dumps({"objective": objective}, indent=2), encoding="utf-8")

    workspace_out = out_dir / "workspace"
    if workspace.is_dir():
        shutil.copytree(workspace, workspace_out, ignore=shutil.ignore_patterns(".git"))
    size_mb = sum(f.stat().st_size for f in workspace_out.rglob("*") if f.is_file()) / 1_048_576 if workspace_out.is_dir() else 0
    print(f"Wrote {out_dir} ({len(pages)} pages, workspace {size_mb:.1f} MB)")


def _system_user_id() -> int:
    with db.session_scope() as s:
        from sqlalchemy import select

        row = s.scalar(select(db.User).where(db.User.github_id == -2))
        if row is None:
            row = db.User(github_id=-2, login="learncode-system", name="LearnCode")
            s.add(row)
            s.commit()
        return row.id


if __name__ == "__main__":
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    for slug, (session_id, objective) in TEMPLATES.items():
        generate_one(slug, session_id, objective)
    print("\nDone. Fixtures are in app/template_fixtures/<slug>/.")
