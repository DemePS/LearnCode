---
name: pre-commit-history-workflow
description: Designing a LearnCode roadmap's early stages for a domain whose real workflow starts before anything was ever committed (data science, ML, and similar exploratory-first practices).
---

# Pre-commit-history workflow

The commit history is the real order code was committed in, not necessarily the whole real
workflow: some domains have a genuine first phase that predates any of it and never gets committed
at all -- a data scientist tries three algorithms in a notebook before any of them earns a module
and a config file; an ML repo's very first commit can already be a clean `src/` layout because the
throwaway exploration that led to it was never pushed.

When the project's domain works this way, say so and give it its own first stage(s), before the
ones the commit log hands you -- draw on what you already know of how practitioners in that domain
actually work day to day, sharpened with a `web_search` (a "<topic> substack" query is often the
sharpest one for this) for a real account of that workflow, the same way a commit's diff grounds a
later stage.

Never invent this phase from a vague sense that "real projects have messy beginnings" -- name the
actual practice (a notebook, a REPL session, a throwaway script) and why skipping straight to the
structured version would rob the learner of the judgment the real workflow exists to build.
