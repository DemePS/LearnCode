"""db._ensure_columns: the one-off migration that drops columns a running deployment's table still
has but the current model no longer declares.

create_all() only creates tables that are missing entirely -- it never alters one that's already
there, so a retired column (clarify_question/clarify_history, from the deterministic clarifying
pass that ask_human replaced) would otherwise linger forever in any database that predates its
removal (sqlite locally, the RDS Postgres instance in production)."""

from __future__ import annotations


def test_a_legacy_table_loses_its_retired_columns(tmp_path, monkeypatch):
    from app import db

    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    monkeypatch.setenv("LEARNCODE_DATABASE_URL", url)
    db.configure(url)

    # The table as it looked while clarify_question/clarify_history still existed -- built by hand
    # rather than from an older version of the model, since none is kept around once it has moved on.
    with db._engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE learn_sessions ("
            "id VARCHAR(32) PRIMARY KEY, user_id INTEGER NOT NULL, "
            "objective VARCHAR(2000) NOT NULL, created_at DATETIME, updated_at DATETIME, "
            "clarify_question VARCHAR(2000), clarify_history JSON)"
        )

    db.init_db()  # what the first request after a deploy actually calls, via _ready()

    from sqlalchemy import inspect

    columns = {c["name"] for c in inspect(db._engine).get_columns("learn_sessions")}
    assert "clarify_question" not in columns
    assert "clarify_history" not in columns


def test_running_the_migration_twice_is_a_no_op(tmp_path, monkeypatch):
    """A fresh database never had the retired columns at all; _ensure_columns must not choke on a
    table that already lacks them."""
    from app import db

    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    monkeypatch.setenv("LEARNCODE_DATABASE_URL", url)
    db.configure(url)
    db.init_db()
    db._ensure_columns()  # must not raise "no such column"
