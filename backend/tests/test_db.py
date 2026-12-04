"""db._ensure_columns: the one-off migration that lets a database created before the clarify_*
columns existed on LearnSession keep working.

create_all() only creates tables that are missing entirely -- it never alters one that's already
there, which is exactly learn_sessions in any database that predates this session's work (sqlite
locally, the RDS Postgres instance in production). Without _ensure_columns, the very next query
against LearnSession would fail with "no such column", which is every request that touches a
session."""

from __future__ import annotations


def test_an_existing_table_gets_the_new_columns(tmp_path, monkeypatch):
    from app import db

    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    monkeypatch.setenv("LEARNCODE_DATABASE_URL", url)
    db.configure(url)

    # The table as it looked before clarify_question/clarify_history existed -- built by hand rather
    # than from an older version of the model, since none is kept around once the model has moved on.
    with db._engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE learn_sessions ("
            "id VARCHAR(32) PRIMARY KEY, user_id INTEGER NOT NULL, "
            "objective VARCHAR(2000) NOT NULL, created_at DATETIME, updated_at DATETIME)"
        )

    db.init_db()  # what the first request after a deploy actually calls, via _ready()

    with db.session_scope() as s:
        row = db.LearnSession(id="a" * 32, user_id=1, objective="x")
        s.add(row)
        s.commit()
        # Reading these at all is the assertion: a table still missing the columns raises
        # OperationalError on this query, long before either value could be wrong.
        assert row.clarify_question is None
        assert row.clarify_history is None


def test_running_the_migration_twice_is_a_no_op(tmp_path, monkeypatch):
    """A fresh database already has both columns from create_all() alone; _ensure_columns must not
    choke on -- or try to re-add -- a column that is already there."""
    from app import db

    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    monkeypatch.setenv("LEARNCODE_DATABASE_URL", url)
    db.configure(url)
    db.init_db()
    db._ensure_columns()  # must not raise "duplicate column"
