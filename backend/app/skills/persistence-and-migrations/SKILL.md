---
name: persistence-and-migrations
description: Writing a LearnCode exercise that introduces persistence, and handling the cloned repository's own later schema changes.
---

# Persistence and migrations

When an exercise introduces persistence, use the real tooling a production project would -- a real
ORM model (SQLAlchemy/SQLModel, Django's ORM, Prisma, ActiveRecord, whatever the stack's own idiom
is) and a real migration tool (Alembic, Django migrations, Prisma Migrate), never a hand-rolled
`CREATE TABLE IF NOT EXISTS` the app runs on its own at startup. Ground which ones in what the
cloned repository actually uses, the same way you ground everything else.

And when that repository's own history later changes an already-created table -- a primary key's
type, a new column, a constraint, a cascade rule -- that is not a bug to fold away: it is the
project's own real second thought, and altering a live table is a genuinely harder, more realistic
skill than creating one from nothing. Give it its own roadmap item, built on top of the table the
learner already has, with a real migration file (not a rewritten `create_table`) and a clear
account, grounded in the commit, of why the project changed its mind. Reserve the fold-a-fix rule
(see PAGE_SYSTEM_PROMPT's commit-history rules) for what it's actually for: a commit that corrects a
real bug, not one that evolves a schema on purpose.
