import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ApiError,
  GITHUB_LOGIN_URL,
  answerQuestion,
  continueTemplate,
  getExercise,
  getMe,
  getProgress,
  getRoadmap,
  getSession,
  getTemplateExercise,
  getTemplateRoadmap,
  listTemplates,
  logout,
  sendAction,
  startSession,
} from "./api";
import { ActivityFeed } from "./components/ActivityFeed";
import { AdminPanel } from "./components/AdminPanel";
import { AskAI } from "./components/AskAI";
import { GlobalQuestionOverlay } from "./components/GlobalQuestionOverlay";
import { PageRenderer } from "./components/PageRenderer";
import { EMPTY_INDEX, indexRoadmap, type ExerciseIndex } from "./components/actionLabel";
import { ProjectList } from "./components/ProjectList";
import { RoadmapToc } from "./components/RoadmapToc";
import { Md } from "./components/Md";
import {
  LANDING_COPY,
  LANDING_LANGS,
  LANDING_LANG_STORAGE_KEY,
  detectLandingLang,
  type LandingLang,
} from "./i18n/landing";
import { previewText } from "./previewText";
import { navigate, routeForPath, type Route } from "./routes";
import { isPending, type Me, type Page, type RoadmapBlock, type TemplateSummary } from "./types";

/** How many of a template's exercises a signed-out visitor may open in full -- mirrors the backend's
 * own gate (app/templates.py's FREE_EXERCISES). This is only what the UI shows as locked; the actual
 * gate is server-side, so getting this wrong here would be a confusing UI, never a real bypass. */
const TEMPLATE_FREE_EXERCISES = 3;

/** All of an exercise page's markdown blocks, joined -- what the pre-sign-in preview reads (no
 * actions block: there is nothing to submit before signing in, so it is never rendered here). */
function markdownOf(page: Page): string {
  return page.blocks
    .filter((b): b is { type: "markdown"; content: string } => b.type === "markdown")
    .map((b) => b.content)
    .join("\n\n");
}

function goToSignIn() {
  window.location.href = GITHUB_LOGIN_URL;
}

/** The four steps' icons on the pre-sign-in intro screen (plain inline SVG -- no image asset or
 * icon library, since nothing here is a screenshot of the real product), language-independent and so
 * kept apart from their title/text, which come from i18n/landing.ts and are zipped with these by
 * position (see INTRO_STEPS's render below). Module scope because the content is static; recreating
 * it on every render would buy nothing. */
const INTRO_ICONS: JSX.Element[] = [
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 12c0 4.42-4.03 8-9 8-1.08 0-2.11-.17-3.06-.48L4 21l1.07-3.2C3.78 16.5 3 14.33 3 12c0-4.42 4.03-8 9-8s9 3.58 9 8Z" />
  </svg>,
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round">
    <path d="M9 6h11M9 12h11M9 18h11" />
    <path d="m4 6 1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2" />
  </svg>,
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round">
    <path d="m8 9-4 3 4 3m8-6 4 3-4 3" />
    <path d="m10.5 16 1.5 1.5L15 14" />
  </svg>,
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="9" />
    <path d="M3 12h18M12 3c2.5 2.6 4 6 4 9s-1.5 6.4-4 9c-2.5-2.6-4-6-4-9s1.5-6.4 4-9Z" />
  </svg>,
];

const SESSION_STORAGE_KEY = "learncode.session_id";
// Reserved action id the frontend's own "Back to roadmap" button always sends, regardless of what
// action ids the agent invented for its own buttons on the current page (see PAGE_SYSTEM_PROMPT).
const SHOW_ROADMAP_ACTION = "show_roadmap";
// Must match page_schema.RETRY_ACTION, the id of every error page's "Try again" button.
const RETRY_ACTION = "retry";

const OTHER_PROJECT_BUSY =
  "This step still has to be written, and another project is being generated -- try again once it's done.";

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

type Theme = "light" | "dark";
const THEME_STORAGE_KEY = "learncode.theme";
const FONT_SCALE_STORAGE_KEY = "learncode.font_scale";
// Three steps either side of the default -- enough to matter, not so many the control itself needs
// a label to read. Applied as a `font-size` on <html> (see App's effect below) so every rem-based
// size in styles.css scales together.
const FONT_SCALES = [0.875, 1, 1.125, 1.25];

/** The one LearnCode mark: blocks forming an L, and the learner's own piece slotting in. Used both in
 * TopBar (every signed-in/admin screen) and the pre-sign-in landing nav -- previously two separately-drawn SVGs (and a third, different one in favicon.svg)
 * that had already drifted in color and shape from each other. Keep public/favicon.svg identical. */
function BrandMark() {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#2e7d5b" />
      <rect x="5" y="7.5" width="9.2" height="9.2" rx="1.6" fill="#f2ede0" />
      <rect x="5" y="18" width="9.2" height="9.2" rx="1.6" fill="#f2ede0" />
      <rect x="15.5" y="18" width="9.2" height="9.2" rx="1.6" fill="#f2ede0" />
      <g transform="rotate(14 21.9 10)">
        <rect x="17" y="5.1" width="9.8" height="9.8" rx="1.8" fill="#ffc24b" />
        <circle cx="21.9" cy="8.6" r="1.9" fill="#1d5a40" />
        <path d="M18.9 13.4c0-3.8 6-3.8 6 0z" fill="#1d5a40" />
      </g>
    </svg>
  );
}

/** The brand + a row of this screen's own action buttons, with the theme and font-size controls
 * always present at the end -- previously five near-identical copies of this same header, inlined
 * separately in each screen (see git history), which is exactly the kind of near-duplication a
 * redesign should collapse into one place rather than restyle five times over. */
function TopBar({
  children,
  theme,
  onToggleTheme,
  fontScaleIndex,
  onFontScaleChange,
}: {
  children?: ReactNode;
  theme: Theme;
  onToggleTheme: () => void;
  fontScaleIndex: number;
  onFontScaleChange: (index: number) => void;
}) {
  return (
    <header className="topbar">
      <span className="brand">
        <BrandMark />
        LearnCode
      </span>
      <div className="topbar-actions">
        {children}
        <div className="font-scale-group" role="group" aria-label="Text size">
          <button
            type="button"
            className="btn btn-link font-scale-btn"
            disabled={fontScaleIndex === 0}
            onClick={() => onFontScaleChange(fontScaleIndex - 1)}
            aria-label="Decrease text size"
          >
            A-
          </button>
          <button
            type="button"
            className="btn btn-link font-scale-btn"
            disabled={fontScaleIndex === FONT_SCALES.length - 1}
            onClick={() => onFontScaleChange(fontScaleIndex + 1)}
            aria-label="Increase text size"
          >
            A+
          </button>
        </div>
        <button
          type="button"
          className="btn btn-link theme-toggle"
          onClick={onToggleTheme}
          aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
        >
          {theme === "light" ? "🌙" : "☀️"}
        </button>
      </div>
    </header>
  );
}

function App() {
  // null = still asking the server who this is; the three screens that follow (sign-in, loading,
  // app) are decided from it, so nothing else may render before it resolves.
  const [me, setMe] = useState<Me | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  // The reference templates (see backend/app/templates.py), fetched once the examples screen is
  // first shown -- null means "not fetched yet", [] means "fetched, server has none ready".
  const [exampleTemplates, setExampleTemplates] = useState<TemplateSummary[] | null>(null);
  const [exampleTemplateIndex, setExampleTemplateIndex] = useState(0);
  // False = the picker screen (every template, grouped by category, nothing else) -- its own page,
  // not the roadmap shown alongside it. Set true only once a visitor actually clicks one.
  const [exampleTemplatePicked, setExampleTemplatePicked] = useState(false);
  const [exampleRoadmapPage, setExampleRoadmapPage] = useState<Page | null>(null);
  // Full exercise pages read so far for the selected template, keyed by open_action -- the first
  // TEMPLATE_FREE_EXERCISES are prefetched alongside the roadmap (for the hover preview and an
  // instant open), and a later one opened past that is 403 anyway, so it's never added here.
  const [exampleExercises, setExampleExercises] = useState<Record<string, Page>>({});
  // The open exercise (null = the roadmap list itself); exampleLocked is shown instead of an
  // exercise at or past TEMPLATE_FREE_EXERCISES.
  const [exampleOpenAction, setExampleOpenAction] = useState<string | null>(null);
  const [exampleLocked, setExampleLocked] = useState(false);
  const [exampleLoading, setExampleLoading] = useState(false);
  const [exampleError, setExampleError] = useState<string | null>(null);
  // "Continue with this roadmap" is a real POST (see continueTemplate), not a plain navigation, so
  // it needs its own busy flag to disable the button while it's in flight.
  const [continuing, setContinuing] = useState(false);
  // Persisted across visits the same way the session id is: a returning learner should not have to
  // re-pick either every time. Defaults to light (the new "Confident Journal" look) rather than the
  // system's own light/dark preference -- an explicit choice here, not inherited from the OS, is what
  // "pick dark" vs. "pick light" is supposed to mean.
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    return saved === "dark" ? "dark" : "light";
  });
  const [fontScaleIndex, setFontScaleIndex] = useState<number>(() => {
    // Number(null) is 0, not NaN -- without this check, a learner who has never touched the control
    // (no stored value at all) was defaulted to index 0, the *smallest* size, not the normal one.
    const raw = localStorage.getItem(FONT_SCALE_STORAGE_KEY);
    if (raw === null) return 1;
    const saved = Number(raw);
    return Number.isInteger(saved) && saved >= 0 && saved < FONT_SCALES.length ? saved : 1;
  });
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_STORAGE_KEY, theme);
  }, [theme]);
  useEffect(() => {
    document.documentElement.style.fontSize = `${FONT_SCALES[fontScaleIndex] * 16}px`;
    localStorage.setItem(FONT_SCALE_STORAGE_KEY, String(fontScaleIndex));
  }, [fontScaleIndex]);
  // The pre-sign-in landing pitch's own language -- see i18n/landing.ts. Detected once at mount
  // (browser language, or a saved prior choice), then only ever changed by the switcher on that
  // screen; nothing else in the app reads this.
  const [landingLang, setLandingLang] = useState<LandingLang>(detectLandingLang);
  useEffect(() => {
    try {
      localStorage.setItem(LANDING_LANG_STORAGE_KEY, landingLang);
    } catch {
      // Private browsing / blocked storage -- the choice just does not survive a reload.
    }
  }, [landingLang]);
  const [sessionId, setSessionId] = useState<string | null>(() =>
    localStorage.getItem(SESSION_STORAGE_KEY),
  );
  const [page, setPage] = useState<Page | null>(null);
  const [objective, setObjective] = useState("");
  const [running, setRunning] = useState(false);
  const busy = running;
  const [error, setError] = useState<string | null>(null);
  const [resuming, setResuming] = useState(sessionId !== null);
  // The turn the activity feed watches, set as the request that starts that turn is issued -- never
  // afterwards. Setting it only once the response came back meant the feed mounted for zero frames:
  // React batches the "stop running" update with it, so the feed was never visible at all.
  const [turnId, setTurnId] = useState("");
  // Which project turnId belongs to, and what to call it in the global question overlay below --
  // this tab tracks at most one turn at a time (see resumeGeneration and ProjectList's "Start a new
  // project", both guarded on `running`), so one pair is enough. sessionId can differ from this while
  // the learner is looking at a *different*, already-finished project -- that is exactly the case
  // this exists to detect (see the branch below that chooses ActivityFeed vs PageRenderer).
  const [turnSessionId, setTurnSessionId] = useState<string | null>(null);
  const [turnLabel, setTurnLabel] = useState("");
  // The tracked turn's latest unanswered ask_human question, kept up to date by waitForTurn's own
  // poll regardless of which screen is on-screen -- ActivityFeed polls independently for its own
  // inline display, this is what drives GlobalQuestionOverlay when that screen isn't the one showing.
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [answeringGlobally, setAnsweringGlobally] = useState(false);
  // Shown briefly after the learner cancels a running turn (see handleCancelTurn) -- confirms the
  // click actually did something, since the screen underneath it just quietly reverts to whatever
  // page was there before, with nothing else marking that a cancellation happened.
  const [cancelToast, setCancelToast] = useState(false);
  // The project list is a screen of its own, not a panel over the roadmap: it is where a learner picks
  // a project to go back to, so it replaces the page rather than covering it. It has a URL (/projects),
  // as every screen does, so a reload keeps the learner on it.
  const [route, setRoute] = useState<Route>(() => routeForPath(window.location.pathname));
  // A turn that finishes in the background (see applyPage) needs the *current* route, not whatever it
  // was when the turn started -- the async function that calls applyPage closed over `route` from
  // that earlier render, which goes stale the moment the learner navigates elsewhere while it waits.
  const routeRef = useRef(route);
  useEffect(() => {
    routeRef.current = route;
  }, [route]);
  const showProjects = route.screen === "projects";
  const showAdmin = route.screen === "admin";
  // Whether the pre-sign-in screen is showing the examples browser instead of the sign-in pitch --
  // its own screen, reached from "New here? See some examples first »", not content embedded inside
  // the landing page itself. It has a URL (/examples), as every screen does, so a direct link or a
  // reload lands on it instead of bouncing back to the sign-in pitch; the sub-state below (which
  // template, which exercise is open) is still a free look and is not itself persisted.
  const showExamples = route.screen === "examples";
  // The roadmap's exercises, kept as the learner moves. Derived from `page` in one place rather than at
  // every setPage, because the pages that need it most (an exercise page) are the ones that carry no
  // roadmap: it is what lets the "move on" button's own open_action read as "Exercise 6: ..." there.
  const [exerciseIndex, setExerciseIndex] = useState<ExerciseIndex>(EMPTY_INDEX);
  useEffect(() => {
    if (page) setExerciseIndex((previous) => indexRoadmap(page, previous));
  }, [page]);

  // A page swap (roadmap -> an exercise, one exercise -> the next, "Back to roadmap") is a state
  // update, not a real browser navigation, so nothing resets scroll on its own -- without this, a
  // long exercise finished at the bottom left the *next* page's bottom in view instead of its top.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [page]);

  // The template list, fetched once the examples screen is first opened -- not before, since a
  // visitor who signs in straight away never needs it.
  useEffect(() => {
    if (!showExamples || exampleTemplates !== null) return;
    let cancelled = false;
    listTemplates()
      .then((res) => {
        if (!cancelled) setExampleTemplates(res.templates);
      })
      .catch((err) => {
        if (!cancelled) setExampleError(messageFor(err));
      });
    return () => {
      cancelled = true;
    };
  }, [showExamples, exampleTemplates]);

  // The selected template's roadmap, plus its first TEMPLATE_FREE_EXERCISES exercises in full (for
  // the hover preview, and so opening one of them is instant) -- refetched whenever the tab changes.
  useEffect(() => {
    if (!exampleTemplatePicked) return;
    if (!exampleTemplates || exampleTemplates.length === 0) return;
    const slug = exampleTemplates[exampleTemplateIndex]?.slug;
    if (!slug) return;
    let cancelled = false;
    setExampleRoadmapPage(null);
    setExampleExercises({});
    setExampleOpenAction(null);
    setExampleLocked(false);
    setExampleError(null);
    setExampleLoading(true);
    getTemplateRoadmap(slug)
      .then(async (roadmapPage) => {
        if (cancelled) return;
        setExampleRoadmapPage(roadmapPage);
        const block = roadmapPage.blocks.find((b) => b.type === "roadmap") as
          | RoadmapBlock
          | undefined;
        const free = (block?.items ?? []).slice(0, TEMPLATE_FREE_EXERCISES);
        const pages = await Promise.all(
          free.map((item) => getTemplateExercise(slug, item.open_action).catch(() => null)),
        );
        if (cancelled) return;
        const byAction: Record<string, Page> = {};
        free.forEach((item, i) => {
          const fetched = pages[i];
          if (fetched) byAction[item.open_action] = fetched;
        });
        setExampleExercises(byAction);
      })
      .catch((err) => {
        if (!cancelled) setExampleError(messageFor(err));
      })
      .finally(() => {
        if (!cancelled) setExampleLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [exampleTemplates, exampleTemplateIndex, exampleTemplatePicked]);

  /** Open one of the examples screen's own roadmap items: a free one opens straight from
   * exampleExercises (prefetched), a locked one shows the sign-in gate instead of a page. */
  async function openExampleItem(openAction: string, index: number) {
    if (index >= TEMPLATE_FREE_EXERCISES) {
      setExampleLocked(true);
      return;
    }
    if (exampleExercises[openAction]) {
      setExampleOpenAction(openAction);
      return;
    }
    const slug = exampleTemplates?.[exampleTemplateIndex]?.slug;
    if (!slug) return;
    setExampleLoading(true);
    try {
      const exercisePage = await getTemplateExercise(slug, openAction);
      setExampleExercises((previous) => ({ ...previous, [openAction]: exercisePage }));
      setExampleOpenAction(openAction);
    } catch (err) {
      setExampleError(messageFor(err));
    } finally {
      setExampleLoading(false);
    }
  }

  /** "Continue with this roadmap": save the whole template as a real (guest-cookie-tagged) project
   * server-side -- no model call, just a row copy -- then send the browser into the real GitHub
   * sign-in, which claims it into the account the moment that finishes (see auth.py's
   * github_callback). A failure here still falls through to plain sign-in: better a blank project
   * than a dead button. */
  async function handleContinueTemplate() {
    const slug = exampleTemplates?.[exampleTemplateIndex]?.slug;
    if (!slug || continuing) return;
    setContinuing(true);
    try {
      await continueTemplate(slug);
    } catch {
      // best effort -- sign in anyway, just without a pre-made project waiting.
    } finally {
      goToSignIn();
    }
  }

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
      if (
        next.screen !== "projects" &&
        next.screen !== "objective" &&
        next.screen !== "admin" &&
        next.screen !== "examples"
      ) {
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
    if (
      next.screen === "objective" ||
      next.screen === "projects" ||
      next.screen === "admin" ||
      next.screen === "examples"
    )
      return;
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
   * carrying a roadmap block is the roadmap -- checked first, because the roadmap keeps its own
   * open_action too (see agent.py's _split_exercises), so testing open_action first would route it
   * as an exercise. Anything else with an open_action is an exercise; anything else is the project's
   * newest page. */
  function routeForPage(current: Page, id: string): Route {
    if (current.blocks.some((b) => b.type === "roadmap")) return { screen: "roadmap", sessionId: id };
    if (current.open_action) return { screen: "exercise", sessionId: id, exerciseId: current.open_action };
    return { screen: "project", sessionId: id };
  }

  function applyPage(id: string, resultPage: Page, replace: boolean) {
    // Only show the finished turn's page when the learner is still on the screen that was
    // waiting for it (the bare generation view, or this same project). If they navigated to another
    // project or the project list while it ran, jumping there now would rip them away from whatever
    // they're doing -- the page is saved regardless, so opening this project later already shows it.
    const current = routeRef.current;
    const stillWaitingHere =
      current.screen === "objective" || ("sessionId" in current && current.sessionId === id);
    if (!stillWaitingHere) return;
    localStorage.setItem(SESSION_STORAGE_KEY, id);
    setSessionId(id);
    setPage(resultPage);
    // A new project starts on its roadmap, and the URL says so -- so a reload lands there rather
    // than on a bare /projects.
    const next = routeForPage(resultPage, id);
    navigate(next, replace);
    setRoute(next);
  }

  /** Ends whatever turn is currently tracked, everywhere it is tracked: the inline feed, the
   * ProjectList "tap to resume" state, and the global question overlay alike. */
  function clearTurn() {
    setRunning(false);
    setTurnSessionId(null);
    setTurnLabel("");
    setPendingQuestion(null);
  }

  /** Waits for a backgrounded turn (see api.ts's TurnPending) to actually finish, by polling its
   * progress feed itself -- the same endpoint ActivityFeed polls for display, but as its own,
   * independent loop, so whether the page ends up fetched and shown never depends on timing against
   * ActivityFeed's own poll ticks. Resolves once the feed reports done; the caller still has to fetch
   * the page itself (this never returns page content), but by then routes.py's
   * _run_turn_in_background has already persisted it, so that fetch is guaranteed to find it. */
  async function waitForTurn(turnId: string): Promise<{ cancelled: boolean }> {
    while (true) {
      const snap = await getProgress(turnId);
      // Drives GlobalQuestionOverlay (see the render below): the ONE thing that must reach the
      // learner regardless of which screen they're on, since the turn is genuinely paused server-side
      // until this is answered (see progress.py's ask()), not merely busy. ActivityFeed polls the same
      // endpoint on its own for its inline QuestionPrompt; this is independent of whether it is mounted.
      const last = snap.steps[snap.steps.length - 1];
      setPendingQuestion(last?.kind === "question" && !last.answered ? last.text : null);
      // Checked before `done`, not after: a cancelled turn is eventually marked done too (see
      // agent.py's TurnCancelled handling), but by then the caller must already have decided not to
      // fetch-and-apply its page -- the learner asked to leave, and the page it produces is whatever
      // half-finished thing it was doing when it noticed, not something to show.
      if (snap.cancelled) return { cancelled: true };
      if (snap.done) return { cancelled: false };
      await new Promise((resolve) => setTimeout(resolve, 600));
    }
  }

  /** What runs once a turn that answered with a TurnPending marker (see api.ts) actually finishes. */
  async function finishPendingTurn(turnId: string, id: string, replace: boolean) {
    try {
      const { cancelled } = await waitForTurn(turnId);
      if (cancelled) return;
      const res = await getSession(id);
      applyPage(id, res.page, replace);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      clearTurn();
    }
  }

  /** Same as finishPendingTurn, but for the turn that designs the roadmap: fetched through
   * getRoadmap (store.roadmap_page), which looks for the "roadmap" block itself, rather than
   * getSession's latest_page -- the roadmap keeps its own open_action (see _split_exercises), so
   * latest_page's "newest page" would otherwise be routed as an exercise by routeForPage, which
   * checks open_action before the roadmap block. */
  async function finishPendingRoadmap(turnId: string, id: string, replace: boolean) {
    try {
      const { cancelled } = await waitForTurn(turnId);
      if (cancelled) return;
      const res = await getRoadmap(id);
      applyPage(id, res.page, replace);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      clearTurn();
    }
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
    setTurnLabel(obj);
    setRunning(true);
    try {
      const res = await startSession(obj, turn);
      // Known the moment the request answers, pending or not -- the row already exists server-side
      // by then (see routes.start's store.create_session), so there is no window where a turn is
      // running but turnSessionId still says otherwise.
      setTurnSessionId(res.session_id);
      if (isPending(res)) {
        // Still running in the background -- waitForTurn (inside finishPendingRoadmap) is its own
        // poll, independent of ActivityFeed's, so there is nothing else to coordinate here.
        void finishPendingRoadmap(turn, res.session_id, true);
        return;
      }
      applyPage(res.session_id, res.page, true);
      clearTurn();
    } catch (err) {
      setError(messageFor(err));
      clearTurn();
    }
  }

  /** An action clicked while a *different* project's turn runs. Read-only GETs, never sendAction: that
   * could start a second turn, and this tab tracks one at a time (see turnSessionId). A retry always
   * needs a turn, even though an earlier attempt's page is stored under the same id. */
  async function openStoredPage(id: string, action: string) {
    setError(null);
    try {
      if (action === RETRY_ACTION) throw new ApiError(404, "");
      const res = action === SHOW_ROADMAP_ACTION ? await getRoadmap(id) : await getExercise(id, action);
      applyPage(id, res.page, false);
    } catch (err) {
      const needsTurn = err instanceof ApiError && err.status === 404;
      setError(needsTurn ? OTHER_PROJECT_BUSY : messageFor(err));
      window.scrollTo({ top: 0 });
    }
  }

  async function handleAction(action: string, payload: Record<string, unknown> = {}) {
    if (!sessionId) return;
    if (running) {
      if (turnSessionId !== sessionId) await openStoredPage(sessionId, action);
      return;
    }
    // "Back to roadmap" always answers from the stored roadmap -- never a turn -- so it never needs
    // the feed. Every other action might run a turn (the backend answers from storage when it already
    // can, but the frontend has no way to tell in advance), so the feed is shown for those.
    const graded = action !== SHOW_ROADMAP_ACTION;
    // One id, used for both the feed and the request: if they differed, the poll would watch a turn the
    // server never recorded. It is set before the await, because setting it after the response would
    // batch it with setRunning(false) and the feed would never be visible.
    const turn = graded ? newTurnId() : "";
    setTurnId(turn);
    if (graded) {
      setTurnSessionId(sessionId);
      setTurnLabel(page?.title ?? "");
      setRunning(true);
    }
    setError(null);
    let pending = false;
    try {
      const res = await sendAction(sessionId, action, payload, turn);
      if (isPending(res)) {
        pending = true;
        void finishPendingTurn(turn, sessionId, false);
        return;
      }
      applyPage(sessionId, res.page, false);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      if (!pending && graded) clearTurn();
    }
  }

  /** Runs once ActivityFeed has told the backend to stop the turn and the learner has seen that
   * confirmed. The turn was told to stop, not killed outright (see progress.cancel), so
   * finishPendingTurn/finishPendingRoadmap's own poll may still be in flight -- their `cancelled`
   * check (see waitForTurn) is what stops them from later overwriting `page` with whatever the turn
   * was doing when it noticed. This just takes the feed off-screen and shows the page that was
   * already there, which reads as "back to where you left off" since `page`/`route` were never
   * replaced in the first place. */
  function handleCancelTurn() {
    clearTurn();
    setCancelToast(true);
    window.setTimeout(() => setCancelToast(false), 3000);
  }

  /** Leaves whatever screen the learner is on for the bare "generating" view, without disturbing a
   * *different* project's page that may already be loaded (sessionId/page) -- reused by ProjectList's
   * "tap to resume" and the global overlay's "View full progress", both of which want to watch the
   * ONE turn this tab tracks regardless of where that was clicked from. */
  function viewRunningTurn() {
    setSessionId(null);
    setPage(null);
    navigate({ screen: "objective" });
    setRoute({ screen: "objective" });
  }

  /** ProjectList's "tap to resume": the generating row clicked may be a turn this tab started itself
   * earlier (already tracked) or one discovered only through SessionSummary.active_turn_id -- a reload,
   * or a turn another tab or device started. Either way, the only thing that actually needs doing is
   * making sure finishPendingRoadmap's poll is running for it; `turnSessionId !== id` guards against
   * starting a second, redundant poll for a turn this tab is already watching. */
  function resumeGeneration(id: string, turn: string, label: string) {
    if (turnSessionId !== id) {
      setTurnId(turn);
      setTurnSessionId(id);
      setTurnLabel(label);
      setRunning(true);
      void finishPendingRoadmap(turn, id, true);
    }
    viewRunningTurn();
  }

  /** Answers the tracked turn's pending question from the global overlay (see
   * GlobalQuestionOverlay), reusing the same endpoint ActivityFeed's own QuestionPrompt calls --
   * waitForTurn's next poll tick is what actually clears `pendingQuestion` and dismisses the overlay,
   * not this call directly, since that is the same signal ActivityFeed itself waits for. */
  async function handleAnswerGlobally(text: string) {
    setAnsweringGlobally(true);
    try {
      await answerQuestion(turnId, text);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setAnsweringGlobally(false);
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

  // Shown on top of whatever screen below renders, whenever the ONE turn this tab tracks is paused on
  // a question for a project other than the one on screen right now -- the turn is genuinely stuck
  // server-side until it is answered (see progress.py's ask()), so it must reach the learner wherever
  // they are, not only on that project's own screen. Omitted (not merely hidden) from the one branch
  // below that already shows this inline, via ActivityFeed's own QuestionPrompt -- showing both at once
  // would answer the same question twice over.
  const globalQuestionOverlay =
    pendingQuestion && turnSessionId !== null ? (
      <GlobalQuestionOverlay
        projectLabel={turnLabel || "Your project"}
        question={pendingQuestion}
        submitting={answeringGlobally}
        onAnswer={handleAnswerGlobally}
        onViewProgress={viewRunningTurn}
      />
    ) : null;

  if (!authChecked) {
    return <div className="shell shell-centered">Loading…</div>;
  }

  if (!me) {
    if (showExamples) {
      const templates = exampleTemplates ?? [];
      const current = templates[exampleTemplateIndex];
      // Grouped by category, in each category's first-appearance order, so a visitor browsing by
      // what they want to learn (agentic AI, full-stack, ...) doesn't have to read every tab title.
      const categories: { category: string; templates: TemplateSummary[] }[] = [];
      for (const t of templates) {
        let group = categories.find((c) => c.category === t.category);
        if (!group) {
          group = { category: t.category, templates: [] };
          categories.push(group);
        }
        group.templates.push(t);
      }
      const roadmapBlock = exampleRoadmapPage?.blocks.find((b) => b.type === "roadmap") as
        | RoadmapBlock
        | undefined;
      const openExercise = exampleOpenAction ? exampleExercises[exampleOpenAction] : undefined;
      // Same ExerciseIndex shape the signed-in app builds from its own roadmap (see
      // actionLabel.ts), so the exact same RoadmapToc sidebar can be reused here rather than
      // reinvented -- a visitor looking at an example exercise sees exactly what a real project
      // looks like, roadmap sidebar included, not just its main content.
      const exampleExerciseIndex: ExerciseIndex = exampleRoadmapPage
        ? indexRoadmap(exampleRoadmapPage, EMPTY_INDEX)
        : EMPTY_INDEX;
      return (
        <div className="shell">
          <TopBar
            theme={theme}
            onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
            fontScaleIndex={fontScaleIndex}
            onFontScaleChange={setFontScaleIndex}
          >
            {/* Same place and style the real app puts its own "Back to roadmap" (see this
                component's non-example render, further down) -- a top-bar link, not a bordered
                button sitting awkwardly after the exercise's own content. */}
            {exampleTemplatePicked && openExercise && (
              <button className="btn btn-link" onClick={() => setExampleOpenAction(null)}>
                Back to roadmap
              </button>
            )}
            <button
              className="btn btn-link"
              onClick={() => {
                navigate({ screen: "objective" });
                setRoute({ screen: "objective" });
              }}
            >
              ← Back to sign in
            </button>
          </TopBar>
          <div className="project-layout">
          <main>
            <h1>Try one for real, before you sign in</h1>
            <div className="intro-examples">
              {/* The picker (every template, grouped by category) and a picked template's own
                  roadmap/exercise are two different things a visitor is looking at, so they get
                  two different screens -- not a list with content for one of its own rows glued
                  on below it. */}
              {!exampleTemplatePicked && (
                <div className="intro-examples-label">
                  Real roadmaps, open -- the first {TEMPLATE_FREE_EXERCISES} exercises of each
                  included.
                </div>
              )}
              {!exampleTemplatePicked && categories.length > 0 && (
                <div className="intro-examples-categories">
                  {categories.map((group) => (
                    <div key={group.category} className="intro-examples-category">
                      <div className="intro-examples-category-label">{group.category}</div>
                      {/* Same card look as a signed-in learner's "Your projects" list (see
                          ProjectList.tsx) -- a template a visitor can open is still a project, so it
                          reads as one instead of a differently-styled pill. */}
                      <ul className="project-list">
                        {group.templates.map((t) => {
                          const i = templates.indexOf(t);
                          return (
                            <li key={t.slug} className="project-row">
                              <button
                                type="button"
                                className="project-open"
                                onClick={() => {
                                  setExampleTemplateIndex(i);
                                  setExampleOpenAction(null);
                                  setExampleLocked(false);
                                  setExampleTemplatePicked(true);
                                }}
                              >
                                <span className="project-objective">{t.title ?? t.objective}</span>
                                <span className="project-meta">{t.level}</span>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
              {exampleTemplatePicked && (
                <button
                  type="button"
                  className="btn btn-link intro-examples-back"
                  onClick={() => {
                    setExampleTemplatePicked(false);
                    setExampleOpenAction(null);
                    setExampleLocked(false);
                  }}
                >
                  ← Back to examples
                </button>
              )}
              {exampleError && <p className="error">{exampleError}</p>}
              {!exampleTemplatePicked ? null : exampleLoading && !exampleRoadmapPage ? (
                <p className="roadmap-hint">Loading…</p>
              ) : exampleLocked ? (
                <div className="intro-examples-locked">
                  <p>
                    That's the first {TEMPLATE_FREE_EXERCISES} exercises -- sign in with GitHub to
                    keep going on a real project of your own.
                  </p>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={handleContinueTemplate}
                    disabled={continuing}
                  >
                    {continuing ? "Saving…" : "Sign in with GitHub"}
                  </button>
                  <button type="button" className="btn btn-link" onClick={() => setExampleLocked(false)}>
                    Back to roadmap
                  </button>
                </div>
              ) : openExercise ? (
                <div className="intro-examples-exercise">
                  <h1 className="intro-examples-exercise-title">{openExercise.title}</h1>
                  <div className="block block-markdown">
                    <Md>{markdownOf(openExercise)}</Md>
                  </div>
                </div>
              ) : current && roadmapBlock && exampleRoadmapPage ? (
                <>
                  <div className="intro-examples-level">{current.level}</div>
                  <h1>{exampleRoadmapPage.title}</h1>
                  {exampleRoadmapPage.subtitle && (
                    <p className="page-subtitle">{exampleRoadmapPage.subtitle}</p>
                  )}
                  <div className="block block-markdown">
                    <Md>{markdownOf(exampleRoadmapPage)}</Md>
                  </div>
                  <p className="roadmap-hint">Click a step to open it.</p>
                  <ol className="block block-roadmap">
                    {roadmapBlock.items.map((item, i) => {
                      const locked = i >= TEMPLATE_FREE_EXERCISES;
                      const preview = exampleExercises[item.open_action];
                      return (
                        <li
                          key={item.id}
                          className={`roadmap-item clickable${locked ? " locked" : ""}`}
                          onClick={() => openExampleItem(item.open_action, i)}
                          role="button"
                          tabIndex={0}
                        >
                          <span className="roadmap-title">
                            {item.title}
                            {locked && <span className="roadmap-lock" aria-hidden="true"> 🔒</span>}
                          </span>
                          <span className="roadmap-summary">{item.summary}</span>
                          {!locked && preview && (
                            <span className="roadmap-item-preview">
                              {previewText(markdownOf(preview))}
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                </>
              ) : null}
            </div>
            {exampleTemplatePicked && !exampleLocked && !openExercise && current && (
              <div className="intro-cta-row">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleContinueTemplate}
                  disabled={continuing}
                >
                  {continuing ? "Saving…" : "Continue with this roadmap"}
                </button>
                {/* A full navigation, not a fetch: the browser must follow the OAuth redirect. */}
                <button type="button" className="btn btn-primary" onClick={goToSignIn}>
                  Generate a new roadmap
                </button>
              </div>
            )}
          </main>
          {/* Never beside the picker or the roadmap itself, same rule as the signed-in app (see
              App.tsx's own RoadmapToc usage) -- only beside an actual open exercise. */}
          {exampleTemplatePicked && openExercise && (
            <RoadmapToc
              index={exampleExerciseIndex}
              currentAction={exampleOpenAction}
              onAction={(action) => {
                const i = roadmapBlock?.items.findIndex((it) => it.open_action === action) ?? -1;
                if (i >= 0) openExampleItem(action, i);
              }}
            />
          )}
          </div>
          {/* Visible once a visitor has an actual exercise open, same as the real app -- not on the
              template list or the roadmap overview, which have nothing to ask a question about yet. */}
          {openExercise && <AskAI signedOut />}
        </div>
      );
    }
    const landingCopy = LANDING_COPY[landingLang];
    return (
      <div className="shell shell-intro">
        <nav className="intro-nav">
          <div className="intro-logo">
            <BrandMark />
            <span>LearnCode</span>
          </div>
          <select
            className="intro-lang-select"
            aria-label="Language"
            value={landingLang}
            onChange={(e) => setLandingLang(e.target.value as LandingLang)}
          >
            {LANDING_LANGS.map(({ code, label }) => (
              <option key={code} value={code}>{label}</option>
            ))}
          </select>
        </nav>

        <div className="intro-hero">
          <div className="intro-hero-text">
            <h1>{landingCopy.tagline}</h1>
            <p>{landingCopy.subhead}</p>
            <div className="intro-hero-cta">
              <a className="btn btn-primary" href={GITHUB_LOGIN_URL}>{landingCopy.signIn}</a>
              <button
                type="button"
                className="btn btn-soft"
                onClick={() => {
                  navigate({ screen: "examples" });
                  setRoute({ screen: "examples" });
                }}
              >
                {landingCopy.seeExamples}
              </button>
            </div>
          </div>
          <div className="intro-hero-visual">
            <img src="/hero-gateway.png"
                alt="A real LearnCode project: an architecture diagram, real generated code, and the Ask AI button" />
            <ul className="intro-hero-notes">
              {landingCopy.heroNotes.map((note) => <li key={note}>{note}</li>)}
            </ul>
          </div>
        </div>

        <div className="intro-how">
          <p className="intro-how-label">{landingCopy.howItWorks}</p>
          <ul className="intro-steps intro-steps-cards">
            {landingCopy.steps.map((step, i) => (
              <li key={step.title}>
                <span className="intro-icon" aria-hidden="true">{INTRO_ICONS[i]}</span>
                <strong>{step.title}.</strong>
                <span>{step.text}</span>
              </li>
            ))}
          </ul>
          {/* Same CTAs as the hero, repeated here: a visitor who scrolled this far to read "how it
              works" shouldn't have to scroll back up to actually act on it. */}
          <div className="intro-hero-cta intro-bottom-cta">
            <a className="btn btn-primary" href={GITHUB_LOGIN_URL}>{landingCopy.signIn}</a>
            <button
              type="button"
              className="btn btn-soft"
              onClick={() => {
                navigate({ screen: "examples" });
                setRoute({ screen: "examples" });
              }}
            >
              {landingCopy.seeExamples}
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (showAdmin) {
    return (
      <div className="shell">
        <TopBar
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
          fontScaleIndex={fontScaleIndex}
          onFontScaleChange={setFontScaleIndex}
        >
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
        </TopBar>
        <main>
          <AdminPanel />
        </main>
        {globalQuestionOverlay}
      </div>
    );
  }

  if (resuming) {
    return (
      <div className="shell shell-centered">
        Loading your session…
        {globalQuestionOverlay}
      </div>
    );
  }

  if (showProjects) {
    return (
      <div className="shell">
        <TopBar
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
          fontScaleIndex={fontScaleIndex}
          onFontScaleChange={setFontScaleIndex}
        >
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
        </TopBar>
        <main>
          <ProjectList
            currentSessionId={sessionId}
            onOpen={openProject}
            onResumeGeneration={resumeGeneration}
            onNew={() => {
              startOver();
            }}
            newDisabled={running}
          />
        </main>
        {globalQuestionOverlay}
      </div>
    );
  }

  if (!sessionId || !page) {
    if (running) {
      return (
        <div className="shell">
          <TopBar
            theme={theme}
            onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
            fontScaleIndex={fontScaleIndex}
            onFontScaleChange={setFontScaleIndex}
          >
            {/* The turn keeps running in the background either way (see finishPendingRoadmap) --
                this just lets the learner stop watching it, not stop it; ProjectList's own "tap to
                resume" row is the way back in. Disabled until turnSessionId is known: setRunning(true)
                happens before startSession's response comes back (see handleStart), and the session
                row this screen is about doesn't exist server-side until that response arrives --
                navigating to the list in that narrow window would show it without the new project,
                since the one GET racing ahead of the POST that creates it would just find nothing yet. */}
            <button
              type="button"
              className="btn btn-link"
              disabled={!turnSessionId}
              onClick={() => {
                navigate({ screen: "projects" });
                setRoute({ screen: "projects" });
              }}
            >
              My projects
            </button>
          </TopBar>
          <main className="shell-centered">
            <ActivityFeed turnId={turnId} active={running} onCancel={handleCancelTurn} />
          </main>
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
            question first if your objective leaves something important open. The course itself
            can be written in English, French, Spanish, German, or any other language -- just say
            so (or write your objective in that language).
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
  // Whether THIS project's own turn is the one running, as opposed to some other project's turn the
  // learner merely hasn't finished watching (see turnSessionId above) -- "Back to roadmap" re-reads
  // this project's own stored page, which only has to wait for the former.
  const busyHere = running && turnSessionId === sessionId;

  return (
    <div className="shell">
      <TopBar
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
        fontScaleIndex={fontScaleIndex}
        onFontScaleChange={setFontScaleIndex}
      >
        {!onRoadmap && (
          <button className="btn btn-link" onClick={() => handleAction(SHOW_ROADMAP_ACTION)} disabled={busyHere}>
            Back to roadmap
          </button>
        )}
        {/* Not disabled by busy: watching another project's own turn finish is not a reason to trap
            the learner on this screen -- see resumeGeneration/viewRunningTurn for the way back to it. */}
        <button className="btn btn-link" onClick={() => { navigate({ screen: "projects" }); setRoute({ screen: "projects" }); }}>
          My projects
        </button>
        {/* Disabled globally (any turn, not just this project's own): this tab tracks at most one at
            a time (see turnSessionId), and starting a second here would overwrite that tracking rather
            than genuinely run alongside it. */}
        <button className="btn btn-link" onClick={startOver} disabled={busy}>
          Start a new project
        </button>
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
      </TopBar>
      <div className="project-layout">
        <main>
          {error && <p className="error">{error}</p>}
          {/* While a *registered* turn runs the feed takes the page's place rather than sitting above
              it: the turn is going to replace this whole screen with a new page in under a minute, so
              there is nothing worth reading underneath, and the one thing the learner needs is to see
              it is still going. */}
          {busyHere ? (
            <ActivityFeed
              turnId={turnId}
              active={running}
              title="Working on it"
              onCancel={handleCancelTurn}
            />
          ) : (
            <PageRenderer page={page} onAction={handleAction} submitting={busyHere} index={exerciseIndex} />
          )}
        </main>
        {/* Never beside the roadmap itself -- it already lists every stage as its own content, so a
            second copy next to it would just repeat the page the learner is already looking at. */}
        {!onRoadmap && !busyHere && (
          <RoadmapToc index={exerciseIndex} currentAction={page.open_action} onAction={handleAction} />
        )}
      </div>
      {!busyHere && <AskAI sessionId={sessionId} page={page} />}
      <div className="toast-stack">
        <div className={`toast${cancelToast ? " toast-visible" : ""}`}>
          <span className="toast-dot" aria-hidden="true" />
          <span>Generation cancelled.</span>
        </div>
      </div>
      {/* Only when a *different* project's turn needs an answer -- this project's own would already
          show inline above via ActivityFeed's QuestionPrompt. */}
      {turnSessionId !== sessionId && globalQuestionOverlay}
    </div>
  );
}

export default App;
