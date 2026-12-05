import { useState } from "react";

export interface AnsweredQuestion {
  question: string;
  answer: string;
}

/** Shown by ActivityFeed in place of the spinner when the agent's current step is a pending
 * ask_human question (see progress.py's ask()): the turn is genuinely paused server-side until
 * this is answered, not just busy.
 *
 * `history` is every question this same turn already asked and got answered -- the agent can call
 * ask_human more than once (language, then experience level, then occasionally a third thing), and
 * without this each new question made the previous one vanish with no trace it had ever been asked. */
export function QuestionPrompt({
  question,
  history = [],
  onAnswer,
  submitting,
}: {
  question: string;
  history?: AnsweredQuestion[];
  onAnswer: (text: string) => void;
  submitting: boolean;
}) {
  const [text, setText] = useState("");

  return (
    <div className="question-prompt">
      <div className="question-prompt-label">
        {history.length > 0 ? "One more thing:" : "Before I plan this out, one thing:"}
      </div>
      {history.length > 0 && (
        <div className="question-thread">
          {history.map((h, i) => (
            <div className="question-turn" key={i}>
              <div className="q">{h.question}</div>
              <div className="a">{h.answer}</div>
            </div>
          ))}
        </div>
      )}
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
