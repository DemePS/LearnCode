import { useState } from "react";
import { askQuestion } from "../api";
import { Md } from "./Md";

interface Exchange {
  question: string;
  answer?: string;
  error?: string;
}

const HINT_QUESTION = "Can you give me a hint for what I'm currently working on, without giving away the full solution?";

const RUN_LOCALLY_QUESTION =
  "I want to run this project for real, on my own machine, outside this app (some exercises -- " +
  "anything GPU-bound especially -- can't run here at all). I can download a zip of my current " +
  "project files using the download link next to this question. Based on what's actually in this " +
  "project, give me exact, copy-pasteable instructions: what to install, any environment setup " +
  "needed, and the precise commands to run it.";

/** A help bar, docked to the bottom of the screen and present on every page once a session exists.
 * Unlike the normal action/page flow, asking a question (or a hint) never replaces the page on
 * screen -- it answers in its own history, which grows upward above the input row when opened. */
export function AskAI({ sessionId }: { sessionId: string }) {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [history, setHistory] = useState<Exchange[]>([]);

  async function send(q: string) {
    const text = q.trim();
    if (!text || asking) return;
    setAsking(true);
    setQuestion("");
    const exchange: Exchange = { question: text };
    setHistory((h) => [...h, exchange]);
    try {
      const res = await askQuestion(sessionId, text, {});
      setHistory((h) => h.map((e) => (e === exchange ? { ...e, answer: res.answer } : e)));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setHistory((h) => h.map((e) => (e === exchange ? { ...e, error: message } : e)));
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="ask-ai">
      <button
        className="ask-ai-header"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label={open ? "Collapse Ask AI" : "Expand Ask AI"}
      >
        <span className="ask-ai-title">💬 Ask AI</span>
        <span className="ask-ai-chevron" aria-hidden="true">{open ? "⌄" : "⌃"}</span>
      </button>
      {open && (
        <div className="ask-ai-history">
          {history.length === 0 && (
            <p className="ask-ai-empty">
              Ask a question about what you're building, or request a hint -- this won't change
              what's on your screen.
            </p>
          )}
          {history.map((e, i) => (
            <div className="ask-ai-exchange" key={i}>
              <div className="ask-ai-question">{e.question}</div>
              {e.answer && (
                <div className="ask-ai-answer">
                  <Md>{e.answer}</Md>
                </div>
              )}
              {e.error && <div className="ask-ai-error">{e.error}</div>}
              {!e.answer && !e.error && <div className="ask-ai-thinking">Thinking…</div>}
            </div>
          ))}
        </div>
      )}
      {open && (
        <div className="ask-ai-input-row">
          <button
            className="btn btn-secondary ask-ai-hint"
            disabled={asking}
            onClick={() => send(HINT_QUESTION)}
          >
            Give me a hint
          </button>
          <button
            className="btn btn-secondary ask-ai-run-locally"
            disabled={asking}
            onClick={() => send(RUN_LOCALLY_QUESTION)}
          >
            How do I run this locally?
          </button>
          <a className="btn btn-secondary ask-ai-download" href={`/api/learn/${sessionId}/download`} download>
            Download project
          </a>
        </div>
      )}
      <form
        className="ask-ai-input-row"
        onSubmit={(e) => {
          e.preventDefault();
          send(question);
        }}
      >
        <input
          type="text"
          value={question}
          onChange={(e) => {
            setQuestion(e.target.value);
            if (!open) setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          placeholder="Ask a question about what you're building…"
          disabled={asking}
        />
        <button className="btn btn-primary" type="submit" disabled={asking || !question.trim()}>
          Ask
        </button>
      </form>
    </div>
  );
}
