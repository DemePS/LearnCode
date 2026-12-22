"""Validate the page JSON a turn returns, before it is stored and shown.

The prompt describes the page contract in prose and nothing enforced it: a malformed block reached the
frontend, which silently skipped it, so a broken exercise and a good one looked the same from the
server side. These models are that contract as data, so the model can be told what is wrong while it
still has the turn in hand, and re-emit before the learner ever sees it.

Two tools wrap them (see agent.py): `validate_roadmap` checks the roadmap page, `validate_exercises`
checks the exercises generated with it. Both are offered to the model as tools so validation happens
inside the turn -- a validation error is a tool result it reads and fixes, not a failed turn.

Only the structures the prompt actually specifies are required. Unknown block types are rejected
(the frontend's renderer has no branch for them), unknown *fields* are ignored rather than rejected,
so a model that adds a helpful extra key is not punished for it.
"""

import re
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# The UI's own persistent button, outside any page. Reserved because the learner's "Back to roadmap"
# always sends exactly this, whether or not the page has a button carrying it.
RESERVED_ACTION = "show_roadmap"

# The "Try again" button on every error page (see agent.py's _error_page, _malformed_reply_page,
# _billing_error_page) -- always this literal id, on purpose, unlike an exercise's own open_action:
# routes.py must treat it as the one action that is never answered from storage. Every other action id
# is meant to be stable (clicking "open_ex2" twice should show the same exercise, not run the turn
# twice), but a failed turn's own result also gets saved under whatever action produced it -- including
# a second "retry" click's own prior failure -- so without this special case, routes.py's "already
# have a stored page for this action? serve it" shortcut would serve back the first retry's failure
# forever, never actually calling the model again, even once whatever was wrong is fixed.
RETRY_ACTION = "retry"

# Action ids that look like asking for help rather than moving through the project. The learner has a
# dedicated "Ask AI" widget on screen at all times, so a page button offering a hint or a chat duplicates
# it, and the prompt already forbids it -- this is what makes the rule enforceable rather than advisory.
CHAT_ACTION_WORDS = ("hint", "help", "ask", "chat", "question", "explain", "clarify", "talk",
                     "solution", "answer")


class _Strict(BaseModel):
    """Reject unknown fields in the small leaf models only, where an added key is always a mistake."""

    model_config = ConfigDict(extra="forbid")


class Markdown(_Strict):
    type: Literal["markdown"]
    content: str


class Stat(_Strict):
    label: str
    value: str


class StatRow(_Strict):
    type: Literal["stat_row"]
    stats: list[Stat] = Field(min_length=1)


class RoadmapItem(_Strict):
    id: str
    title: str
    summary: str
    open_action: str


class Roadmap(_Strict):
    type: Literal["roadmap"]
    items: list[RoadmapItem] = Field(min_length=1)


class ActionItem(_Strict):
    """A button the learner can press.

    `action` is the whole contract: the agent invents the id and gets it back verbatim, and the UI decides
    what to write on the button from what that id turns out to mean. `label` is accepted for pages stored
    before the split (and ignored when rendering) -- the agent is no longer asked for one, because the
    button's wording is interface text: letting the model write it is how a retry button came back as
    "Retry exercise 6 with the worked shape", promising the solution the learner should be finding."""

    action: str
    label: str | None = None
    style: Literal["primary", "secondary"] = "secondary"


class Actions(_Strict):
    type: Literal["actions"]
    items: list[ActionItem] = Field(min_length=1)


Block = Annotated[
    Union[Markdown, StatRow, Roadmap, Actions],
    Field(discriminator="type"),
]


class Page(BaseModel):
    """A page as the frontend renders it. Extra keys are allowed here: "open_action" rides alongside an
    exercise's own page dict so the roadmap can link to it, and a model may add other harmless ones."""

    model_config = ConfigDict(extra="ignore")

    title: str
    subtitle: str | None = None
    blocks: list[Block] = Field(min_length=1)
    open_action: str | None = None


def chat_like_actions(page: Page) -> list[str]:
    """Action ids that hand the learner help instead of moving them onward.

    Only the id is judged, because the id is the whole of what the agent is responsible for: the button's
    wording belongs to the frontend, which derives it from the action (see ActionItem). A hint button
    written as "Show me the solution" is caught by its id -- a label can no longer smuggle an offer past
    this check, because the agent no longer writes labels."""
    found = []
    for block in page.blocks:
        if isinstance(block, Actions):
            for item in block.items:
                if _has_chat_word(item.action):
                    found.append(item.action)
    return found


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def _has_chat_word(text: str) -> bool:
    return any(w in CHAT_ACTION_WORDS for w in _words(text))


def _chat_problem(actions: list[str]) -> list[str]:
    if not actions:
        return []
    return [f"  actions contain {', '.join(repr(a) for a in actions)}, which offer help rather than moving "
            f"the learner through the project. There is already an \"Ask AI\" button on screen at all "
            f"times for exactly that: a button on the page that promises the answer tells the learner "
            f"to click instead of think."]


_MERMAID_FENCE_RE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)

# Immediately before a ";" this is mermaid's own escape for a literal quote in a label (see the
# backslash-escaped-quote check below, which tells the model to use it) -- its trailing ";" is entity
# punctuation, not the semicolon the check above is looking for, and must not be flagged by it. A
# numeric entity like "&#59;" is excluded on purpose: it still decodes to an actual ";" character, so
# it breaks the parser exactly like a raw one (see test_a_semicolon_escaped_as_an_html_entity...).
_QUOT_ENTITY_RE = re.compile(r"[#&]quot$", re.IGNORECASE)

# A flowchart edge -- an arrow, optionally with a |"label"| -- with nothing after it on its own line:
# real failure seen in production, where the model wrapped a long labelled edge onto a second line
# (`A -->|"label"|\n  B["..."]`), splitting what mermaid requires as a single unbroken statement. The
# arrow and its destination node parse as two unrelated statements instead -- a dangling edge with no
# target, then B re-declared as a lone node -- and mermaid rejects the dangling one outright.
_DANGLING_EDGE_RE = re.compile(r"(?:<?--+[-.]*[>ox]|<?==+>)(?:\|[^|\n]*\|)?[ \t]*$", re.MULTILINE)

# A `[...]`-shaped flowchart node's label: real failure seen in production, in a cylinder shape
# `F[(doc_chunks ... embedding vector(1536))]` -- mermaid's lexer always tokenizes an unquoted "("
# specially (as a shape-open), even mid-label, so a second one further in breaks the parser the same
# way the cylinder's own delimiting pair would not have. Excludes a properly quoted label (starts
# with '"', handled by the checks above) by requiring the regex not match one at all: right after
# "[" a '"' is outside the character class, so it can only match here when the label is unquoted.
_UNQUOTED_BRACKET_LABEL_RE = re.compile(r"\[([^\[\]\"\n]*)\]")


def _mermaid_problems(content: str) -> list[str]:
    """Syntax mistakes inside ```mermaid fenced blocks that are known, from real failures, to break
    mermaid's parser and fall the diagram back to showing its raw source -- not a general mermaid
    linter, just the handful of mistakes the model has actually made in practice (see PAGE_SYSTEM_PROMPT's
    mermaid rules, which this enforces rather than just asks for). The frontend's MdContent.tsx also
    patches the last two of these at render time as a safety net, but catching them here means the
    model fixes the real stored source instead of relying on that patch silently papering over it."""
    out: list[str] = []
    for block in _MERMAID_FENCE_RE.finditer(content):
        source = block.group(1)
        in_quotes = False
        line = 1
        for i, ch in enumerate(source):
            if ch == '"':
                in_quotes = not in_quotes
            elif ch == ";" and in_quotes and not _QUOT_ENTITY_RE.search(source[:i]):
                out.append(f'  A mermaid diagram has a literal ";" inside a quoted label, on line '
                           f"{line} of the diagram -- mermaid treats \";\" as a statement separator "
                           f"even mid-text, which breaks the parser. Remove it (a period or dash "
                           f'works instead), including if it is written as the entity "&#59;".')
            elif ch == "\n":
                line += 1
                if in_quotes:
                    out.append(f"  A mermaid diagram has a real line break inside a quoted label, on "
                               f"line {line - 1} of the diagram -- mermaid's label text must stay on "
                               f'the line it started on. Write "<br/>" for a line break within a '
                               f"label instead.")
        # A second pass for \" , since the quote-toggle above would flip on the closing `"` of `\"`
        # too -- easier to scan once more than to intermix the two checks.
        in_quotes = False
        line = 1
        i = 0
        while i < len(source):
            ch = source[i]
            if ch == "\n":
                line += 1
            if in_quotes and ch == "\\" and i + 1 < len(source) and source[i + 1] == '"':
                out.append(f'  A mermaid diagram has a backslash-escaped quote (\\") inside a label, '
                           f"on line {line} of the diagram -- mermaid's grammar does not support "
                           f'backslash-escaping there at all. Write "#quot;" instead (mermaid\'s own '
                           f"escape for a literal quote in a label).")
                i += 2
                continue
            if ch == '"':
                in_quotes = not in_quotes
            i += 1
        for m in _DANGLING_EDGE_RE.finditer(source):
            line_no = source.count("\n", 0, m.start()) + 1
            out.append(f"  A mermaid diagram has an edge (an arrow, optionally with a |\"label\"|) with "
                       f"nothing after it on line {line_no} of the diagram -- mermaid requires the "
                       f"destination node right after it, on the same line; splitting them onto two "
                       f"lines parses as a dangling edge with no target, which mermaid rejects. Put "
                       f"the destination node right after the arrow, on the one line.")
        for m in _UNQUOTED_BRACKET_LABEL_RE.finditer(source):
            label = m.group(1)
            if not label:
                continue
            # A properly quoted label never reaches here at all (see the regex's own comment), so an
            # unquoted one is flagged only for a "(" that is not the cylinder shape's own single
            # wrapping pair, e.g. F[(cache)] is a normal, parser-safe cylinder with label "cache".
            inner = label[1:-1] if label.startswith("(") and label.endswith(")") else label
            if "(" in inner or ")" in inner:
                line_no = source.count("\n", 0, m.start()) + 1
                out.append(f'  A mermaid diagram has an unquoted node label containing "(" or ")" on '
                           f"line {line_no} of the diagram -- mermaid's lexer always treats an "
                           f'unquoted "(" as the start of a shape, even mid-label, so a second one '
                           f'breaks the parser. Quote the whole label (`["{label}"]`) instead.')
        # A sequence diagram's message/note text (after its own ": ") is normally unquoted free text,
        # so the in_quotes-gated check above never sees a ";" written there at all -- two real
        # failures ("...it; it is NOT done", "...it; Service still has...") broke the parser exactly
        # the same way a quoted one does. A lone trailing ";" is left alone: mermaid accepts it as an
        # optional statement terminator, and nothing seen in practice has used it any other way.
        #
        # Gated on the diagram actually being a sequenceDiagram, not on a line merely looking like
        # one (an arrow and a ": " can both appear in an ordinary flowchart label too, e.g.
        # A["Time: 10:00"] --> B) -- that gate is what keeps this from re-flagging, under a
        # different message, text a flowchart's own quoted-label check above already caught.
        if not source.lstrip().startswith("sequenceDiagram"):
            continue
        for line_no, raw_line in enumerate(source.split("\n"), start=1):
            colon_at = raw_line.find(": ")
            if colon_at == -1:
                continue
            tail = raw_line[colon_at + 2:]
            scan = tail[:-1] if tail.rstrip().endswith(";") and tail.count(";") == 1 else tail
            in_q = False
            for j, ch in enumerate(scan):
                if ch == '"':
                    in_q = not in_q
                elif ch == ";" and not in_q and not _QUOT_ENTITY_RE.search(scan[:j]):
                    out.append(f'  A mermaid diagram has a literal ";" in a sequence message or note\'s '
                               f"text, on line {line_no} of the diagram -- unquoted free text breaks "
                               f'the parser on ";" exactly like a quoted label does. Remove it (a '
                               f"period or dash works instead).")
                    break
    return out


def _describe_blocks(e: ValidationError, page_index: int | None = None) -> list[str]:
    """Turn pydantic's errors into lines that name the path, which is what makes them fixable."""
    where = f"page[{page_index}]" if page_index is not None else "page"
    out = []
    for err in e.errors():
        # loc is like ("blocks", 2, "roadmap", "items") or ("blocks", 1) when the block's own "type"
        # tag is unknown. Both are reported against the field path as the model wrote it.
        loc = [str(part) for part in err["loc"]]
        if err["type"] == "union_tag_invalid":
            tag = err.get("input", {}).get("type") if isinstance(err.get("input"), dict) else None
            out.append(f"  {where}.blocks[{loc[1]}] has type {tag!r}, which is not a block type. "
                       f"Valid types: markdown, stat_row, roadmap, actions.")
            continue
        out.append(f"  {where}.{'.'.join(loc)}: {err['msg']}")
    return out


def validate_roadmap_page(payload: dict) -> list[str]:
    """Problems with the roadmap page, as short lines. Empty means it is valid.

    `payload` may be the raw {"roadmap": ..., "exercises": [...]} reply as well as the page alone, so a
    model that passes the whole turn's reply gets it judged rather than told the shape is wrong."""
    candidate = payload.get("roadmap") if isinstance(payload, dict) else None
    if not isinstance(candidate, dict):
        candidate = payload
    problems: list[str] = []
    try:
        page = Page.model_validate(candidate)
    except ValidationError as e:
        problems.extend(_describe_blocks(e))
        # A block that failed to parse cannot be inspected below (no typed object exists for it), but
        # its siblings can, so fall back to the parts of the payload that are shaped as expected and
        # report every problem in one pass rather than one problem per turn.
        for block in candidate.get("blocks", []) if isinstance(candidate.get("blocks"), list) else []:
            if isinstance(block, dict) and block.get("type") == "roadmap":
                problems.extend(_roadmap_item_problems(block.get("items")))
        return problems

    roadmaps = [b for b in page.blocks if isinstance(b, Roadmap)]
    if not roadmaps:
        problems.append('  The roadmap page has no block of type "roadmap": the learner has nothing '
                        "to click, so no exercise can ever be opened.")
    for block in roadmaps:
        problems.extend(_roadmap_item_problems(block.items))
    problems.extend(_chat_problem(chat_like_actions(page)))
    problems.extend(_page_mermaid_problems(page))
    return problems


def _page_mermaid_problems(page: Page) -> list[str]:
    out = []
    for block in page.blocks:
        if isinstance(block, Markdown):
            out.extend(_mermaid_problems(block.content))
    return out


def _roadmap_item_problems(items) -> list[str]:
    """Duplicate ids and open_actions, from either parsed items or raw dicts."""
    out = []
    for field_name in ("id", "open_action"):
        values = [(getattr(i, field_name, None) if not isinstance(i, dict) else i.get(field_name))
                  for i in items]
        values = [v for v in values if isinstance(v, str)]
        dupes = sorted({v for v in values if values.count(v) > 1})
        if dupes:
            out.append(f"  Roadmap item {field_name}s are not unique: {', '.join(dupes)}. Each exercise "
                       f"is looked up by its open_action, so these cannot be told apart.")
    return out


def validate_exercises(payload: dict, roadmap: dict | None = None) -> list[str]:
    """Problems with the exercises generated alongside a roadmap, or with how they link to it.

    When `roadmap` is given (the parsed roadmap page), the link is checked in both directions: every
    roadmap item must have an exercise that opens it, and every exercise must be reachable from an item.
    An exercise that no item points at can never be opened, and an item with no exercise becomes a
    button that runs a needless turn."""
    problems: list[str] = []
    listed = payload.get("exercises") if isinstance(payload, dict) else None
    if not isinstance(listed, list) or not listed:
        return ["  The reply has no \"exercises\" list. The roadmap's items would then have no exercise "
                "to open, and clicking one would have to run a whole new turn."]

    seen: dict[str, int] = {}
    for index, exercise in enumerate(listed):
        if not isinstance(exercise, dict):
            problems.append(f"  page[{index}] is not an object.")
            continue
        open_action = exercise.get("open_action")
        if not isinstance(open_action, str) or not open_action.strip():
            problems.append(f"  page[{index}] ({exercise.get('title', 'untitled')!r}) has no "
                            f"\"open_action\", so the roadmap cannot link to it and it can never be "
                            f"opened. Set it to the matching roadmap item's open_action.")
        else:
            seen.setdefault(open_action.strip(), index)
        try:
            page = Page.model_validate(exercise)
        except ValidationError as e:
            problems.extend(_describe_blocks(e, index))
            continue
        if not any(isinstance(b, Markdown) for b in page.blocks):
            problems.append(f"  page[{index}] ({page.title!r}) has no \"markdown\" block, so there is "
                            f"nothing for the learner to read or build from.")
        if not any(isinstance(b, Actions) for b in page.blocks):
            problems.append(f"  page[{index}] ({page.title!r}) has no \"actions\" block, so there is no "
                            f"way for the learner to move on from it -- there is no editor's Submit "
                            f"button here to replace it.")
        problems.extend(_chat_problem(chat_like_actions(page)))
        problems.extend(f"  page[{index}]: {p.strip()}" for p in _page_mermaid_problems(page))

    if isinstance(roadmap, dict):
        items = [
            item
            for block in roadmap.get("blocks", [])
            if isinstance(block, dict) and block.get("type") == "roadmap"
            for item in block.get("items", [])
            if isinstance(item, dict)
        ]
        wanted = [item.get("open_action") for item in items if isinstance(item.get("open_action"), str)]
        for action in wanted:
            if action not in seen:
                problems.append(f"  Roadmap item with open_action {action!r} has no exercise in the "
                                f"list, so clicking it would have to run a whole new turn.")
        titles = {item.get("open_action"): item.get("title") for item in items}
        for action in seen:
            if wanted and action not in wanted:
                problems.append(f"  The exercise for open_action {action!r} matches no roadmap item. "
                                f"Nothing can open it. Roadmap open_actions are: "
                                f"{', '.join(repr(w) for w in wanted)}.")
    return problems


def _report(problems: list[str], what: str, *, plural: bool = False) -> str:
    verb = "are" if plural else "is"
    if not problems:
        return f"{what} {verb} valid."
    return (f"{what} {verb} not valid. Fix these and return the corrected JSON:\n"
            + "\n".join(problems))
