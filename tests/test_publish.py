from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ledger_reports.cli import app
from ledger_reports.config import ConfigError, load_config
from ledger_reports.publish import PublishError, publish

ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def _make_remote_and_clone(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    clone = tmp_path / "site"
    subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True, capture_output=True)
    _git(clone, "config", "user.name", "Test")
    _git(clone, "config", "user.email", "test@example.com")
    _git(clone, "checkout", "-q", "-b", "main")
    (clone / "README.md").write_text("site\n", encoding="utf-8")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "init")
    _git(clone, "push", "-q", "-u", "origin", "main")
    return remote, clone


def _config(tmp_path: Path, clone: Path | None, output: Path) -> Path:
    text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    text = text.replace('output_dir = "output"', f'output_dir = "{output}"')
    text = text.replace(
        'journal = "tests/fixtures/journal.ledger"',
        f'journal = "{ROOT / "tests/fixtures/journal.ledger"}"',
    )
    text = text.replace(
        'price_db = "tests/fixtures/prices.ledger"',
        f'price_db = "{ROOT / "tests/fixtures/prices.ledger"}"',
    )
    if clone is not None:
        text = f'publish_repo = "{clone}"\n' + text
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_publish_commits_and_pushes_then_is_a_noop(tmp_path: Path):
    remote, clone = _make_remote_and_clone(tmp_path)
    (clone / "site").mkdir()
    (clone / "site" / "index.html").write_text("<p>hi</p>", encoding="utf-8")
    result = publish(clone, "November 2026")
    assert result.committed and result.pushed
    assert _git(clone, "log", "-1", "--format=%s").strip() == "Reports: November 2026"
    assert _git(remote, "log", "-1", "--format=%s", "main").strip() == "Reports: November 2026"
    again = publish(clone, "November 2026")
    assert not again.committed and again.pushed
    assert _git(clone, "rev-list", "--count", "HEAD").strip() == "2"


def test_publish_reports_a_failed_push(tmp_path: Path):
    remote, clone = _make_remote_and_clone(tmp_path)
    (clone / "new.txt").write_text("x", encoding="utf-8")
    _git(clone, "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    with pytest.raises(PublishError):
        publish(clone, "December 2026")
    # The commit is kept locally so nothing is lost.
    assert _git(clone, "log", "-1", "--format=%s").strip() == "Reports: December 2026"


def test_run_publishes_when_configured(tmp_path: Path):
    remote, clone = _make_remote_and_clone(tmp_path)
    config = _config(tmp_path, clone, clone / "site")
    result = runner.invoke(app, ["run", "2026/11", "--config", str(config)])
    assert result.exit_code == 0, result.output
    assert "Committed and pushed: Reports: November 2026" in result.output
    assert (clone / "site" / "FY2026" / "November" / "dashboard.html").is_file()
    assert _git(remote, "log", "-1", "--format=%s", "main").strip() == "Reports: November 2026"
    tree = _git(remote, "ls-tree", "-r", "--name-only", "main")
    assert "site/index.html" in tree


def test_no_publish_flag_and_default_config_do_not_touch_git(tmp_path: Path):
    remote, clone = _make_remote_and_clone(tmp_path)
    config = _config(tmp_path, clone, clone / "site")
    result = runner.invoke(app, ["run", "2026/11", "--config", str(config), "--no-publish"])
    assert result.exit_code == 0, result.output
    assert "pushed" not in result.output
    assert _git(clone, "rev-list", "--count", "HEAD").strip() == "1"

    plain = _config(tmp_path, None, tmp_path / "out")
    result = runner.invoke(app, ["run", "2026/11", "--config", str(plain)])
    assert result.exit_code == 0, result.output
    assert "pushed" not in result.output


def test_publish_repo_must_be_a_checkout_containing_output(tmp_path: Path):
    not_git = tmp_path / "plain"
    not_git.mkdir()
    config = _config(tmp_path, not_git, not_git / "site")
    with pytest.raises(ConfigError, match="git checkout"):
        load_config(config)
    _, clone = _make_remote_and_clone(tmp_path)
    config = _config(tmp_path, clone, tmp_path / "elsewhere")
    with pytest.raises(ConfigError, match="inside publish_repo"):
        load_config(config)
