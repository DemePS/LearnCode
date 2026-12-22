import type {
  AdminSessionDetail,
  AdminSessionSummary,
  AdminStats,
  AdminUser,
  AskResponse,
  Me,
  Page,
  PageResponse,
  ProgressResponse,
  SessionListResponse,
  ExerciseListResponse,
  TemplateListResponse,
  TurnResult,
} from "./types";

/** A failed API call, carrying the HTTP status so callers can tell the cases apart that need
 * different handling: 401 means "not signed in" (show the sign-in screen), 409 means "a turn is
 * already running for this session" (a short message, not an error screen -- nothing is broken). */
export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function asJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(res.status, detail.detail ?? `Request failed: ${res.status}`);
  }
  return res.json();
}

const asPageResponse = asJson<PageResponse>;

/** Creates a session and runs the roadmap turn directly. Anything the agent needs to ask first, it
 * asks itself mid-turn with the ask_human tool -- there is no separate pre-pass here anymore.
 *
 * Resolves to the finished page directly for the common case (the backend waits briefly for the turn
 * before answering), or to a TurnPending marker for a turn slow enough to outlast that wait -- the
 * caller then watches the existing progress poll (already running for the activity feed) and
 * refetches the session's page once it reports done, rather than this call staying pending for the
 * turn's full, possibly multi-minute, duration. */
export function startSession(objective: string, turnId = ""): Promise<TurnResult> {
  return fetch("/api/learn/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ objective, turn_id: turnId }),
  }).then(asJson<TurnResult>);
}

/** See startSession's docstring -- the same fast-page-or-pending-marker contract applies here. */
export function sendAction(
  sessionId: string,
  action: string,
  payload: Record<string, unknown> = {},
  turnId = "",
): Promise<TurnResult> {
  return fetch(`/api/learn/${sessionId}/action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, payload, turn_id: turnId }),
  }).then(asJson<TurnResult>);
}

/** The live feed for a turn that is still running. Never throws on an unknown turn id -- the backend
 * answers those with an empty, finished feed, since a poll can arrive just after a turn ended. */
export function getProgress(turnId: string): Promise<ProgressResponse> {
  return fetch(`/api/learn/progress/${encodeURIComponent(turnId)}`).then(asJson<ProgressResponse>);
}

/** Answers a question the agent asked mid-turn with the ask_human tool -- the one step in the feed
 * that genuinely pauses the turn server-side (see progress.py's ask()) rather than just being slow. */
export function answerQuestion(turnId: string, answer: string): Promise<{ ok: boolean }> {
  return fetch(`/api/learn/progress/${encodeURIComponent(turnId)}/answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer }),
  }).then(asJson<{ ok: boolean }>);
}

/** Asks the backend to stop a running turn (see routes.py's cancel_turn for how little that can
 * promise: the worker notices at its next tool call, not instantly). Fire-and-forget from the
 * caller's point of view -- the frontend stops showing "Working on it" and navigates away the
 * moment this resolves, rather than waiting for the turn to actually finish unwinding. */
export function cancelTurn(turnId: string): Promise<{ ok: boolean }> {
  return fetch(`/api/learn/progress/${encodeURIComponent(turnId)}/cancel`, {
    method: "POST",
  }).then(asJson<{ ok: boolean }>);
}

export function getSession(sessionId: string): Promise<PageResponse> {
  return fetch(`/api/learn/${sessionId}`).then(asPageResponse);
}

/** The stored roadmap, whatever screen the learner is on. A GET, so asking for a screen the agent
 * already produced can never reach the model. */
export function getRoadmap(sessionId: string): Promise<PageResponse> {
  return fetch(`/api/learn/${sessionId}/roadmap`).then(asPageResponse);
}

/** This project's exercises, in roadmap order -- read from stored pages, no turn. */
export function listExercises(sessionId: string): Promise<ExerciseListResponse> {
  return fetch(`/api/learn/${sessionId}/exercises`).then(asJson<ExerciseListResponse>);
}

/** One stored exercise, draft included. Opening an exercise is a plain read. */
export function getExercise(sessionId: string, exerciseId: string): Promise<PageResponse> {
  return fetch(`/api/learn/${sessionId}/exercises/${encodeURIComponent(exerciseId)}`).then(
    asPageResponse,
  );
}

/** The caller's own sessions, newest first -- what lets a reload resume the most recent project when
 * localStorage no longer names one (cleared, or from another browser). */
export function listSessions(): Promise<SessionListResponse> {
  return fetch("/api/learn").then(asJson<SessionListResponse>);
}

/** Forget one project: its pages, its session and its clones. Throws a 409 ApiError while a step is
 * still running for it, which the caller should say out loud rather than retry. */
export function deleteSession(sessionId: string): Promise<{ ok: boolean }> {
  return fetch(`/api/learn/${sessionId}`, { method: "DELETE" }).then(asJson<{ ok: boolean }>);
}

/** Who this browser is signed in as; throws an ApiError with status 401 when it is not. */
export function getMe(): Promise<Me> {
  return fetch("/api/auth/me").then(asJson<Me>);
}

/** Drop the server-side session (the cookie alone is useless), then the caller reloads. */
export function logout(): Promise<{ ok: boolean }> {
  return fetch("/api/auth/logout", { method: "POST" }).then(asJson<{ ok: boolean }>);
}

/** Where "Sign in with GitHub" points. A plain navigation, not a fetch: the browser has to follow the
 * 302 all the way to github.com for the learner to see GitHub's own consent screen. */
export const GITHUB_LOGIN_URL = "/api/auth/github/login";

/** The whole app's usage, for the admin panel. Every /api/admin/* call 403s a non-admin (require_admin
 * in auth.py), which asJson surfaces as an ordinary ApiError the panel can show. */
export function adminStats(): Promise<AdminStats> {
  return fetch("/api/admin/stats").then(asJson<AdminStats>);
}

export function adminListUsers(): Promise<AdminUser[]> {
  return fetch("/api/admin/users").then(asJson<AdminUser[]>);
}

export function adminListUserSessions(userId: number): Promise<AdminSessionSummary[]> {
  return fetch(`/api/admin/users/${userId}/sessions`).then(asJson<AdminSessionSummary[]>);
}

export function adminGetSession(sessionId: string): Promise<AdminSessionDetail> {
  return fetch(`/api/admin/sessions/${sessionId}`).then(asJson<AdminSessionDetail>);
}

/** Delete any learner's session, admin-side -- no ownership check, unlike deleteSession above. */
export function adminDeleteSession(sessionId: string): Promise<{ ok: boolean }> {
  return fetch(`/api/admin/sessions/${sessionId}`, { method: "DELETE" }).then(asJson<{ ok: boolean }>);
}

/** The two reference roadmaps shown before sign-in. Public: no cookie, no 401. */
export function listTemplates(): Promise<TemplateListResponse> {
  return fetch("/api/templates").then(asJson<TemplateListResponse>);
}

/** A template's full roadmap -- every item, including the ones past the free count (only opening one
 * of those is gated; seeing that it exists is not). Public. */
export function getTemplateRoadmap(slug: string): Promise<Page> {
  return fetch(`/api/templates/${encodeURIComponent(slug)}/roadmap`)
    .then(asJson<{ page: Page }>)
    .then((r) => r.page);
}

/** One of a template's free exercises, in full. Throws a 403 ApiError past the free count -- the
 * backend's own gate, not just the frontend hiding the button. */
export function getTemplateExercise(slug: string, exerciseId: string): Promise<Page> {
  return fetch(`/api/templates/${encodeURIComponent(slug)}/exercises/${encodeURIComponent(exerciseId)}`)
    .then(asJson<{ page: Page }>)
    .then((r) => r.page);
}

/** "Continue with this roadmap": copies the whole template (every exercise, not just the free ones)
 * into a real project tagged with a guest cookie the backend sets on this response -- claimed into
 * the learner's own account the instant they sign in (see backend/app/auth.py's github_callback). No
 * model call, so nothing here costs anything per visitor. */
export function continueTemplate(slug: string): Promise<{ session_id: string }> {
  return fetch(`/api/templates/${encodeURIComponent(slug)}/continue`, { method: "POST" }).then(
    asJson<{ session_id: string }>,
  );
}

export function askQuestion(
  sessionId: string,
  question: string,
  context: Record<string, unknown> = {},
): Promise<AskResponse> {
  return fetch(`/api/learn/${sessionId}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, context }),
  }).then(asJson<AskResponse>);
}

/** Fire-and-forget: pays the backend's one-time, process-wide Ask AI setup cost now, while the
 * learner is just looking at the page, instead of on their first real question (see agent.py's
 * warmup()). No answer to wait for and nothing useful to do with a failure -- the worst case is
 * just that the next real question pays the cost it would have anyway. */
export function warmupAskAI(sessionId: string): void {
  fetch(`/api/learn/${sessionId}/ask/warmup`, { method: "POST" }).catch(() => {});
}

