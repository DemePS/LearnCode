import { useState } from "react";

/** Shown on top of whatever screen the learner is on when the ONE turn this tab is tracking (see
 * App.tsx -- at most one runs at a time) is paused on an ask_human question for a project other than
 * the one currently open. The turn is genuinely stuck server-side until this is answered (see
 * progress.py's ask()), so unlike a normal background task this cannot just be left running
 * unattended: the learner needs telling, wherever they are, not only on that project's own screen. */
export function GlobalQuestionOverlay({
  projectLabel,
  question,
  submitting,
  onAnswer,
  onViewProgress,
}: {
  projectLabel: string;
  question: string;
  submitting: boolean;
  onAnswer: (text: string) => void;
  onViewProgress: () => void;
}) {
  const [text, setText] = useState("");

  return (
    <div className="global-question-overlay">
      <div className="global-question-card">
        <div className="global-question-kicker">Waiting on you &middot; {projectLabel}</div>
        <p className="global-question-text">{question}</p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim() && !submitting) onAnswer(text.trim());
          }}
        >
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Your answer…"
            rows={3}
            disabled={submitting}
            autoFocus
          />
          <div className="global-question-actions">
            <button className="btn btn-link" type="button" onClick={onViewProgress}>
              View full progress
            </button>
            <button className="btn btn-primary" type="submit" disabled={submitting || !text.trim()}>
              {submitting ? "Thinking…" : "Answer"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
