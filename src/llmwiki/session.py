"""Session management — bridge conversations so context persists.

Design:
- ``sessions/latest.md`` is the active session file (always exists when a session is open)
- ``sessions/archive/YYYY-MM-DD-HHMMSS.md`` holds completed sessions
- On ``start``: create (or return existing) ``sessions/latest.md``
- On ``end``: archive latest → timestamped file, write summary, consolidate observations
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path  # noqa: TC003 — used at runtime

import frontmatter

# ── Data types ──────────────────────────────────────────────


@dataclass
class SessionInfo:
    """Snapshot of a session's metadata."""

    path: Path
    title: str
    started: str
    status: str  # "active" or "archived"
    summary: str = ""
    observations: list[str] = field(default_factory=list)


# ── Helpers ─────────────────────────────────────────────────


def _sessions_dir(kb_path: Path) -> Path:
    return kb_path / "sessions"


def _archive_dir(kb_path: Path) -> Path:
    d = _sessions_dir(kb_path) / "archive"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _latest_path(kb_path: Path) -> Path:
    return _sessions_dir(kb_path) / "latest.md"


def _now_stamp() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%d-%H%M%S-%f")


def _now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


# ── Core operations ─────────────────────────────────────────


def start_session(kb_path: Path) -> SessionInfo:
    """Start a new session or return the existing active session.

    Creates ``sessions/latest.md`` with appropriate frontmatter.
    If a session is already active, returns it without modification.
    """
    latest = _latest_path(kb_path)

    if latest.exists():
        # Session already active — return its info
        return read_session(latest)

    # Create new session file
    started = _now_iso()
    title = f"Session {_now_stamp()}"
    meta: dict[str, object] = {
        "title": title,
        "type": "session",
        "status": "active",
        "started": started,
        "observations": [],
    }
    content = f"# {title}\n\nSession started at {started}.\n\n## Observations\n"

    latest.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(content, **meta)
    latest.write_text(frontmatter.dumps(post))

    return SessionInfo(
        path=latest,
        title=title,
        started=started,
        status="active",
    )


def end_session(kb_path: Path, summary: str = "") -> SessionInfo:
    """End the active session: archive it and write a summary.

    Moves ``sessions/latest.md`` → ``sessions/archive/<timestamp>.md``,
    updates its frontmatter with ``ended``, ``status: archived``, and ``summary``.

    Raises FileNotFoundError if no active session.
    """
    latest = _latest_path(kb_path)
    if not latest.exists():
        msg = "No active session to end"
        raise FileNotFoundError(msg)

    post = frontmatter.load(str(latest))
    ended = _now_iso()
    post.metadata["ended"] = ended
    post.metadata["status"] = "archived"
    post.metadata["summary"] = summary

    # Append summary to body if provided
    if summary:
        post.content += f"\n\n## Summary\n\n{summary}\n"

    # Write updated content back before archiving
    latest.write_text(frontmatter.dumps(post))

    # Archive
    archive_dir = _archive_dir(kb_path)
    archive_name = f"{_now_stamp()}.md"
    archive_path = archive_dir / archive_name
    shutil.move(str(latest), str(archive_path))

    return SessionInfo(
        path=archive_path,
        title=str(post.metadata.get("title", "")),
        started=str(post.metadata.get("started", "")),
        status="archived",
        summary=summary,
        observations=list(post.metadata.get("observations", [])),
    )


def get_latest(kb_path: Path) -> SessionInfo | None:
    """Read the current active session, or None if no session is active."""
    latest = _latest_path(kb_path)
    if not latest.exists():
        return None
    return read_session(latest)


def read_session(session_path: Path) -> SessionInfo:
    """Read session metadata from any session file (active or archived)."""
    post = frontmatter.load(str(session_path))
    return SessionInfo(
        path=session_path,
        title=str(post.metadata.get("title", "")),
        started=str(post.metadata.get("started", "")),
        status=str(post.metadata.get("status", "unknown")),
        summary=str(post.metadata.get("summary", "")),
        observations=list(post.metadata.get("observations", [])),
    )


def add_observation(kb_path: Path, observation: str) -> SessionInfo:
    """Append an observation to the active session.

    Adds to both frontmatter ``observations`` list and the body text.
    Raises FileNotFoundError if no active session.
    """
    latest = _latest_path(kb_path)
    if not latest.exists():
        msg = "No active session — start one first"
        raise FileNotFoundError(msg)

    post = frontmatter.load(str(latest))
    obs_list: list[str] = list(post.metadata.get("observations", []))
    obs_list.append(observation)
    post.metadata["observations"] = obs_list

    # Append to body
    post.content += f"\n- {observation}"
    latest.write_text(frontmatter.dumps(post))

    return read_session(latest)


def list_archived(kb_path: Path) -> list[SessionInfo]:
    """List all archived sessions, most recent first."""
    archive_dir = _archive_dir(kb_path)
    sessions: list[SessionInfo] = []
    for md_file in sorted(archive_dir.glob("*.md"), reverse=True):
        sessions.append(read_session(md_file))
    return sessions


def consolidate_session(kb_path: Path, session_info: SessionInfo) -> Path | None:
    """Consolidate session observations into an episodic wiki page.

    Creates ``wiki/sources/session-<timestamp>.md`` summarizing the session.
    Returns the created page path, or None if no observations to consolidate.
    """
    if not session_info.observations:
        return None

    from llmwiki.wiki import write_page

    # Build episodic page from observations
    timestamp = session_info.started.replace(" ", "-").replace(":", "")
    page_name = f"session-{timestamp}"
    page_path = kb_path / "wiki" / "sources" / f"{page_name}.md"

    obs_text = "\n".join(f"- {obs}" for obs in session_info.observations)
    summary_section = f"\n\n## Summary\n\n{session_info.summary}" if session_info.summary else ""
    content = f"# {session_info.title}\n\nEpisodic summary consolidated from session.\n\n## Observations\n\n{obs_text}{summary_section}\n"

    metadata: dict[str, object] = {
        "title": session_info.title,
        "type": "source",
        "tags": ["session", "episodic"],
        "confidence": 0.6,
        "sources": [str(session_info.path.name)],
    }

    write_page(page_path, content, metadata)

    # Auto-embed the consolidated page (best-effort)
    try:
        from llmwiki.vectorize import embed_page

        embed_page(page_path, kb_path)
    except Exception:  # noqa: S110 — embedding is best-effort
        pass

    return page_path


def checkpoint_session(kb_path: Path, note: str = "") -> SessionInfo:
    """Save a mid-conversation checkpoint without ending the session.

    Copies the current session state to
    ``sessions/archive/<timestamp>.md`` (marked ``checkpoint``) while
    keeping ``sessions/latest.md`` active.  This lets the agent persist
    context continuously instead of relying on a single end-of-session
    flush.

    Returns the updated active session info.
    """
    latest = _latest_path(kb_path)
    if not latest.exists():
        msg = "No active session to checkpoint"
        raise FileNotFoundError(msg)

    post = frontmatter.load(str(latest))

    # Record the checkpoint note as an observation if provided
    if note:
        obs_list: list[str] = list(post.metadata.get("observations", []))
        obs_list.append(f"[checkpoint] {note}")
        post.metadata["observations"] = obs_list
        post.content += f"\n- **[checkpoint]** {note}"
        latest.write_text(frontmatter.dumps(post))

    # Write a snapshot to archive (non-destructive)
    archive_dir = _archive_dir(kb_path)
    archive_name = f"{_now_stamp()}.md"
    archive_path = archive_dir / archive_name

    checkpoint_post = frontmatter.Post(post.content, **dict(post.metadata))
    checkpoint_post.metadata["status"] = "checkpoint"
    checkpoint_post.metadata["checkpoint_at"] = _now_iso()
    archive_path.write_text(frontmatter.dumps(checkpoint_post))

    return read_session(latest)
