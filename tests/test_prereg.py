import subprocess

import pytest

from pitcritic.prereg import FILE, PreregistrationError, check_preregistration


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(k, v)
    git(tmp_path, "init", "-q")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "x.py").write_text("x = 1\n")
    git(tmp_path, "add", "src")
    git(tmp_path, "commit", "-q", "-m", "code")
    return tmp_path


def commit_config(repo):
    (repo / FILE).write_text("a = 1\n")
    git(repo, "add", FILE)
    git(repo, "commit", "-q", "-m", "config")


def test_committed_unmodified_config_passes(repo):
    commit_config(repo)
    info = check_preregistration(repo)
    assert len(info["head"]) == 40 and len(info["config_commit"]) == 40


def test_absent_file_refuses(repo):
    with pytest.raises(PreregistrationError, match="absent from the working tree"):
        check_preregistration(repo)


def test_untracked_file_refuses(repo):
    (repo / FILE).write_text("a = 1\n")
    with pytest.raises(PreregistrationError, match="not tracked"):
        check_preregistration(repo)


def test_staged_but_never_committed_refuses(repo):
    (repo / FILE).write_text("a = 1\n")
    git(repo, "add", FILE)
    with pytest.raises(PreregistrationError, match="never been committed"):
        check_preregistration(repo)


def test_modified_after_commit_refuses(repo):
    commit_config(repo)
    (repo / FILE).write_text("a = 2\n")
    with pytest.raises(PreregistrationError, match="differs from HEAD"):
        check_preregistration(repo)


def test_staged_modification_refuses(repo):
    commit_config(repo)
    (repo / FILE).write_text("a = 2\n")
    git(repo, "add", FILE)
    with pytest.raises(PreregistrationError, match="differs from HEAD"):
        check_preregistration(repo)


def test_deleted_file_refuses(repo):
    commit_config(repo)
    (repo / FILE).unlink()
    with pytest.raises(PreregistrationError, match="absent from the working tree"):
        check_preregistration(repo)


def test_uncommitted_code_refuses(repo):
    commit_config(repo)
    (repo / "src" / "x.py").write_text("x = 2\n")
    with pytest.raises(PreregistrationError, match="uncommitted changes"):
        check_preregistration(repo)
