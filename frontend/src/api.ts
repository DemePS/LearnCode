import type {
  AdminSessionDetail,
  AdminSessionSummary,
  AdminStats,
  AdminUser,
  AskResponse,
  Me,
  PageResponse,
  ProgressResponse,
  SessionListResponse,
  StartResult,
  ExerciseListResponse,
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

/** Runs agent.clarify once, with no history yet (the only call that ever has none), and -- only once
 * it is satisfied -- the roadmap turn. See types.ts's StartResult: not ready carries a session_id
 * too, which answerClarify answers against; the backend holds the growing Q&A list from here on, not
 * this frontend. */
export function startSession(objective: string, turnId = ""): Promise<StartResult> {
  return fetch("/api/learn/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ objective, turn_id: turnId }),
  }).then(asJson<StartResult>);
}

/** Answers whatever question startSession (or a previous call here) returned for this session. May
 * come back not ready again (another question) or ready (the roadmap turn ran) -- same StartResult
 * shape either way, so the caller branches on it exactly as it does after startSession. */
export function answerClarify(sessionId: string, answer: string, turnId = ""): Promise<StartResult> {
  return fetch(`/api/learn/${sessionId}/clarify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer, turn_id: turnId }),
  }).then(asJson<StartResult>);
}

export function sendAction(
  sessionId: string,
  action: string,
  payload: Record<string, unknown> = {},
  turnId = "",
): Promise<PageResponse> {
  return fetch(`/api/learn/${sessionId}/action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, payload, turn_id: turnId }),
  }).then(asPageResponse);
}

/** The live feed for a turn that is still running. Never throws on an unknown turn id -- the backend
 * answers those with an empty, finished feed, since a poll can arrive just after a turn ended. */
export function getProgress(turnId: string): Promise<ProgressResponse> {
  return fetch(`/api/learn/progress/${encodeURIComponent(turnId)}`).then(asJson<ProgressResponse>);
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
