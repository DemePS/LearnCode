"""One-off: generate_templates.py's own run left ai-agent-python's roadmap item
'open_budget_guard' with no exercise (a graceful, by-design skip -- see agent.py's
_write_exercises docstring: "a hiccup on one exercise must never fail the roadmap itself").

That's fine for a live session (the learner's click just falls back to a turn), but this
template is a static fixture served to every signed-out visitor, so it's worth completing
once rather than leaving the one gap. Resumes the same (still on-disk) generation session and
asks for just that exercise, then re-exports pages.json.

Run once, by hand, from backend/:
    uv run python -m scripts.fix_missing_exercise
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import agent, db, store  # noqa: E402

SLUG = "ai-agent-python"
SESSION_ID = "f6c3df43b1ad4a3caf8bf0f1b8b7437a"
OPEN_ACTION = "open_budget_guard"
ITEM_ID = "budget_guard"
TITLE = "Stop the agent from running away"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "app" / "template_fixtures"


def main() -> None:
    workspace = store.workspace_for(SESSION_ID)
    message = (
        f"Now write the full exercise page for roadmap item {ITEM_ID!r} "
        f"(open_action={OPEN_ACTION!r}, title: {TITLE!r}). Reply with exactly one page object: "
        "that exercise alone."
    )
    result = agent.run_turn(workspace, message, True, "", None, False, "Writing the missing exercise")
    page = result.page
    if not isinstance(page.get("blocks"), list):
        raise SystemExit(f"Still no usable exercise: {page}")
    page["open_action"] = OPEN_ACTION
    store.save_page(SESSION_ID, page, OPEN_ACTION)
    print(f"Saved exercise for {OPEN_ACTION!r}: {page.get('title')!r}")

    out_dir = FIXTURES_DIR / SLUG
    with db.session_scope() as s:
        rows = (
            s.query(db.Page)
            .filter(db.Page.session_id == SESSION_ID)
            .order_by(db.Page.seq)
            .all()
        )
        pages = [{"action": r.action, "page": r.payload} for r in rows]
    (out_dir / "pages.json").write_text(json.dumps(pages, indent=2), encoding="utf-8")
    print(f"Re-exported {out_dir / 'pages.json'} ({len(pages)} pages).")


if __name__ == "__main__":
    main()
