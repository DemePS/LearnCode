/** The page spec seedagent returns on every turn (see backend/app/agent.py's PAGE_SYSTEM_PROMPT).
 * The backend never shapes this itself, so block fields are typed loosely (the agent is a well
 * instructed but not type-checked source) and PageRenderer must cope with a block missing a field
 * it expected. */

export interface MarkdownBlock {
  type: "markdown";
  content: string;
}

export interface StatRowBlock {
  type: "stat_row";
  stats: { label: string; value: string }[];
}

export interface RoadmapItem {
  id: string;
  title: string;
  summary: string;
  open_action: string;
}

export interface RoadmapBlock {
  type: "roadmap";
  items: RoadmapItem[];
}

export interface ActionItem {
  /** The id the agent invented and gets back verbatim. The button's wording is derived from this
   * (see components/actionLabel.ts) -- `label` is only present on pages the agent wrote before it
   * stopped sending one, and is ignored. */
  action: string;
  label?: string;
  style?: "primary" | "secondary";
}

export interface ActionsBlock {
  type: "actions";
  items: ActionItem[];
}

/** A block the agent produced that this frontend doesn't (yet) know how to render -- skipped, not
 * fatal, by PageRenderer's default case. Kept out of the Block union below so TypeScript can still
 * narrow on `type` for the known block kinds. */
export interface UnknownBlock {
  type: string;
  [key: string]: unknown;
}

export type Block =
  | MarkdownBlock
  | StatRowBlock
  | RoadmapBlock
  | ActionsBlock
  | UnknownBlock;

export interface Page {
  title: string;
  subtitle?: string;
  blocks: Block[];
  /** Present on every exercise page: the action id the roadmap uses to open it (see
   * backend/app/page_schema.py's Page model). Absent on the roadmap page itself. */
  open_action?: string;
}

export interface PageResponse {
  session_id: string;
  page: Page;
}

/** What /start or /action answers instead of a PageResponse when the turn they kicked off is still
 * running after the backend's own short synchronous wait -- there is no page yet (see
 * backend/app/routes.py's _start_turn). `turn_id` is what the existing progress poll already watches;
 * once that reports done, the session's current page (a plain getSession) is the page this turn
 * produced. */
export interface TurnPending {
  session_id: string;
  turn_id: string;
  pending: true;
}

/** What startSession/sendAction actually resolve to: the page directly for the common, fast case, or
 * a pending marker for a turn slow enough to outlast the backend's grace period. */
export type TurnResult = PageResponse | TurnPending;

export function isPending(result: TurnResult): result is TurnPending {
  return "pending" in result && result.pending === true;
}

export interface AskResponse {
  answer: string;
}

/** One line of the live activity feed shown while a turn runs (backend/app/progress.py). `detail`
 * names the thing being worked on, and `ok === false` marks a step the agent had to work around.
 * `kind === "question"` is the one step that genuinely pauses the turn (an ask_human call): `answered`
 * is false while it is still waiting for ActivityFeed to submit one via answerQuestion. */
export interface ProgressStep {
  text: string;
  kind: string;
  detail?: string;
  ok?: boolean | null;
  done?: boolean;
  error?: string;
  answered?: boolean;
  /** The learner's own reply, once answered -- empty while still pending. */
  answer?: string;
}

export interface ProgressResponse {
  steps: ProgressStep[];
  done: boolean;
  /** True once the learner has asked to cancel this turn (see POST .../cancel). Independent of
   * `done`: the backend notices at its next tool call, not instantly, so the frontend acts on this
   * flag itself rather than waiting for `done` to also turn true. */
  cancelled: boolean;
}

/** Who the browser is signed in as (GET /api/auth/me). The GitHub token is deliberately absent: it
 * never leaves the server (see backend/app/auth.py). */
export interface Me {
  login: string;
  name: string | null;
  avatar_url: string | null;
  is_admin: boolean;
}

/** GET /api/admin/stats: the whole app's usage at a glance. */
export interface AdminStats {
  users: number;
  sessions: number;
  pages: number;
}

/** One row of GET /api/admin/users. */
export interface AdminUser {
  id: number;
  login: string;
  name: string | null;
  avatar_url: string | null;
  is_admin: boolean;
  created_at: string;
  last_login_at: string | null;
  session_count: number;
}

/** One row of GET /api/admin/users/{id}/sessions. */
export interface AdminSessionSummary {
  id: string;
  objective: string;
  created_at: string;
  updated_at: string;
  page_count: number;
}

/** One page of GET /api/admin/sessions/{id} -- the agent's own payload, shown as-is rather than
 * rendered: an admin is inspecting the record, not playing the learner's turn. */
export interface AdminPage {
  seq: number;
  kind: string;
  action: string | null;
  created_at: string;
  payload: unknown;
}

/** GET /api/admin/sessions/{id}: one learner's project, for inspection or deletion. */
export interface AdminSessionDetail {
  id: string;
  user_id: number;
  user_login: string | null;
  objective: string;
  created_at: string;
  updated_at: string;
  pages: AdminPage[];
}

/** One entry of GET /api/learn: enough to resume a project without naming it by hand. */
export interface SessionSummary {
  id: string;
  objective: string;
  /** The roadmap's own short title for this project, shown instead of the raw objective where there
   * is one. Null until the roadmap turn has completed -- but also null forever for a session that
   * predates this field (see has_roadmap: that one is done, just has no title on record), so this
   * alone does not say whether the project is still being designed. */
  title: string | null;
  /** Whether a roadmap page actually exists for this project yet -- the real "still generating"
   * signal (see backend SessionSummary.has_roadmap for why title can't be used for this). */
  has_roadmap: boolean;
  /** The turn currently running for this session, or null -- lets a reload or a different tab resume
   * watching (and answer any question it's paused on) a turn it did not itself start (see backend
   * store.set_active_turn). Only meaningful while has_roadmap is false; a finished project never has
   * one. */
  active_turn_id: string | null;
  updated_at: string;
}

export interface SessionListResponse {
  sessions: SessionSummary[];
}

/** One entry of GET /api/learn/{id}/exercises: enough to list a project's exercises and open one. */
export interface ExerciseSummary {
  title: string;
  open_action: string;
}

/** One of the reference roadmaps shown before sign-in (see backend/app/templates.py) -- enough to
 * render the tab that picks it, not its content (a separate call fetches the roadmap itself). */
export interface TemplateSummary {
  slug: string;
  objective: string;
  title: string | null;
  level: string;
  category: string;
}

export interface TemplateListResponse {
  templates: TemplateSummary[];
}

export interface ExerciseListResponse {
  exercises: ExerciseSummary[];
}
