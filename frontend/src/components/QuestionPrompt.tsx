import { useState } from "react";

/** Shown by ActivityFeed in place of the spinner when the agent's current step is a pending
 * ask_human question (see progress.py's ask()): the turn is genuinely paused server-side until
 * this is answered, not just busy. */
export function QuestionPrompt({
  question,
  onAnswer,
  submitting,
}: {
  question: string;
  onAnswer: (text: string) => void;
  submitting: boolean;
}) {
  const [text, setText] = useState("");

  return (
    <div className="question-prompt">
      <div className="question-prompt-label">Before I plan this out, one thing:</div>
      <p className="question-prompt-text">{question}</p>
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
        <button className="btn btn-primary" type="submit" disabled={submitting || !text.trim()}>
          {submitting ? "Thinking…" : "Answer"}
        </button>
      </form>
    </div>
  );
}
