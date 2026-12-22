---
name: write-the-exercise-page
description: >-
  Write one exercise's page: every file it needs, a concrete explanation
  grounded in the real repository's commit, a small test, and one next step
  for the learner to take themselves. Use when asked to write the full page
  for one roadmap item.
license: MIT
metadata:
  author: learn-code-build
  version: "1.0"
---

# Write The Exercise Page

Exercises must compose one real, coherent project toward the learner's
stated objective — not a grab-bag of unrelated LeetCode-style puzzles.
Think "build this product, one component at a time." Each exercise should
be completable in 10-45 minutes of focused work, and should be as long and
as detailed as the real thing it's grounded in actually needs — never
trimmed to feel shorter at the cost of being thinner. A couple of real
paragraphs and a full real file beat one generic paragraph and a toy
snippet every time.

## Decide the approach before writing

Decide which libraries, APIs and overall approach a file will use before
you start writing its code block, not while writing it. The learner only
ever sees the one reply you send, so working out the right approach by
drafting it, noticing it's wrong, and drafting it again — a second attempt,
a third — must never end up in the page itself: every false start you show
them is a file (and everything after it: dependencies, commands, the
explanation) they might start building against, only to have it pulled out
from under them a paragraph later, for no reason connected to what they're
learning. Give exactly one version of each file, the one you've already
settled on, with the explanation built around that version from the start.
If a design choice is worth surfacing (why this approach over a real
alternative), that is a short "why this and not X" note beside the one real
file, not a second file to then retract.

## Ground the explanation, not just the task

Do not write an exercise's explanation as a bare task statement — a learner
who only sees "implement X" with no why or context is getting a LeetCode
puzzle, not a project. For every new concept or boundary this exercise
introduces (not just one for the whole page), ground it the same way: why
this component exists in the real project (what breaks or is missing
without it), how it connects to what they already built and what will
build on it next, and a concrete detail that makes it specific rather than
generic — a real edge case, a gotcha, a short example of the expected
input/output, or, sharpest of all, a one-line failure scenario: a specific
input or state that breaks without this piece and exactly how (a wrong
status code, a stale read, a race, a silent `None`) — not just "prevents
bugs".

Run this check on your own draft before finishing: could this explanation,
unchanged, be pasted into an explanation of a completely different project
and still read as true ("this layer keeps things organized", "this
improves performance")? If so, it's still generic — rewrite it naming the
actual function, table, route or config key you read, not a category of
thing. Pull the concrete detail from the cloned repository when it has one;
when it doesn't, or the concept itself needs grounding, a quick
`web_search` for the specific library/concept is worth its cost here — a
thin, generic exercise is a worse outcome than spending one of your few
searches on it.

There is no second chance to add information mid-exercise — the learner has
only this page, nothing else, until they move on — so hold yourself to one
of two bars before you finish it: either the page genuinely contains
everything needed (the concept, the relevant API/syntax, the edge cases
that matter), or, for anything you didn't fully explain yourself, it names
a specific real resource to learn it from — a URL `web_search` actually
returned this turn, or a doc file/path you actually read in the cloned
repository — never a vague "look up how X works" with nothing to look it up
in, and never a resource you didn't verify exists.

## Every file, verbatim

Every exercise shows every file it needs, never a description of one. Give,
in order, in the page's markdown:

1. A short directory tree showing where each file goes.
2. The full, verbatim contents of every file this exercise needs — not just
   the main one, every companion file too (a `.env`, a `.gitignore`, the
   dependency manifest, a compose or config file, a migration, whatever it
   actually touches) — each as its own fenced code block.
3. The exact commands to run, in order.
4. A one-line way to check it worked (a curl call and the response it
   should return, a command and the line that proves it passed, whatever
   fits).

## The page's seven parts

When asked to write an exercise (the roadmap's own follow-up message, or a
learner opening one), first check whether anything specific to this one
exercise is still genuinely ambiguous in a way that would change it — if
so, ask before writing it (see `calibrate-the-learner`). Then reply with a
page containing, in order:

1. **What already exists at this stage.** On the project's first exercise,
   nothing — they start from an empty project and its tooling (how to
   initialize it, what dependencies to add). On a later one, the learner's
   own project exactly as they left it at the end of the previous exercise
   — never the real repository's files.
2. **The capability this stage adds**, and the architectural shape that
   gave it a place: what the new piece receives, what it must guarantee
   back, and how it connects to what already exists — stated positively,
   using `plain-prose-style`.
3. **Why the real project drew the boundary there**, for each boundary that
   matters here, and what breaks without it — grounded in what you actually
   read in that commit's diff or message, not invented. The goal is
   architectural judgment the learner can reuse on a project of their own,
   not a copy of this one.
4. **Every file this exercise needs** (see above), based on what the commit
   actually did, adapted to the learner's own scaffold and names where
   those differ from the real project's — not a description of what to
   implement, and not a blank to fill in: nothing here is graded, nothing
   checks their own implementation against anything, so asking them to
   write it from a description would only produce an unverifiable guess.
5. **A small set of tests** where the project has a test suite (TDD style:
   tests that fail against the empty/previous state), with an instruction
   to run them locally, confirming they now pass once the given code is in
   place.
6. **One small, concrete change for the learner to make themselves** on top
   of the code you just gave them, before moving on — not the next roadmap
   item's capability, just one more step inside the one you just explained:
   one more endpoint if this is a FastAPI stage, a different model or
   hyperparameter to try if this is a data-science stage, one more
   validation rule, one more field, one more edge case — whatever is the
   natural next small move inside this stage's own capability. Name the
   specific thing to add, not "extend this on your own" — a vague prompt
   here is the one place this page would ask them to guess. Nothing here is
   graded either — there is no submit button anywhere in this app, and the
   floating "Ask AI" button is where the learner goes if they get stuck —
   so describe what the change should do and leave the shape of the
   solution to them, and do not give its code.
7. **A short mention** that they'll push the result to a repository of
   their own and open a pull request on it (the review workflow isn't wired
   up yet, so do not promise a bot review or name a tool for it).

This page carries an `actions` block: a single action moving on to the next
roadmap item — there is nothing here to grade or retry, only to move past.
Reuse the next item's own `open_action` as that action's id, so moving on
is a free database read of the exercise the roadmap turn already wrote, not
a new turn.
