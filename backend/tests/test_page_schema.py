"""page_schema.py: the page contract the prompt describes in prose, as checks the model can act on.

These matter because the model calls the validators itself, inside the turn, and rewrites the JSON from
what they report -- a check that stays silent on a broken page is a check that never fixes anything."""

from __future__ import annotations

from app import page_schema as ps


def _actions(items):
    return [{"type": "actions", "items": list(items)}] if items else []


def roadmap_page(*, actions=()):
    return {
        "title": "Build a tiny URL shortener",
        "blocks": [
            {"type": "markdown", "content": "intro"},
            {"type": "roadmap", "items": [
                {"id": "ex1", "title": "One", "summary": "s", "open_action": "open_ex1"},
            ]},
            *_actions(actions),
        ],
    }


def exercise_page(*, title="One", open_action="open_ex1", actions=({"action": "open_ex2"},)):
    return {
        "title": title,
        "open_action": open_action,
        "blocks": [
            {"type": "markdown", "content": "Every file this exercise needs, shown verbatim."},
            *_actions(actions),
        ],
    }


def test_a_well_formed_roadmap_and_its_exercises_pass():
    roadmap = roadmap_page()
    assert ps.validate_roadmap_page(roadmap) == []
    assert ps.validate_exercises({"exercises": [exercise_page()]}, roadmap) == []


def test_the_whole_reply_may_be_passed_instead_of_the_page_alone():
    # The model has one object in hand (routes.py stores both halves from it), so passing that object
    # must be judged rather than reported as the wrong shape.
    assert ps.validate_roadmap_page(
        {"roadmap": roadmap_page(), "exercises": [exercise_page()]}) == []


def test_an_action_that_asks_for_help_is_reported():
    # The learner has a dedicated "Ask AI" widget, so a page button for a hint duplicates it; the
    # prompt forbids it, and this is what makes the rule enforceable rather than advisory.
    # Judged on the id alone: the label is the frontend's to write (see ActionItem), so a hint button
    # is caught by what it *is*, not by how it happens to be worded.
    problems = ps.validate_roadmap_page(roadmap_page(actions=[{"action": "get_a_hint"}]))
    assert len(problems) == 1 and "get_a_hint" in problems[0]


def test_an_exercise_offering_a_chat_is_reported_too():
    """An exercise's own actions block is held to the same chat-word rule as the roadmap's."""
    exercise = exercise_page(actions=[{"action": "ask_a_question"}])
    problems = ps.validate_exercises({"exercises": [exercise]}, roadmap_page())
    assert any("ask_a_question" in p for p in problems)


def test_a_label_alone_cannot_carry_an_offer_any_more():
    """A bland id with a helpful label used to slip through; now the label is not the agent's to write.

    It is accepted for pages stored before the split (and ignored when rendering), so this asserts that
    such a page still validates on its id -- the wording is not the agent's responsibility, so it is not
    the agent's mistake."""
    problems = ps.validate_roadmap_page(roadmap_page(
        actions=[{"action": "retry_ex1", "label": "Retry exercise 1 with the worked shape"}]))
    assert problems == []


def test_a_plain_retry_is_left_alone():
    """Reopening an earlier exercise's action id is an ordinary "move on" button, not a hint request.

    Rejecting every id that resembles a retry would make the check useless, so only the hint wording in
    an *id* is caught."""
    problems = ps.validate_roadmap_page(roadmap_page(actions=[
        {"action": "open_ex1", "label": "Retry exercise 1"},
        {"action": "show_roadmap", "label": "Back to the roadmap"},
        {"action": "run_tests", "label": "Run the tests"},
        {"action": "open_ex2", "label": "Try again"},
    ]))
    assert problems == []


def test_a_hint_behind_a_bland_action_id_is_still_reported():
    # "explain_more" is a hint request however innocently it is labelled.
    problems = ps.validate_roadmap_page(roadmap_page(actions=[{"action": "explain_more"}]))
    assert len(problems) == 1 and "explain_more" in problems[0]


def test_ordinary_action_ids_are_left_alone():
    # Only whole words count: "checkout" contains "check", "run_tests" contains nothing of the sort --
    # rejecting ids like these would make the check fire on perfectly good pages.
    problems = ps.validate_roadmap_page(roadmap_page(actions=[
        {"action": "checkout_branch", "label": "Check out the branch"},
        {"action": "run_tests", "label": "Run the tests"},
        {"action": "open_ex1", "label": "Back to this exercise"},
    ]))
    assert problems == []


def test_an_action_needs_no_label():
    """The agent stopped being asked for one: the button's text is interface, not content.

    `label` stays optional so pages stored before the split still parse -- they must not start failing
    validation over a field nobody reads any more."""
    page = ps.Page.model_validate({"title": "T", "blocks": [
        {"type": "actions", "items": [{"action": "open_ex1"}]}]})
    actions = page.blocks[0]
    assert actions.type == "actions" and actions.items[0].label is None
    assert ps.validate_roadmap_page({"title": "T", "blocks": [
        {"type": "roadmap", "items": [{"id": "ex1", "title": "One", "summary": "s",
                                       "open_action": "open_ex1"}]},
        {"type": "actions", "items": [{"action": "open_ex1"}]}]}) == []


def test_an_unknown_block_type_is_reported():
    exercise = exercise_page()
    exercise["blocks"].append({"type": "code_editor"})
    problems = ps.validate_exercises({"exercises": [exercise]}, roadmap_page())
    assert any("not a block type" in p for p in problems)


def test_an_exercise_no_roadmap_item_opens_is_reported():
    problems = ps.validate_exercises({"exercises": [exercise_page(open_action="open_ex9")]},
                                     roadmap_page())
    assert any("open_ex1" in p and "no exercise" in p for p in problems)
    assert any("open_ex9" in p and "matches no roadmap item" in p for p in problems)


def test_an_exercise_with_no_markdown_block_is_reported():
    exercise = exercise_page()
    exercise["blocks"] = [b for b in exercise["blocks"] if b["type"] != "markdown"]
    problems = ps.validate_exercises({"exercises": [exercise]}, roadmap_page())
    assert any("no \"markdown\" block" in p for p in problems)


def test_an_exercise_with_no_actions_block_is_reported():
    """Every exercise needs a way to move on -- there is no editor's Submit button to replace it."""
    exercise = exercise_page(actions=())
    problems = ps.validate_exercises({"exercises": [exercise]}, roadmap_page())
    assert any("no \"actions\" block" in p for p in problems)


def test_an_actions_block_on_the_roadmap_page_is_still_allowed():
    """The agent is no longer asked to add one here -- every roadmap item already opens itself when
    clicked -- but an extra `actions` block on this page is not wrong, just redundant, so validation
    does not reject it."""
    assert ps.validate_roadmap_page(roadmap_page(actions=[{"action": "open_ex1"}])) == []


def _markdown_with(mermaid_body: str) -> dict:
    return {
        "type": "markdown",
        "content": f"intro\n\n```mermaid\n{mermaid_body}```\n\nmore text",
    }


def test_a_clean_mermaid_diagram_passes():
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with('flowchart TD\n  A["Client request"] --> B["Server"]\n')
    assert ps.validate_roadmap_page(roadmap) == []


def test_a_literal_semicolon_in_a_mermaid_label_is_reported():
    # Real failure seen in production: `Note over R: X-Request-ID in or minted;<br/>...` broke the
    # parser because mermaid treats `;` as a statement separator even mid-text.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart TD\n  A["step one; done"] --> B["next"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("literal \";\"" in p for p in problems)


def test_a_semicolon_escaped_as_an_html_entity_is_still_reported():
    # &#59; still contains a literal ";" character, so it breaks the parser the same way -- the model
    # tried this as a workaround for the rule above in a real page, and it is just as broken.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart TD\n  A["step one&#59; done"] --> B["next"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("literal \";\"" in p for p in problems)


def test_a_real_newline_inside_a_quoted_mermaid_label_is_reported():
    # Real failure seen in production: C["Client: POST /graphql\n{ query: ... }"] with an actual
    # newline instead of <br/> broke mermaid's parser.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart TD\n  C["Client: POST /graphql\n{ query: ... }"] --> D["Server"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("real line break" in p for p in problems)


def test_a_backslash_escaped_quote_inside_a_mermaid_label_is_reported():
    # Real failure seen in production, stacked with the newline case above in the same label:
    # mermaid's grammar does not support \" at all -- it wants #quot; instead.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart TD\n  C["{ query: \\"...\\" }"] --> D["Server"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("backslash-escaped quote" in p for p in problems)


def test_quot_entity_is_not_mistaken_for_a_literal_semicolon():
    # Real false positive: #quot; is mermaid's own escape for a literal quote (what the
    # backslash-escaped-quote check above tells the model to use instead), and its trailing ";" is
    # entity punctuation, not the kind of semicolon the check above exists to catch.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart TD\n  A["say #quot;hi#quot; to the server"] --> B["next"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert not any("literal \";\"" in p for p in problems)


def test_a_dangling_labelled_edge_split_across_two_lines_is_reported():
    # Real failure seen in production: the model wrapped a long labelled edge onto a second line,
    # which mermaid parses as a dangling edge with no destination, not one continuous statement.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart LR\n  A["builder"] -->|"a label"|\n  B["runtime"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("nothing after it" in p for p in problems)


def test_a_dangling_unlabelled_edge_split_across_two_lines_is_reported():
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with('flowchart LR\n  A["builder"] -->\n  B["runtime"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("nothing after it" in p for p in problems)


def test_a_complete_labelled_edge_on_one_line_is_not_flagged_as_dangling():
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart LR\n  A["builder"] -->|"a label"| B["runtime"]\n')
    assert ps.validate_roadmap_page(roadmap) == []


def test_a_literal_semicolon_in_a_sequence_message_is_reported():
    # Real failure seen in production: `G-->>M: you proposed it; it is NOT done` -- sequence message
    # text is unquoted, so the quoted-label check above never sees this ";" at all.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'sequenceDiagram\n  participant A\n  participant B\n  A->>B: you proposed it; it is NOT done\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("sequence message or note" in p for p in problems)


def test_a_literal_semicolon_in_a_sequence_note_is_reported():
    # Real failure seen in production: `Note over P: drill: kill the pod. ... drops it; Service
    # still has another endpoint.` -- same unquoted-text gap as the message case above.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'sequenceDiagram\n  participant P\n  Note over P: a pod dies; a replica takes over\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("sequence message or note" in p for p in problems)


def test_a_trailing_semicolon_on_a_sequence_message_is_not_flagged():
    # Mermaid accepts a lone ";" as an optional statement terminator -- only a mid-text one has ever
    # actually broken parsing in practice.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'sequenceDiagram\n  participant A\n  participant B\n  A->>B: all good;\n')
    assert ps.validate_roadmap_page(roadmap) == []


def test_a_quoted_colon_inside_a_flowchart_label_is_not_mistaken_for_a_sequence_message():
    # "Time: 10:00" inside a flowchart node's own quoted label contains ": ", but this is not a
    # sequence diagram at all -- must not trip the check above.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart TD\n  A["Time: 10:00; after hours"] --> B["Next"]\n')
    problems = ps.validate_roadmap_page(roadmap)
    # Still caught (it's a real ";" inside a quoted label), just by the quoted-label check, not the
    # sequence-message one -- the point of this test is which message it gets.
    assert any("literal \";\" inside a quoted label" in p for p in problems)
    assert not any("sequence message or note" in p for p in problems)


def test_an_unquoted_label_with_a_nested_paren_is_reported():
    # Real failure seen in production: F[(doc_chunks content, source, embedding vector(1536))] --
    # mermaid's lexer always tokenizes an unquoted "(" as a shape-open, even mid-label, so the one in
    # "vector(1536)" broke the cylinder shape's own delimiting pair.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with(
        'flowchart LR\n  E --> F[(doc_chunks, embedding vector(1536))]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("unquoted node label" in p for p in problems)


def test_a_plain_cylinder_shape_with_no_nested_paren_is_not_flagged():
    # F[(cache)] is an ordinary, parser-safe cylinder shape: its only "(" and ")" are the shape's own
    # delimiting pair, not a second one nested inside the label text.
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with('flowchart LR\n  E --> F[(cache)]\n')
    assert ps.validate_roadmap_page(roadmap) == []


def test_an_unquoted_box_label_with_a_paren_is_reported():
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with('flowchart LR\n  A --> B[call foo(x)]\n')
    problems = ps.validate_roadmap_page(roadmap)
    assert any("unquoted node label" in p for p in problems)


def test_a_quoted_label_with_parens_is_not_flagged():
    roadmap = roadmap_page()
    roadmap["blocks"][0] = _markdown_with('flowchart LR\n  A --> B["call foo(x)"]\n')
    assert ps.validate_roadmap_page(roadmap) == []


def test_a_mermaid_problem_in_an_exercise_is_reported_with_its_index():
    exercise = exercise_page()
    exercise["blocks"][0] = _markdown_with('flowchart TD\n  A["bad; label"] --> B["ok"]\n')
    problems = ps.validate_exercises({"exercises": [exercise]}, roadmap_page())
    assert any("page[0]" in p and "literal \";\"" in p for p in problems)
