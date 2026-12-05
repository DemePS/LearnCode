"""Read a cloned repository's own commit history -- the one git operation the instructor actually
needs that seedagent's own `git` tool cannot do here.

seedagent's tools/git.py always runs `git` with `cwd=state.cwd`, and state.cwd is fixed to the
session's workspace root for the whole session (nothing in the installed package ever reassigns it,
see repo_cleanup.py's own note on the same quirk). A clone sits in a *subfolder* of that workspace
(clone_repo's destination), so `git rev-parse --show-toplevel` run from the workspace root is never
inside a repository and every call fails with "The workspace is not inside a git repository" -- which
is exactly what happened the one time this was tried for real. This tool runs `git` with the clone's
own folder as cwd instead, so it actually sees that repository's history.

Deliberately narrow, the same way delete_clone is: `path` must be the folder passed to clone_repo as
its destination (a `.git` entry at its top level, checked the same way delete_clone checks it) -- never
an arbitrary directory -- and only `log` is offered, read-only, hardened the same way seedagent's own
git.py hardens it (no pager, no external diff/signature programs, refs validated against option
injection, max_count clamped).
"""

import os
import re
import subprocess
from pathlib import Path

from seedagent.common import ToolError, resolve, rel_name, truncate
from seedagent.config import GIT, GIT_TIMEOUT_SECONDS

GIT_SAFETY = [
    "-c", "core.fsmonitor=false",
    "-c", "core.pager=cat",
    "-c", "diff.external=",
    "-c", "log.showSignature=false",
    "-c", "color.ui=false",
]
GIT_ENV = {
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_PAGER": "cat",
    "PAGER": "cat",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_EXTERNAL_DIFF": "",
}
GIT_REF = re.compile(r"[A-Za-z0-9._/~^@{}+-]+")  # a commit, branch, tag or range -- no options


def _repo_root(path: str) -> Path:
    if not isinstance(path, str) or not path.strip():
        raise ToolError("Give the folder you cloned the repository into, e.g. 'fastapi'.")
    target = resolve(path.strip())
    if not target.is_dir() or not (target / ".git").exists():
        raise ToolError(
            f"{rel_name(target)} is not a cloned repository (no .git in it). Give the same path you "
            f"passed as clone_repo's destination."
        )
    return target


def tool_repo_log(path: str, max_count: int = 60, ref: str | None = None, paths: list[str] | None = None,
                   stat: bool = False, patch: bool = False) -> str:
    """The commit history of a repository you cloned with clone_repo -- which features were added,
    in what order, and (with stat or patch) which files each commit actually touched."""
    if GIT is None:
        raise ToolError("git is not installed.")
    root = _repo_root(path)
    if ref is not None and (ref.startswith("-") or not GIT_REF.fullmatch(ref)):
        raise ToolError(f"Invalid ref {ref!r}: use a commit, branch, tag or range such as 'HEAD~5' or 'a1b2c3..HEAD'.")
    pathspec = []
    if paths:
        for p in paths:
            resolved = (root / p).resolve()
            if root != resolved and root not in resolved.parents:
                raise ToolError(f"Path {p!r} is outside the cloned repository {rel_name(root)}.")
            pathspec.append(str(resolved))

    max_count = max(1, min(int(max_count), 200))
    args = ["log", f"--max-count={max_count}", "--no-color", "--no-ext-diff", "--no-textconv", "--date=short"]
    if patch or stat:
        args += ["--format=commit %h%nAuthor: %an <%ae>%nDate:   %ad%n%n%w(0,4,4)%B"]
        args += ["--patch"] if patch else []
        args += ["--stat"] if stat else []
    else:
        args += ["--format=%h %ad %an: %s%d"]
    if ref:
        args += [ref]

    env = {k: v for k, v in os.environ.items() if k not in ("GIT_EXTERNAL_DIFF", "GIT_DIR", "GIT_WORK_TREE")}
    env.update(GIT_ENV)
    try:
        proc = subprocess.run(
            [GIT, *GIT_SAFETY, *args, "--", *pathspec], cwd=root, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise ToolError(f"git log timed out after {GIT_TIMEOUT_SECONDS} s; narrow it with paths or max_count.")
    if proc.returncode != 0:
        raise ToolError(f"git log failed: {proc.stderr.strip() or proc.stdout.strip() or proc.returncode}")
    return truncate(proc.stdout) or "(no commits)"


SCHEMA = {
    "name": "repo_log",
    "description": (
        "Read the commit history of a repository you cloned with clone_repo: which features were "
        "added, in what order, and -- with stat=True or patch=True -- which files each commit touched "
        "and what actually changed. If clone_repo only gave you one commit, re-clone with depth=0 "
        "first; a shallow history has nothing to walk. Use this, not plain file reads, to find the "
        "real order a project's architecture came together in, and to tell a genuine feature commit "
        "apart from a fix or revert of something the project got wrong earlier."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {"type": "string",
                     "description": "The folder you cloned into, e.g. 'fastapi' (same path passed to clone_repo)."},
            "max_count": {"type": "integer", "description": "How many commits to list, newest first (default 60, max 200)."},
            "ref": {"type": "string", "description": "A commit, branch, tag or range, e.g. 'HEAD~10..HEAD'. Omit for the whole history."},
            "paths": {"type": "array", "items": {"type": "string"},
                      "description": "Limit to commits touching these files/folders, relative to the repository root."},
            "stat": {"type": "boolean", "description": "Include each commit's changed files and line counts."},
            "patch": {"type": "boolean", "description": "Include each commit's full diff. Use sparingly -- it's verbose."},
        },
        "required": ["path"],
    },
}
