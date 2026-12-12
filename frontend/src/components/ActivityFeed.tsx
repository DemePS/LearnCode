import { useEffect, useRef, useState } from "react";
import { answerQuestion, getProgress } from "../api";
import { QuestionPrompt } from "./QuestionPrompt";
import type { AnsweredQuestion } from "./QuestionPrompt";
import type { ProgressStep } from "../types";

/** The full-screen "a turn is running" view.
 *
 * A turn that grounds its roadmap in a real repository takes 20-60 seconds -- a GitHub search, a git
 * clone, then dozens of file reads -- and until this existed the learner watched a disabled button
 * for that whole time with no way to tell work from a hang. This takes over the screen for the
 * duration and says what the agent is actually doing.
 *
 * One line at a time, deliberately. The agent makes 40+ tool calls in a single turn, and a growing
 * list of them reads as a log to scroll rather than a status to glance at: it grows taller, the
 * current step drifts, and the movement is "the list shifted" instead of "something changed". A
 * single line that is *replaced* keeps the layout still, so every change is unambiguously news.
 *
 * Polling rather than a stream: the turn is a single ordinary POST whose response is the finished
 * page, so there is no stream to attach to, and a poll every 600ms on a local API costs nothing.
 */
const POLL_MS = 600;

/** Where steps come from. Defaults to the live API; the preview page (and any future test) injects
 * its own source instead of mocking fetch. */
export type ProgressSource = (turnId: string) => Promise<{ steps: ProgressStep[]; done: boolean }>;

/** Submits the learner's answer to a question the agent asked mid-turn with ask_human. Defaults to
 * the real endpoint; injectable the same way `source` is. */
export type AnswerSubmitter = (turnId: string, answer: string) => Promise<unknown>;

interface Props {
  /** Identifies the turn to poll. Empty means nothing to show. */
  turnId: string;
  /** Whether a turn is currently running. Polling stops as soon as it is false. */
  active: boolean;
  /** Headline for the turn being run. Defaults to the roadmap wording, which is the common case. */
  title?: string;
  /** Defaults to the real endpoint. */
  source?: ProgressSource;
  /** Defaults to the real endpoint. */
  submitAnswer?: AnswerSubmitter;
  /** Called the first time a poll reports the turn finished. This is the only signal the caller gets
   * for a turn that answered with a TurnPending marker instead of its page (see api.ts's
   * startSession/sendAction) -- the backend only started the work in the background, so this feed's
   * own poll is what notices it is done and the page is now there to fetch. Fires at most once per
   * `turnId`. */
  onDone?: () => void;
}

export function ActivityFeed({
  turnId,
  active,
  title = "Building your tailored project",
  source = getProgress,
  submitAnswer = answerQuestion,
  onDone,
}: Props) {
  const [steps, setSteps] = useState<ProgressStep[]>([]);
  const [submitting, setSubmitting] = useState(false);
  // Guards against a late response from a previous turn overwriting the current one's feed.
  const current = useRef(turnId);
  // A ref, not a dependency: `onDone` is typically a fresh closure every render, and putting it in
  // the effect below would restart polling (and flash the feed empty) on every unrelated re-render
  // of whatever renders this feed.
  const onDoneRef = useRef(onDone);
  onDoneRef.current = onDone;

  useEffect(() => {
    current.current = turnId;
    setSteps([]);
    if (!active || !turnId) return;

    let cancelled = false;
    let doneFired = false;
    const tick = async () => {
      try {
        const res = await source(turnId);
        if (cancelled || current.current !== turnId) return;
        setSteps(res.steps);
        if (res.done && !doneFired) {
          doneFired = true;
          onDoneRef.current?.();
        }
      } catch {
        // A failed poll is not worth showing: the turn's own request reports real errors, and the
        // next tick will very likely succeed.
      }
    };
    // Polled rather than streamed: the turn is a single ordinary POST whose response is the finished
    // page, so there is no stream to attach to, and a poll every 600ms on a local API costs nothing.
    const poll = window.setInterval(tick, POLL_MS);
    void tick();
    // Backgrounded tabs get their setInterval throttled by the browser, sometimes down to once a
    // minute or less -- harmless for a 20-second turn, but a turn that runs long enough (a big
    // roadmap, dozens of exercises) can sit well past "done" before a throttled tick ever notices.
    // Re-checking the moment the tab is looked at again closes that gap without waiting on the timer.
    const onVisible = () => {
      if (document.visibilityState === "visible") void tick();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      window.clearInterval(poll);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [turnId, active, source]);

  if (!active || !turnId) return null;

  // One line, and only the most recent step: the agent makes 40+ tool calls in a turn, and a growing
  // list reads as a log to scroll rather than a status to glance at. A single line that is *replaced*
  // keeps the layout still, so each change is unambiguously news.
  //
  // Nothing here distinguishes a step that worked from one that failed, on purpose: the agent is
  // written to carry on when a search, a clone or a page open fails (that is why every tool is
  // offered), so a failure is something it has already handled, and showing it would ask the learner
  // to worry about a problem that no longer exists. The next line simply says what it did next.
  const last = steps.length ? steps[steps.length - 1] : undefined;

  // ask_human genuinely pauses the turn (see progress.py's ask()): the worker thread is blocked on
  // the server waiting for this exact answer, so the spinner would be lying -- nothing proceeds
  // until the learner replies.
  if (last?.kind === "question" && !last.answered) {
    // Every question this turn already asked and got answered, in order -- the current (still
    // pending) one is the last of `steps`, so it is never included here.
    const history: AnsweredQuestion[] = steps
      .filter((s) => s.kind === "question" && s.answered)
      .map((s) => ({ question: s.text, answer: s.answer ?? "" }));
    return (
      <QuestionPrompt
        // Remounts on a genuinely new question (never on a repeat poll of the same one, so typing
        // mid-poll survives): without this, a second ask_human call in the same turn left whatever
        // the learner had typed for the first question sitting in the new question's own textarea.
        key={last.text}
        question={last.text}
        history={history}
        submitting={submitting}
        onAnswer={async (text) => {
          setSubmitting(true);
          try {
            await submitAnswer(turnId, text);
          } catch {
            // The next poll is the source of truth: a failed submit just leaves the question
            // pending, and the learner can retype and try again.
          } finally {
            setSubmitting(false);
          }
        }}
      />
    );
  }

  const text = last ? `${last.text}${last.detail ? ` ${last.detail}` : ""}` : "Getting started…";

  return (
    <div className="working" role="status" aria-live="polite">
      <div className="working-spinner" aria-hidden="true" />
      <h2 className="working-title">{title}</h2>
      <p className="working-step">{text}</p>
    </div>
  );
}
