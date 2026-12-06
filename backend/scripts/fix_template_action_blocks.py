"""One-off: repair two action-block defects found by review in the generated template fixtures
(app/template_fixtures/<slug>/pages.json), without any model call -- the correct target for every
exercise's "actions" block is fully determined by the roadmap's own item order, which every
correctly-generated exercise in these fixtures already follows (exactly one item, pointing at the
next roadmap item, or at "show_roadmap" for the last one):

1. ai-agent-python: all 10 originally-generated exercises (open_setup..open_wrap_up) have no
   "actions" block at all -- a dead end, no way to move on. (open_budget_guard, generated in a
   later follow-up turn, already has one.)
2. Two actions blocks point at an action that does not exist anywhere in their roadmap
   (open_budget_guard -> open_trace_log; fullstack-js-aws's open_ci_cd -> open_production_ops) --
   invented by a turn with no visibility into the real sequence, rather than the real next step.

Run once, by hand, from backend/:
    uv run python -m scripts.fix_template_action_blocks
"""

from __future__ import annotations

import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "app" / "template_fixtures"
SLUGS = ["ai-agent-python", "fullstack-js-aws"]


def fix_one(slug: str) -> None:
    pages_file = FIXTURES_DIR / slug / "pages.json"
    data = json.loads(pages_file.read_text(encoding="utf-8"))

    roadmap_entry = next(e for e in data if not e.get("action"))
    roadmap_block = next(b for b in roadmap_entry["page"]["blocks"] if b["type"] == "roadmap")
    order = [item["open_action"] for item in roadmap_block["items"]]

    changed = 0
    for entry in data:
        action = entry.get("action")
        if not action or action not in order:
            continue
        idx = order.index(action)
        expected_next = order[idx + 1] if idx < len(order) - 1 else "show_roadmap"
        expected_style = "primary" if expected_next != "show_roadmap" else "secondary"
        blocks = entry["page"]["blocks"]
        actions_block = next((b for b in blocks if b["type"] == "actions"), None)
        correct_item = {"action": expected_next, "style": expected_style}
        if actions_block is None:
            blocks.append({"type": "actions", "items": [correct_item]})
            print(f"{slug}: {action}: added missing actions block -> {expected_next!r}")
            changed += 1
        elif actions_block["items"] != [correct_item]:
            before = actions_block["items"]
            actions_block["items"] = [correct_item]
            print(f"{slug}: {action}: fixed actions block {before!r} -> [{correct_item!r}]")
            changed += 1

    if changed:
        pages_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"{slug}: {changed} exercise(s) changed.")


if __name__ == "__main__":
    for slug in SLUGS:
        fix_one(slug)
