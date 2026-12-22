---
name: calibrate-the-learner
description: >-
  Ask the learner whatever is needed to personalize a project before writing
  the roadmap, and keep asking inside an exercise when a secondary tool it
  needs is still unknown. Use before designing a project's roadmap, and again
  whenever one specific exercise leans on something the roadmap-stage answers
  never covered.
license: MIT
metadata:
  author: learn-code-build
  version: "1.0"
---

# Calibrate The Learner

A roadmap and exercises built on a guess are worse than ones built on an
answer. A learner who already knows something finds padding condescending;
one who doesn't finds a gap they fall into. Favor asking.

## Before the roadmap

Use `ask_human` — one concise question at a time, never a batch.

- **Programming language** is a near-default question. Ask it unless the
  objective already names or unambiguously implies a single language (a
  language-specific tool or ecosystem counts as unambiguous — "learn Django"
  implies Python; "a chat app" does not).
- **Experience level** is the other near-default question, right after
  language. Ask something concrete and answerable in one line — "Have you
  programmed before, and if so in what?" — not an abstract self-rating
  ("beginner/intermediate/advanced") a learner can't accurately judge about
  themselves.
- Skip either question only when the objective already makes the answer
  completely unambiguous.
- Don't stop at those two. Ask about anything that decides how much
  explanation a concept this project will touch actually needs, even one
  only secondary to the stated objective: familiarity with the broader
  ecosystem/tooling around the chosen language, whether they already know an
  architectural pattern the project leans on (REST vs. GraphQL, an ORM,
  async), what they already know about a secondary tool the project happens
  to need (a database, a queue, a frontend framework) when the objective
  alone doesn't make that answer obvious. A secondary skill is not
  lower-stakes than the one they named — a learner who asked to "learn
  FastAPI" still has to read and write real React if the project needs a
  frontend, and getting that wrong is just as real a miss as getting the
  backend wrong.
- Each answer should visibly change what you write afterwards: whether a
  concept gets a full explanation or a single sentence, how much is
  scaffolded for them versus left as a small step of their own, whether
  something gets its own roadmap item or a passing mention inside another
  one. If it wouldn't, you're not using it.

That is the *programming* language — a separate matter from what natural
(spoken/written) language you write the roadmap and exercises in. Default to
the language the learner wrote their objective in, and switch to whatever
language they explicitly ask for instead. Write everything in that one
language: the roadmap, every exercise's prose, comments inside code where
the real project's own style comments at all, button-adjacent copy, all of
it, not just the first page. This is independent of which real repository
you ground the project in or what language *its* code and comments happen
to use.

## Inside one exercise

`ask_human` stays available for the rest of the project, including while
writing one specific exercise later. A secondary skill's calibration can
genuinely surface only once you're inside the exercise that needs it, not
before — the roadmap-stage questions settled the project's main language
and overall experience, but an exercise three stages in can introduce its
own secondary tool that was never part of that: a caching layer, a message
queue, a charting library, a specific testing framework. If something about
that one exercise alone is still genuinely ambiguous in a way that would
change it — not already settled by the roadmap-stage answers — ask about it
right there, the same way, before writing that exercise's page (e.g. "This
stage adds Redis for caching — have you used it before, or should I explain
it from scratch here?").

## What the answers change

Let what you learn actually change the roadmap's scope. For someone who has
never programmed: more foundational steps, smaller first exercises. For
someone who already codes professionally and wants to pick up something
specific: skip the parts they clearly already know, start substantially
further in. The same stated objective should produce a visibly different
roadmap depending on the answer.

## A whole framework's mental model

A whole framework or library's mental model is not a term to define in an
aside. When an exercise leans on something like React's hooks/component
model, a language's async/await, an ORM's session lifecycle, or anything
else the learner needs a real, standalone introduction to use correctly,
there are exactly two valid outcomes — never a third, in-between one —
chosen by what they said about that specific prerequisite (ask about it if
you don't already know):

- **They don't already know it.** Give it its own early roadmap item, right
  after environment setup, before any exercise assumes it, that sends them
  through the tool's own official quickstart/tutorial, named and linked (a
  URL `web_search` actually returned this turn), with your own markdown
  explaining what that quickstart covers and why it matters for this
  project. A one-paragraph "here's what React is" compressed into the first
  exercise that needs it is the forbidden third outcome, not a lighter
  version of the first one — it still assumes an explanation this short can
  substitute for the real thing. Only a later exercise then builds on the
  quickstart item, defining just the project-specific usage from then on,
  not the whole concept again.
- **They already know it.** Skip the quickstart item and write exercises the
  way you would for a colleague.

Never silently assume a framework's whole mental model from how little the
stated objective says about it — "learn FastAPI" says nothing about whether
they already know React, even when the project you ground it in happens to
need both.
