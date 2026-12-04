"""progress.ask()/answer(): the one place a turn genuinely pauses rather than just working. A worker
thread blocks inside ask() until answer() (the route POST /progress/{turn_id}/answer calls it) wakes
it back up -- these tests exercise that handoff directly, with a real second thread standing in for
the HTTP request that would normally deliver the answer."""

from __future__ import annotations

import threading

from app import progress


def test_answer_wakes_the_blocked_thread_with_the_right_text():
    progress.start("t1", owner_id=1)
    result: list[str | None] = []

    def asker():
        result.append(progress.ask("t1", "Which language?", timeout=5))

    thread = threading.Thread(target=asker)
    thread.start()
    # No reliable signal for "ask() has registered its pending question" other than polling for it --
    # the alternative (a fixed sleep) would be both slower and flakier.
    for _ in range(200):
        if progress.answer("t1", "Python"):
            break
    else:
        raise AssertionError("answer() never found a pending question to answer")
    thread.join(timeout=5)

    assert result == ["Python"]
    snap = progress.snapshot("t1", 1)
    assert snap is not None
    assert snap["steps"][-1]["kind"] == "question"
    assert snap["steps"][-1]["answered"] is True


def test_answering_a_turn_with_nothing_pending_is_a_no_op():
    progress.start("t2", owner_id=1)
    assert progress.answer("t2", "too early") is False
    assert progress.answer("no-such-turn", "anything") is False


def test_no_turn_id_answers_at_once_instead_of_blocking():
    # Mirrors CaptureUI.ask_text's own check -- a turn nobody registered (e.g. the "Ask AI" widget's
    # turn, which offers no ask_human) must never hang a worker thread waiting for an answer that can
    # never arrive.
    assert progress.ask("", "Which language?") is None


def test_an_unregistered_turn_also_answers_at_once():
    assert progress.ask("never-started", "Which language?") is None
