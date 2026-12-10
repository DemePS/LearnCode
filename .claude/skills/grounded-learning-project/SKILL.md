---
name: grounded-learning-project
description: Design a hands-on coding project grounded in a real GitHub repository, broken into a roadmap of exercises, written as local files instead of a web page. Use when the user wants to learn a tool/language/framework by building something real ("I want to learn X by building Y", "design me a project to learn Z", "give me a roadmap of exercises for..."), not for a one-off code change to existing project files.
---

# Grounded learning project

This is the LearnCode app's own method (search a real repo, read it, build a roadmap from its real
history) ported to a local, file-based form: no web page, no JSON page contract, no database --
just files in the project, and this conversation standing in for both the roadmap-click navigation
and the "Ask AI" button LearnCode needed a UI for.

## 0. Clarify only what changes the roadmap

Ask at most two things, and only when the objective doesn't already answer them:

- **Language**, if the objective doesn't name or clearly imply one ("learn Django" implies Python;
  "a chat app" doesn't). Getting this wrong wastes the learner's first exercise.
- **Experience level**, with a concrete question ("have you programmed before, and in what?"), never
  an abstract self-rating. The same objective should produce a visibly different roadmap for a
  first-timer than for someone who already ships production code.

Skip a question whenever the objective already makes the answer unambiguous. Don't ask a third
thing unless something else would genuinely change what gets built -- make a reasonable assumption
and say so in the roadmap instead.

## 1. Ground it in a real repository -- read before you write anything

- Search GitHub with one or two plain words (the tool or the topic -- `fastapi`, `bookmark manager`),
  never a sentence: `gh api -X GET search/repositories -f q='<words> stars:>100' -f sort=stars`.
  Keyword search, not semantic search -- a description of what the learner will build matches
  nothing.
- Pick from the top few results and check it's a genuine, idiomatic *user* of the tool the objective
  names, not the tool's own source and not something unrelated that happens to share a keyword:
  `gh api repos/{owner}/{repo}/readme -H "Accept: application/vnd.github.raw"`. Read it for one fact
  -- does this really fit -- and move on; don't gather READMEs.
- Clone it for real, full history, into your scratchpad directory (never the learner's project
  folder): `git clone <url> <scratchpad>/<repo>` (no `--depth`: a shallow clone gives one grafted
  commit, which breaks the next step). The clone succeeding is itself the proof the repository is
  real -- never name a repository in the roadmap that you have not actually cloned.
- Read enough to be concrete: directory layout, the README, the real dependency manifest
  (`package.json`/`pyproject.toml`/`go.mod`/...), any compose/container file, its `.env`/
  `.env.example` convention, any seed script. The roadmap's setup step is built from these, never
  invented.
- Read its real chronology: `git -C <clone> log --oneline --stat` (and `git -C <clone> show <hash>`
  on commits that look like real features, not typo fixes). This is what orders the roadmap --
  which capability existed first, what got layered on next -- not a breakdown invented from scratch.
  A commit that just fixes or reverts an earlier mistake is not a new stage: fold it into the stage
  that introduced what it corrects, and design that stage around the corrected shape directly. The
  one exception is a stage whose whole point is letting the learner discover a realistic bug
  themselves -- say so plainly if that's why a stage looks that way.
- Default to the learner using the real tool as a real dependency and building something *with* it
  (install the real package, run the real database the repository actually uses), not reimplementing
  the tool's own internals -- unless the objective is explicitly about internals ("learn how web
  frameworks work by building one").
- When persistence comes up, use the real ORM and real migration tool the cloned repository actually
  uses (SQLAlchemy/Alembic, Django's ORM/migrations, Prisma, ...), never a hand-rolled
  `CREATE TABLE IF NOT EXISTS`.
- Delete the clone once you've read what you need (`rm -rf <scratchpad>/<repo>`) -- it was a
  reference, never something the learner clones themselves.
- Vary what you pick. The same objective, asked again, shouldn't always land on the same obvious
  project -- actively consider a few different real applications (different domain, scale, angle)
  before settling on one.
- Use `WebSearch` for two things only: naming further reading (only a URL you actually got from a
  search this turn, never one you recall), and grounding an explanation when the repository alone
  doesn't give you a concrete enough detail (a real gotcha, how practitioners actually describe the
  concept). Searching "`<topic> substack`" alongside the plain query often surfaces a sharper,
  first-hand account than a generic result. Skip it entirely when the repo or README already gave
  you a real source.

## 2. Write the roadmap

Create the project in a new folder (named after the project, not the learner's current directory,
unless they're already sitting in an empty one meant for this) with a `ROADMAP.md`:

```markdown
# <project title>

<short intro: what we're building and the real repository it's grounded in>

## Roadmap
- [ ] 01. <title> -- <one-line summary>
- [ ] 02. <title> -- <one-line summary>
...
```

6-12 items, ordered like a real build (data model, then core logic, then the layer that uses it,
then edge cases) -- same as the cloned repository's own real order, not invented. The order is a
suggestion, never a gate: if the learner wants exercise 5 before 3, write it; just add a one-line
heads-up in that exercise if it genuinely depends on something from an earlier one. The first one or
two items are always real local dev-environment setup (its real dependencies, its real datastore run
the way the repository actually runs it, its real `.env` keys) -- substantial enough to earn their
own item(s), not a `pip install` buried inside exercise one.

## 3. Write exercises one at a time, on request

Don't write all of them up front -- same reason LearnCode generates them lazily: it's slow, and
writing nine exercises for a roadmap the learner immediately wants reshaped is wasted work. Write one
when asked (`exercises/01-<slug>.md`, `02-<slug>.md`, ...), in this order:

1. What already exists at this stage -- nothing, on exercise 1 (just the tooling to initialize); the
   learner's own project exactly as they left it, on a later one.
2. What capability the real project's history adds next here, and why the architecture draws the
   boundary where it does -- grounded in the actual commit diff/message, not invented. The point is
   architectural judgment the learner can reuse elsewhere, not a copy of this one project.
3. Every file this exercise needs, **in full**, each in its own fenced code block -- never a
   description of a file. Include every companion file (`.env`, config, migration, compose), not
   just the main one.
4. The exact commands to run, in order.
5. A one-line way to check it worked (a `curl` and the response it should give, a command and the
   line that proves it passed).
6. A small set of tests for this stage, if the real project has a test suite, written TDD-style
   (failing against the previous state) with the instruction to run them.
7. One small, named, concrete extension for the learner to make themselves -- not the next roadmap
   item's capability, one more small move inside *this* one ("add one more endpoint", "try a
   different hyperparameter"). Never "extend this on your own" with no target. Don't give its code.
8. A short mention that they'll commit and open a PR on their own repo for this step (don't promise a
   bot review -- there isn't one wired up here).

Explain terms according to the learner's own stated level (from step 0), not a flat default: define a
term the first time you use it for a beginner; skip defining things a professional would find
condescending to have spelled out.

Exercises compose one real project, not a grab-bag of unrelated puzzles -- 10-45 minutes of focused
work each, as long as the real thing actually needs, never trimmed just to look shorter.

## 4. Track progress as you go

- Check off `ROADMAP.md`'s box for an exercise once the learner says they finished it.
- That checklist *is* the navigation: no "locked" state to enforce, no stat widget to build --
  opening any exercise file is just opening a file, and the checklist shows progress at a glance.
- If the learner gets stuck, there's no separate "Ask AI" button to design -- they're already talking
  to you. Answer from the files actually on disk (re-read `ROADMAP.md`/the exercise file rather than
  trusting memory of what you wrote, especially long after the fact), the same way LearnCode's own
  `read_project` tool exists so answers match what's really stored, not assumption.

## What this intentionally drops, and why

LearnCode's web version needs machinery this doesn't: a strict page-JSON contract (`blocks`,
`action`/`open_action` ids) because a generic frontend renders it, and two validator tools
(`validate_json_roadmap`/`validate_json_exercises`) that exist purely to catch violations of that
contract before it's sent over HTTP. None of that applies to files written straight to disk, so it's
left out rather than ported.
