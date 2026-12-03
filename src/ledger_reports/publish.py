"""Optional step: commit and push generated reports to a separate git repository.

Configured with ``publish_repo`` in config.toml. The repository is never part of
this project; it is a checkout the user owns (typically private) that contains
``output_dir``. Nothing here runs unless ``publish_repo`` is set.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


class PublishError(RuntimeError):
    pass


@dataclass(frozen=True)
class PublishResult:
    committed: bool
    pushed: bool
    message: str


def _git(repo: Path, *args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise PublishError("git is not installed or not on PATH.") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise PublishError(f"git {args[0]} failed in {repo}: {detail}")
    return completed.stdout


def publish(repo: Path, label: str) -> PublishResult:
    """Stage everything in ``repo``, commit ``Reports: <label>`` if anything
    changed, and push the current branch.

    The push always runs, so a commit left behind by an earlier failed push goes
    out on the next build. A commit that cannot be pushed stays committed
    locally, and PublishError explains why.
    """
    _git(repo, "add", "-A")
    committed = bool(_git(repo, "status", "--porcelain").strip())
    message = f"Reports: {label}"
    if committed:
        _git(repo, "commit", "-m", message)
    _git(repo, "push", "origin", "HEAD")
    if committed:
        return PublishResult(committed=True, pushed=True, message=f"Committed and pushed: {message}")
    return PublishResult(committed=False, pushed=True, message="No report changes to commit; pushed any pending commits.")
