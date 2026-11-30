"""Refuse to run the backtest unless the pre-registration file is committed, unmodified and in history."""

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FILE = "backtest_threshold.toml"


class PreregistrationError(RuntimeError):
    pass


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def check_preregistration(repo: Path = REPO, path: str = FILE) -> dict[str, str]:
    """Return {"head": ..., "config_commit": ...} or raise PreregistrationError."""
    if not (repo / path).exists():
        raise PreregistrationError(f"{path} is absent from the working tree")
    if _git(repo, "ls-files", "--error-unmatch", path).returncode != 0:
        raise PreregistrationError(f"{path} is not tracked by git")
    config_commit = _git(repo, "log", "-1", "--format=%H", "--", path).stdout.strip()
    if not config_commit:
        raise PreregistrationError(f"{path} has never been committed (absent from history)")
    if _git(repo, "diff", "--quiet", "HEAD", "--", path).returncode != 0:
        raise PreregistrationError(f"{path} differs from HEAD (modified or staged but uncommitted)")
    dirty = _git(repo, "status", "--porcelain", "--", "src", "tests").stdout.strip()
    if dirty:
        raise PreregistrationError(f"code has uncommitted changes, so results could not be traced to a commit:\n{dirty}")
    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    return {"head": head, "config_commit": config_commit}
