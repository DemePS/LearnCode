import { useEffect, useState } from "react";
import { GITHUB_LOGIN_URL, askQuestion, warmupAskAI } from "../api";
import { Md } from "./Md";
import type { Page } from "../types";

interface Exchange {
  question: string;
  answer?: string;
  error?: string;
}

/** A help bar, docked to the bottom of the screen and present on every page once a session exists.
 * Unlike the normal action/page flow, asking a question never replaces the page on screen -- it
 * answers in its own history, which grows upward above the input row when opened. `page` is whatever
 * the learner is currently looking at (undefined on the project list): sent as this question's
 * context so the model knows which exercise it's about, instead of guessing from a resumed
 * conversation that may be long gone or never wrote this project's exercises at all (see agent.py's
 * ask()).
 *
 * `signedOut`, instead of a real `sessionId`, is for the public "see some examples" exercise view:
 * the button is real (so a visitor sees Ask AI is part of the product), but expanding it offers
 * nothing to ask into yet -- there's no session to warm up or send a question against -- just the
 * same sign-in CTA the rest of that screen already uses. */
type AskAIProps =
  | { sessionId: string; page?: Page | null; signedOut?: false }
  | { sessionId?: undefined; page?: Page | null; signedOut: true };

export function AskAI(props: AskAIProps) {
  const { page, signedOut } = props;
  const sessionId = signedOut ? undefined : props.sessionId;
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [history, setHistory] = useState<Exchange[]>([]);

  // Fired once when this page opens, whether or not the learner ever asks anything -- see
  // warmupAskAI's own comment for why that's free to do. Nothing to warm up for a visitor with no
  // session at all.
  useEffect(() => {
    if (sessionId) warmupAskAI(sessionId);
  }, [sessionId]);

  async function send(q: string) {
    const text = q.trim();
    if (!text || asking || !sessionId) return;
    setAsking(true);
    setQuestion("");
    const exchange: Exchange = { question: text };
    setHistory((h) => [...h, exchange]);
    const context = page ? { title: page.title, open_action: page.open_action } : {};
    try {
      const res = await askQuestion(sessionId, text, context);
      setHistory((h) => h.map((e) => (e === exchange ? { ...e, answer: res.answer } : e)));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setHistory((h) => h.map((e) => (e === exchange ? { ...e, error: message } : e)));
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className={open ? "ask-ai ask-ai-open" : "ask-ai"}>
      <button
        className="ask-ai-header"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label={open ? "Collapse Ask AI" : "Expand Ask AI"}
      >
        <span className="ask-ai-title">💬 Ask AI</span>
        <span className="ask-ai-chevron" aria-hidden="true">{open ? "⌄" : "⌃"}</span>
      </button>
      {signedOut ? (
        <div className="ask-ai-signin">
          <p className="ask-ai-empty">Sign in to ask questions about what you're building.</p>
          <a className="btn btn-primary" href={GITHUB_LOGIN_URL}>Sign in to use Ask AI</a>
        </div>
      ) : (
        <>
          {open && (
            <div className="ask-ai-history">
              {history.length === 0 && (
                <p className="ask-ai-empty">
                  Ask a question about what you're building -- this won't change what's on your
                  screen.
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
        </>
      )}
    </div>
  );
}
