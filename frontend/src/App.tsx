import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  GITHUB_LOGIN_URL,
  getExercise,
  getMe,
  getRoadmap,
  getSession,
  logout,
  sendAction,
  startSession,
} from "./api";
import { ActivityFeed } from "./components/ActivityFeed";
import { AdminPanel } from "./components/AdminPanel";
import { AskAI } from "./components/AskAI";
import { PageRenderer } from "./components/PageRenderer";
import { EMPTY_INDEX, indexRoadmap, type ExerciseIndex } from "./components/actionLabel";
import { ProjectList } from "./components/ProjectList";
import { Md } from "./components/Md";
import { DEMO_FREE_EXERCISES, DEMO_ROADMAPS, previewText } from "./exampleRoadmaps";
import { navigate, routeForPath, type Route } from "./routes";
import { isPending, type Me, type Page } from "./types";

const PENDING_OBJECTIVE_KEY = "learncode_pending_objective";

/** Carries a demo roadmap's objective across the GitHub OAuth redirect (a full navigation, so no
 * component state survives it), so "Commencer cette roadmap" hands the real app a pre-filled
 * objective instead of landing on a blank form right after sign-in asks for the same sentence
 * again. null for the plain "start fresh" button. */
function startSignIn(objective: string | null) {
  if (objective) localStorage.setItem(PENDING_OBJECTIVE_KEY, objective);
  else localStorage.removeItem(PENDING_OBJECTIVE_KEY);
  window.location.href = GITHUB_LOGIN_URL;
}

/** The four steps on the pre-sign-in intro screen: an icon (plain inline SVG -- no image asset or
 * icon library, since nothing here is a screenshot of the real product), a title and the body text.
 * Module scope because the content is static; recreating it on every render would buy nothing. */
const INTRO_STEPS: { icon: JSX.Element; title: string; text: string }[] = [
  {
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
          strokeLinecap="round" strokeLinejoin="round">
        <path d="M21 12c0 4.42-4.03 8-9 8-1.08 0-2.11-.17-3.06-.48L4 21l1.07-3.2C3.78 16.5 3 14.33 3 12c0-4.42 4.03-8 9-8s9 3.58 9 8Z" />
      </svg>
    ),
    title: "Tell it what you want to build",
    text: 'One sentence is enough -- "I want to learn AI engineering with Python", "I want to learn '
      + 'data engineering on AWS", "I want to learn quantum computing with Rust". It may ask one '
      + "quick question first, including your experience level, so the project matches where you "
      + "are.",
  },
  {
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
          strokeLinecap="round" strokeLinejoin="round">
        <path d="M9 6h11M9 12h11M9 18h11" />
        <path d="m4 6 1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2" />
      </svg>
    ),
    title: "An agent designs a real project, broken into exercises",
    text: "Each one is a hands-on coding task, grounded in real GitHub repositories rather than an "
      + "invented toy example.",
  },
  {
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
          strokeLinecap="round" strokeLinejoin="round">
        <path d="m8 9-4 3 4 3m8-6 4 3-4 3" />
        <path d="m10.5 16 1.5 1.5L15 14" />
      </svg>
    ),
    title: "You write the code, on your own machine",
    text: "Every exercise shows you the full project files to copy in, one small change left for "
      + "you to make yourself, and the real commands to run -- with Ask AI there if you get stuck.",
  },
  {
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
          strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 3v12m0 0 4-4m-4 4-4-4" />
        <path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
      </svg>
    ),
    title: "Run it for real",
    text: "Download the project at any point and run it on your own machine -- useful for anything "
      + "the server can't run for you, like GPU-bound work.",
  },
];

const SESSION_STORAGE_KEY = "learncode.session_id";
// Reserved action id the frontend's own "Back to roadmap" button always sends, regardless of what
// action ids the agent invented for its own buttons on the current page (see PAGE_SYSTEM_PROMPT).
const SHOW_ROADMAP_ACTION = "show_roadmap";

/** A fresh id per turn, so the activity feed polls the turn it is actually watching. `crypto` is
 * absent on an insecure origin, hence the fallback -- this id only has to be unique per turn. */
function newTurnId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/** Why a request failed, in the words the learner needs. A 409 is not a fault: it means a turn for
 * this session is already running (a double click, or two tabs on the same project), so saying so is
 * more useful than the raw detail string -- and it must not clear the page they are looking at. */
function messageFor(err: unknown): string {
  if (err instanceof ApiError && err.status === 409) {
    return "A step is already running for this project -- wait for it to finish, then try again.";
  }
  return err instanceof Error ? err.message : String(err);
}

function App() {
  // null = still asking the server who this is; the three screens that follow (sign-in, loading,
  // app) are decided from it, so nothing else may render before it resolves.
  const [me, setMe] = useState<Me | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  // Whether the pre-sign-in screen is showing the examples browser instead of the sign-in pitch --
  // its own screen, reached from "New here? See some examples first »", not content embedded inside
  // the landing page itself. Not persisted: it's a free look, not state worth remembering between
  // visits.
  const [showExamples, setShowExamples] = useState(false);
  // Which of DEMO_ROADMAPS the examples screen is showing, and where in it. demoItemIndex is the
  // open exercise (null = the roadmap list itself); demoLocked is shown instead of an exercise at or
  // past DEMO_FREE_EXERCISES.
  const [exampleRoadmapIndex, setExampleRoadmapIndex] = useState(0);
  const [demoItemIndex, setDemoItemIndex] = useState<number | null>(null);
  const [demoLocked, setDemoLocked] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(() =>
    localStorage.getItem(SESSION_STORAGE_KEY),
  );
  const [page, setPage] = useState<Page | null>(null);
  // Prefilled from "Commencer cette roadmap" (see startSignIn) when the GitHub redirect lands back
  // here right after -- consumed once so a later, unrelated project doesn't inherit it.
  const [objective, setObjective] = useState(() => {
    const pending = localStorage.getItem(PENDING_OBJECTIVE_KEY);
    if (pending) localStorage.removeItem(PENDING_OBJECTIVE_KEY);
    return pending ?? "";
  });
  const [running, setRunning] = useState(false);
  const busy = running;
  const [error, setError] = useState<string | null>(null);
  const [resuming, setResuming] = useState(sessionId !== null);
  // The turn the activity feed watches, set as the request that starts that turn is issued -- never
  // afterwards. Setting it only once the response came back meant the feed mounted for zero frames:
  // React batches the "stop running" update with it, so the feed was never visible at all.
  const [turnId, setTurnId] = useState("");
  // Set only while startSession/sendAction answered with a TurnPending marker (see api.ts): what to
  // do once ActivityFeed's onDone reports the backgrounded turn actually finished. A ref, not state,
  // because it is never rendered from and must be visible to the onDone callback passed down this
  // same render without becoming a dependency that restarts that effect.
  const pendingCompletion = useRef<(() => void) | null>(null);
  // The project list is a screen of its own, not a panel over the roadmap: it is where a learner picks
  // a project to go back to, so it replaces the page rather than covering it. It has a URL (/projects),
  // as every screen does, so a reload keeps the learner on it.
  const [route, setRoute] = useState<Route>(() => routeForPath(window.location.pathname));
  const showProjects = route.screen === "projects";
  const showAdmin = route.screen === "admin";
  // The roadmap's exercises, kept as the learner moves. Derived from `page` in one place rather than at
  // every setPage, because the pages that need it most (an exercise page) are the ones that carry no
  // roadmap: it is what lets the "move on" button's own open_action read as "Exercise 6: ..." there.
  const [exerciseIndex, setExerciseIndex] = useState<ExerciseIndex>(EMPTY_INDEX);
  useEffect(() => {
    if (page) setExerciseIndex((previous) => indexRoadmap(page, previous));
  }, [page]);

  // Who the browser is signed in as, before anything else: every other call needs the session cookie,
  // and asking for a project first would only bounce off a 401 we cannot distinguish from a failure.
  useEffect(() => {
    getMe()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setAuthChecked(true));
  }, []);

  /** Land wherever the URL says, or on the project list.
   *
   * A direct link to a project/roadmap/exercise still wins -- that is what a reload or a shared link
   * asked for, and it says which screen the learner was on, not just which project. Anything else
   * (starting at "/", or a direct link that no longer resolves) lands on the list: a learner picks a
   * project explicitly instead of being dropped back into whichever one they last touched, which used
   * to happen even on a fresh "/" visit and hid the list behind a button inside that project. */
  useEffect(() => {
    if (!authChecked || !me) return;
    let cancelled = false;

    async function resume() {
      const fromUrl = routeForPath(window.location.pathname);
      if (fromUrl.screen === "project" || fromUrl.screen === "roadmap" || fromUrl.screen === "exercise") {
        try {
          const res =
            fromUrl.screen === "exercise"
              ? await getExercise(fromUrl.sessionId, fromUrl.exerciseId)
              : fromUrl.screen === "roadmap"
                ? await getRoadmap(fromUrl.sessionId)
                : await getSession(fromUrl.sessionId);
          if (cancelled) return;
          localStorage.setItem(SESSION_STORAGE_KEY, fromUrl.sessionId);
          setSessionId(fromUrl.sessionId);
          setPage(res.page);
          return;
        } catch {
          // Gone, someone else's, or no such exercise: land on the list below, rather than left
          // pointing at a project that cannot be shown.
        }
      }
      if (fromUrl.screen === "admin" || fromUrl.screen === "projects") {
        // `route`'s own initial state already matches the URL, so the right screen is already
        // showing -- there is nothing here to resume.
        return;
      }
      if (cancelled) return;
      localStorage.removeItem(SESSION_STORAGE_KEY);
      setSessionId(null);
      setPage(null);
      navigate({ screen: "projects" }, true);
      setRoute({ screen: "projects" });
    }

    resume()
      .catch((err) => {
        if (!cancelled) setError(messageFor(err));
      })
      .finally(() => {
        if (!cancelled) setResuming(false);
      });
    return () => {
      cancelled = true;
    };
  }, [authChecked, me]);

  // Back/forward. The browser already changed the URL, so this only has to agree with it: the screen
  // follows from `route`, and the page follows from which project the URL names.
  useEffect(() => {
    function onPop() {
      const next = routeForPath(window.location.pathname);
      setRoute(next);
      if (next.screen !== "projects" && next.screen !== "objective" && next.screen !== "admin") {
        void openFromRoute(next);
      }
    }
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Open whatever a route names, reading pages from the database. No turn: every route into a
   * project is a GET, which is the point of the per-screen paths. */
  async function openFromRoute(next: Route) {
    if (next.screen === "objective" || next.screen === "projects" || next.screen === "admin") return;
    setResuming(true);
    setError(null);
    try {
      const res =
        next.screen === "exercise"
          ? await getExercise(next.sessionId, next.exerciseId)
          : next.screen === "roadmap"
            ? await getRoadmap(next.sessionId)
            : await getSession(next.sessionId);
      localStorage.setItem(SESSION_STORAGE_KEY, next.sessionId);
      setSessionId(next.sessionId);
      setPage(res.page);
    } catch (err) {
      // A URL that names a project this learner cannot see: say so on the objective form rather than
      // leaving the address bar pointing at a screen that will never render.
      setError(messageFor(err));
      setPage(null);
      setSessionId(null);
      navigate({ screen: "objective" }, true);
      setRoute({ screen: "objective" });
    } finally {
      setResuming(false);
    }
  }

  /** Remember which screen a project's page belongs at, so a reload reopens the same one. A page
   * carrying its own open_action is an exercise; a page with a roadmap is the roadmap; anything else
   * is the project's newest page. */
  function routeForPage(current: Page, id: string): Route {
    if (current.open_action) return { screen: "exercise", sessionId: id, exerciseId: current.open_action };
    if (current.blocks.some((b) => b.type === "roadmap")) return { screen: "roadmap", sessionId: id };
    return { screen: "project", sessionId: id };
  }

  function applyPage(id: string, resultPage: Page, replace: boolean) {
    localStorage.setItem(SESSION_STORAGE_KEY, id);
    setSessionId(id);
    setPage(resultPage);
    // A new project starts on its roadmap, and the URL says so -- so a reload lands there rather
    // than on a bare /projects.
    const next = routeForPage(resultPage, id);
    navigate(next, replace);
    setRoute(next);
  }

  /** What runs once a turn that answered with a TurnPending marker (see api.ts) actually finishes --
   * called from ActivityFeed's onDone, by way of `pendingCompletion` (see its declaration above). By
   * then the backgrounded turn has persisted its page (routes.py's _run_turn_in_background only marks
   * progress done after that save), so this plain refetch is guaranteed to find it. */
  async function finishPendingTurn(id: string, replace: boolean) {
    try {
      const res = await getSession(id);
      applyPage(id, res.page, replace);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setRunning(false);
    }
  }

  /** Wired to both ActivityFeed instances' onDone: takes whatever handleStart/handleAction left in
   * `pendingCompletion` and runs it, exactly once. A no-op when the turn that just finished never
   * went through the pending branch in the first place (the far more common case). */
  function handleTurnFinished() {
    const complete = pendingCompletion.current;
    pendingCompletion.current = null;
    complete?.();
  }

  async function handleStart(e: React.FormEvent) {
    e.preventDefault();
    const obj = objective.trim();
    if (!obj || busy) return;
    setError(null);
    // The id is minted per attempt and handed straight to /start -- it is not shown until that call is
    // issued, so the feed can never be pointed at a turn that does not exist. Set *before* the request
    // goes out, so the feed is mounted while the request is in flight.
    const turn = newTurnId();
    setTurnId(turn);
    setRunning(true);
    try {
      const res = await startSession(obj, turn);
      if (isPending(res)) {
        // Still running in the background -- ActivityFeed's own poll (already watching `turn`) is
        // what notices it finished; this only says what to do once it does.
        pendingCompletion.current = () => finishPendingTurn(res.session_id, true);
        return;
      }
      applyPage(res.session_id, res.page, true);
      setRunning(false);
    } catch (err) {
      setError(messageFor(err));
      setRunning(false);
    }
  }

  async function handleAction(action: string, payload: Record<string, unknown> = {}) {
    if (!sessionId || busy) return;
    // "Back to roadmap" always answers from the stored roadmap -- never a turn -- so it never needs
    // the feed. Every other action might run a turn (the backend answers from storage when it already
    // can, but the frontend has no way to tell in advance), so the feed is shown for those.
    const graded = action !== SHOW_ROADMAP_ACTION;
    // One id, used for both the feed and the request: if they differed, the poll would watch a turn the
    // server never recorded. It is set before the await, because setting it after the response would
    // batch it with setRunning(false) and the feed would never be visible.
    const turn = graded ? newTurnId() : "";
    setTurnId(turn);
    if (graded) setRunning(true);
    setError(null);
    let pending = false;
    try {
      const res = await sendAction(sessionId, action, payload, turn);
      if (isPending(res)) {
        pending = true;
        pendingCompletion.current = () => finishPendingTurn(sessionId, false);
        return;
      }
      setPage(res.page);
      const next = routeForPage(res.page, sessionId);
      navigate(next);
      setRoute(next);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      if (!pending) setRunning(false);
    }
  }

  /** Leave the project list for the project this browser was on, without re-fetching the page it
   * already has in memory. */
  function backToProject() {
    if (!sessionId || !page) {
      startOver();
      return;
    }
    const next = routeForPage(page, sessionId);
    navigate(next);
    setRoute(next);
  }

  function startOver() {
    localStorage.removeItem(SESSION_STORAGE_KEY);
    setSessionId(null);
    setPage(null);
    setObjective("");
    setError(null);
    navigate({ screen: "objective" });
    setRoute({ screen: "objective" });
  }

  /** Open a project from the list. The pages are read back rather than regenerated, so this is one
   * request and no turn: nothing here is busy, and the list is left behind only once the pages are in
   * hand (a failure keeps the learner on the list, with the reason, instead of on a blank screen). */
  async function openProject(id: string) {
    setResuming(true);
    setError(null);
    try {
      const res = await getSession(id);
      localStorage.setItem(SESSION_STORAGE_KEY, id);
      setSessionId(id);
      setPage(res.page);
      const next = routeForPage(res.page, id);
      navigate(next);
      setRoute(next);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setResuming(false);
    }
  }

  async function handleSignOut() {
    try {
      await logout();
    } finally {
      // A reload rather than resetting the state above: the cookie is gone either way, so anything
      // still in memory belongs to a learner who is no longer signed in.
      window.location.reload();
    }
  }

  if (!authChecked) {
    return <div className="shell shell-centered">Loading…</div>;
  }

  if (!me) {
    if (showExamples) {
      const demo = DEMO_ROADMAPS[exampleRoadmapIndex];
      return (
        <div className="shell">
          <header className="topbar">
            <span className="brand">LearnCode</span>
            <div className="topbar-actions">
              <button className="btn btn-link" onClick={() => setShowExamples(false)}>
                ← Back to sign in
              </button>
            </div>
          </header>
          <main>
            <h1>Try one for real, before you sign in</h1>
            <div className="intro-examples">
              <div className="intro-examples-label">
                Two real roadmaps, open -- the first {DEMO_FREE_EXERCISES} exercises of each
                included.
              </div>
              <div className="intro-examples-tabs">
                {DEMO_ROADMAPS.map((d, i) => (
                  <button
                    key={d.objective}
                    type="button"
                    className={`intro-examples-tab${i === exampleRoadmapIndex ? " active" : ""}`}
                    onClick={() => {
                      setExampleRoadmapIndex(i);
                      setDemoItemIndex(null);
                      setDemoLocked(false);
                    }}
                  >
                    {d.objective}
                  </button>
                ))}
              </div>
              {demoLocked ? (
                <div className="intro-examples-locked">
                  <p>
                    That's the first {DEMO_FREE_EXERCISES} exercises -- sign in with GitHub to keep
                    going on a real project of your own.
                  </p>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => startSignIn(demo.objective)}
                  >
                    Sign in with GitHub
                  </button>
                  <button type="button" className="btn btn-link" onClick={() => setDemoLocked(false)}>
                    Back to roadmap
                  </button>
                </div>
              ) : demoItemIndex !== null ? (
                <div className="intro-examples-exercise">
                  <div className="intro-examples-exercise-title">
                    {demo.items[demoItemIndex].title}
                  </div>
                  <Md>{demo.items[demoItemIndex].body ?? ""}</Md>
                  <button type="button" className="btn btn-secondary" onClick={() => setDemoItemIndex(null)}>
                    Back to roadmap
                  </button>
                </div>
              ) : (
                <>
                  <div className="intro-examples-level">{demo.level}</div>
                  <p className="roadmap-hint">Click a step to open it.</p>
                  <ol className="block block-roadmap">
                    {demo.items.map((item, i) => {
                      const locked = i >= DEMO_FREE_EXERCISES;
                      return (
                        <li
                          key={item.title}
                          className={`roadmap-item clickable${locked ? " locked" : ""}`}
                          onClick={() => (locked ? setDemoLocked(true) : setDemoItemIndex(i))}
                          role="button"
                          tabIndex={0}
                        >
                          <span className="roadmap-title">
                            {item.title}
                            {locked && <span className="roadmap-lock" aria-hidden="true"> 🔒</span>}
                          </span>
                          <span className="roadmap-summary">{item.summary}</span>
                          {!locked && item.body && (
                            <span className="roadmap-item-preview">{previewText(item.body)}</span>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                </>
              )}
            </div>
            {!demoLocked && (
              <div className="intro-cta-row">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => startSignIn(demo.objective)}
                >
                  Continue with this roadmap
                </button>
                {/* A full navigation, not a fetch: the browser must follow the OAuth redirect. */}
                <button type="button" className="btn btn-primary" onClick={() => startSignIn(null)}>
                  Generate a new roadmap
                </button>
              </div>
            )}
          </main>
        </div>
      );
    }
    return (
      <div className="shell shell-centered shell-intro">
        <div className="intro-orb intro-orb-a" aria-hidden="true" />
        <div className="intro-orb intro-orb-b" aria-hidden="true" />
        <a className="intro-credit" href="https://www.flickr.com/photos/151415985@N06/36819065315"
           target="_blank" rel="noreferrer">
          Photo by Wallboat (CC0)
        </a>
        <div className="signin intro">
          <h1>LearnCode</h1>
          <p className="intro-tagline">Save yourself from tutorial hell.</p>
          <p>Here's how it works, before you sign in:</p>
          <ul className="intro-steps">
            {INTRO_STEPS.map((step) => (
              <li key={step.title}>
                <span className="intro-icon" aria-hidden="true">{step.icon}</span>
                <span>
                  <strong>{step.title}.</strong> {step.text}
                </span>
              </li>
            ))}
          </ul>
          <a className="btn btn-primary" href={GITHUB_LOGIN_URL}>Sign in with GitHub</a>
          <button type="button" className="btn btn-link" onClick={() => setShowExamples(true)}>
            New here? See some examples first »
          </button>
        </div>
      </div>
    );
  }

  if (showAdmin) {
    return (
      <div className="shell">
        <header className="topbar">
          <span className="brand">LearnCode</span>
          <div className="topbar-actions">
            {(sessionId || page) && (
              <button className="btn btn-link" onClick={backToProject}>
                Back to project
              </button>
            )}
            <button
              className="btn btn-link"
              onClick={() => { navigate({ screen: "projects" }); setRoute({ screen: "projects" }); }}
            >
              My projects
            </button>
            <div className="topbar-user">
              <span className="user">
                {me.avatar_url && <img className="avatar" src={me.avatar_url} alt="" />}
                <span className="user-login">{me.login}</span>
              </span>
              <button className="btn btn-link topbar-signout" onClick={handleSignOut}>
                Sign out
              </button>
            </div>
          </div>
        </header>
        <main>
          <AdminPanel />
        </main>
      </div>
    );
  }

  if (resuming) {
    return <div className="shell shell-centered">Loading your session…</div>;
  }

  if (showProjects) {
    return (
      <div className="shell">
        <header className="topbar">
          <span className="brand">LearnCode</span>
          <div className="topbar-actions">
            {/* Only offered when there is a project to go back to: with none, the list is already the
                whole screen and the button would point at nothing. */}
            {(sessionId || page) && (
              <button className="btn btn-link" onClick={backToProject}>
                Back to project
              </button>
            )}
            {me.is_admin && (
              <button
                className="btn btn-link"
                onClick={() => { navigate({ screen: "admin" }); setRoute({ screen: "admin" }); }}
              >
                Admin
              </button>
            )}
            <div className="topbar-user">
              <span className="user">
                {me.avatar_url && <img className="avatar" src={me.avatar_url} alt="" />}
                <span className="user-login">{me.login}</span>
              </span>
              <button className="btn btn-link topbar-signout" onClick={handleSignOut}>
                Sign out
              </button>
            </div>
          </div>
        </header>
        <main>
          <ProjectList
            currentSessionId={sessionId}
            onOpen={openProject}
            onNew={() => {
              startOver();
            }}
          />
        </main>
      </div>
    );
  }

  if (!sessionId || !page) {
    if (running) {
      return (
        <div className="shell shell-centered">
          <ActivityFeed turnId={turnId} active={running} onDone={handleTurnFinished} />
        </div>
      );
    }
    return (
      <div className="shell shell-centered">
        <form className="objective-form" onSubmit={handleStart}>
          <h1>What do you want to learn to build?</h1>
          <p className="objective-hint">
            One sentence is enough -- e.g. "build a URL shortener in Python" or "learn React by
            building a Kanban board". An agent will design a real, GitHub-grounded project and
            break it into exercises you build one component at a time -- it may ask a quick
            question first if your objective leaves something important open.
          </p>
          <textarea
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="I want to learn..."
            rows={3}
            disabled={busy}
          />
          <button className="btn btn-primary" type="submit" disabled={busy || !objective.trim()}>
            {busy ? "Thinking…" : "Start"}
          </button>
          {/* The form is the only screen a learner with no project ever sees, so this is the way in
              to the list: without it, "My projects" lives inside a project they do not have yet. A
              real button, not a muted link, since it is as legitimate a thing to do here as starting
              a new one -- easy to miss as a plain link next to the "Start" button it sits below. */}
          <button type="button" className="btn btn-secondary" onClick={() => { navigate({ screen: "projects" }); setRoute({ screen: "projects" }); }}>
            My projects
          </button>
          {error && <p className="error">{error}</p>}
        </form>
      </div>
    );
  }

  // "Back to roadmap" is a frontend-owned control, not something the agent has to remember to add
  // to its own actions block -- that was fragile (the agent sometimes left it off a page entirely,
  // deterministically, not just occasionally). It's hidden only when the current page already shows
  // the roadmap itself, and always sends the same reserved action id (see PAGE_SYSTEM_PROMPT) no
  // matter what action ids the agent invented for its own buttons on this page.
  const onRoadmap = page.blocks.some((b) => b.type === "roadmap");

  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">LearnCode</span>
        <div className="topbar-actions">
          {!onRoadmap && (
            <button className="btn btn-link" onClick={() => handleAction(SHOW_ROADMAP_ACTION)} disabled={busy}>
              Back to roadmap
            </button>
          )}
          <button className="btn btn-link" onClick={() => { navigate({ screen: "projects" }); setRoute({ screen: "projects" }); }} disabled={busy}>
            My projects
          </button>
          <button className="btn btn-link" onClick={startOver}>
            Start a new project
          </button>
          {me.is_admin && (
            <button
              className="btn btn-link"
              onClick={() => { navigate({ screen: "admin" }); setRoute({ screen: "admin" }); }}
              disabled={busy}
            >
              Admin
            </button>
          )}
          <div className="topbar-user">
            <span className="user">
              {me.avatar_url && <img className="avatar" src={me.avatar_url} alt="" />}
              <span className="user-login">{me.login}</span>
            </span>
            <button className="btn btn-link topbar-signout" onClick={handleSignOut}>
              Sign out
            </button>
          </div>
        </div>
      </header>
      <main>
        {error && <p className="error">{error}</p>}
        {/* While a *registered* turn runs the feed takes the page's place rather than sitting above it:
            the turn is going to replace this whole screen with a new page in under a minute, so there
            is nothing worth reading underneath, and the one thing the learner needs is to see it is
            still going. */}
        {running ? (
          <ActivityFeed turnId={turnId} active={running} title="Working on it" onDone={handleTurnFinished} />
        ) : (
          <PageRenderer page={page} onAction={handleAction} submitting={busy} index={exerciseIndex} />
        )}
      </main>
      {!busy && <AskAI sessionId={sessionId} />}
    </div>
  );
}

export default App;
