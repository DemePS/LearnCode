import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  adminDeleteSession,
  adminGetSession,
  adminListUserSessions,
  adminListUsers,
  adminStats,
} from "../api";
import type { AdminPage, AdminSessionDetail, AdminSessionSummary, AdminStats, AdminUser, Page } from "../types";
import { PageRenderer } from "./PageRenderer";

function fmt(iso: string | null): string {
  if (!iso) return "never";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

/** Drill-down state, kept local to this component rather than in routes.ts: an admin is inspecting
 * records, not navigating screens a reload or a shared link needs to reopen. */
type View =
  | { level: "users" }
  | { level: "sessions"; user: AdminUser }
  | { level: "session"; user: AdminUser; sessionId: string };

/** Everything behind /api/admin/*: usage stats, every user and their sessions, and the one place a
 * session can be inspected or deleted regardless of who owns it. Gated entirely server-side
 * (require_admin) -- this component only renders once App.tsx already knows `me.is_admin`, but a
 * direct visit to /admin by anyone else still just sees the 403 as an ordinary error, not a crash. */
export function AdminPanel() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [sessions, setSessions] = useState<AdminSessionSummary[] | null>(null);
  const [detail, setDetail] = useState<AdminSessionDetail | null>(null);
  const [view, setView] = useState<View>({ level: "users" });
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [selectedPage, setSelectedPage] = useState<AdminPage | null>(null);

  const errMsg = (err: unknown) =>
    err instanceof ApiError && err.status === 403
      ? "You are not an admin."
      : err instanceof Error
        ? err.message
        : String(err);

  useEffect(() => {
    adminStats()
      .then(setStats)
      .catch((err) => setError(errMsg(err)));
    adminListUsers()
      .then(setUsers)
      .catch((err) => setError(errMsg(err)));
  }, []);

  const openUser = useCallback((user: AdminUser) => {
    setError(null);
    setSessions(null);
    setView({ level: "sessions", user });
    adminListUserSessions(user.id)
      .then(setSessions)
      .catch((err) => setError(errMsg(err)));
  }, []);

  const openSession = useCallback((user: AdminUser, sessionId: string) => {
    setError(null);
    setDetail(null);
    setSelectedPage(null);
    setView({ level: "session", user, sessionId });
    adminGetSession(sessionId)
      .then(setDetail)
      .catch((err) => setError(errMsg(err)));
  }, []);

  async function handleDelete(user: AdminUser, sessionId: string) {
    setDeleting(sessionId);
    setError(null);
    try {
      await adminDeleteSession(sessionId);
      setSessions((rows) => (rows ?? []).filter((r) => r.id !== sessionId));
      setConfirming(null);
      openUser(user); // back to the (now shorter) list rather than a detail screen for a deleted row
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setDeleting(null);
    }
  }

  return (
    <div className="admin">
      <h1>Admin</h1>
      {error && <p className="error">{error}</p>}

      {stats && (
        <div className="block-stat-row admin-stats">
          <div className="stat">
            <div className="stat-value">{stats.users}</div>
            <div className="stat-label">Users</div>
          </div>
          <div className="stat">
            <div className="stat-value">{stats.sessions}</div>
            <div className="stat-label">Sessions</div>
          </div>
          <div className="stat">
            <div className="stat-value">{stats.pages}</div>
            <div className="stat-label">Pages</div>
          </div>
        </div>
      )}

      {view.level === "users" && (
        <>
          {users === null && <p className="projects-empty">Loading…</p>}
          <ul className="admin-list">
            {(users ?? []).map((u) => (
              <li key={u.id} className="admin-row">
                <button className="admin-row-open" onClick={() => openUser(u)}>
                  {u.avatar_url && <img className="avatar" src={u.avatar_url} alt="" />}
                  <span className="admin-row-main">
                    <span className="admin-row-title">
                      {u.login}
                      {u.is_admin && <span className="admin-badge">admin</span>}
                    </span>
                    <span className="project-meta">
                      {u.session_count} session{u.session_count === 1 ? "" : "s"} · last login{" "}
                      {fmt(u.last_login_at)}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      {view.level === "sessions" && (
        <>
          <button className="btn btn-link" onClick={() => setView({ level: "users" })}>
            ← All users
          </button>
          <h2>{view.user.login}'s sessions</h2>
          {sessions === null && <p className="projects-empty">Loading…</p>}
          {sessions?.length === 0 && <p className="projects-empty">No sessions.</p>}
          <ul className="admin-list">
            {(sessions ?? []).map((s) => (
              <li key={s.id} className="admin-row">
                <button className="admin-row-open" onClick={() => openSession(view.user, s.id)}>
                  <span className="admin-row-main">
                    <span className="admin-row-title">{s.objective}</span>
                    <span className="project-meta">
                      {s.page_count} page{s.page_count === 1 ? "" : "s"} · updated {fmt(s.updated_at)}
                    </span>
                  </span>
                </button>
                {confirming === s.id ? (
                  <span className="project-confirm">
                    <span className="project-confirm-text">Delete this session?</span>
                    <button
                      className="btn btn-link btn-danger"
                      onClick={() => handleDelete(view.user, s.id)}
                      disabled={deleting === s.id}
                    >
                      {deleting === s.id ? "Deleting…" : "Delete"}
                    </button>
                    <button className="btn btn-link" onClick={() => setConfirming(null)} disabled={deleting === s.id}>
                      Cancel
                    </button>
                  </span>
                ) : (
                  <button className="btn btn-link btn-danger" onClick={() => setConfirming(s.id)}>
                    Delete
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      {view.level === "session" && (
        <>
          <button className="btn btn-link" onClick={() => openUser(view.user)}>
            ← {view.user.login}'s sessions
          </button>
          {detail === null && <p className="projects-empty">Loading…</p>}
          {detail && (
            <>
              <h2>{detail.objective}</h2>
              <p className="project-meta">
                created {fmt(detail.created_at)} · updated {fmt(detail.updated_at)}
              </p>
              {selectedPage ? (
                <>
                  <button className="btn btn-link" onClick={() => setSelectedPage(null)}>
                    ← Back to pages
                  </button>
                  <p className="project-meta">
                    #{selectedPage.seq} {selectedPage.kind} · {selectedPage.action ?? "—"} ·{" "}
                    {fmt(selectedPage.created_at)}
                  </p>
                  <div className="admin-page-preview">
                    <PageRenderer page={selectedPage.payload as Page} submitting={false} onAction={() => {}} />
                  </div>
                </>
              ) : (
                <ul className="admin-pages">
                  {detail.pages.map((p) => (
                    <li key={p.seq} className="admin-page-row">
                      <button className="admin-row-open" onClick={() => setSelectedPage(p)}>
                        <span className="admin-page-seq">#{p.seq}</span>
                        <span className="admin-page-kind">{p.kind}</span>
                        <span className="project-meta">{p.action ?? "—"} · {fmt(p.created_at)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {confirming === detail.id ? (
                <span className="project-confirm">
                  <span className="project-confirm-text">Delete this session and its clones?</span>
                  <button
                    className="btn btn-link btn-danger"
                    onClick={() => handleDelete(view.user, detail.id)}
                    disabled={deleting === detail.id}
                  >
                    {deleting === detail.id ? "Deleting…" : "Delete"}
                  </button>
                  <button
                    className="btn btn-link"
                    onClick={() => setConfirming(null)}
                    disabled={deleting === detail.id}
                  >
                    Cancel
                  </button>
                </span>
              ) : (
                <button className="btn btn-link btn-danger" onClick={() => setConfirming(detail.id)}>
                  Delete session
                </button>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
