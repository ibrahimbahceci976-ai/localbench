"""Verify that pytest isolates SQLite writes away from the project's own var/state.db.

Since 23 December 2026 the database lives under var/, not research/: research/state.db is tracked on older
branches, so a branch switch silently overwrote it and coming back deleted it. The second half of this file
checks the one-time adoption of such an older file.
"""
from __future__ import annotations

import os
import pathlib
import sqlite3
import subprocess
import sys

import pytest

from localbench.state import DB_PATH, LEGACY_DB_PATH, State, adopt_legacy_db, default_db_path

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_pytest_uses_isolated_state_db_not_tracked_repo_file():
    env_path = os.environ.get("REA_STATE_DB", "")
    assert env_path, "conftest.py must set REA_STATE_DB for test runs"
    resolved = default_db_path().resolve()
    assert resolved == pathlib.Path(env_path).resolve()
    assert resolved != DB_PATH.resolve()
    st = State()
    assert st.path.resolve() == resolved


def test_explicit_path_overrides_env(tmp_path, monkeypatch):
    monkeypatch.setenv("REA_STATE_DB", str(tmp_path / "env.db"))
    custom = tmp_path / "explicit.db"
    st = State(custom)
    assert st.path.resolve() == custom.resolve()
    st.log("test", "isolated write")
    assert len(st.events()) == 1
    assert not (tmp_path / "env.db").exists()


@pytest.mark.parametrize("home", ["new", "legacy"])
def test_an_inherited_env_var_pointing_at_the_real_db_is_overridden(home):
    """Someone who exports REA_STATE_DB=var/state.db (or the old research/state.db) must not be written into.

    conftest.py decides this at import time, so the only honest check is a second pytest run in a child process.
    """
    env = dict(os.environ, REA_STATE_DB=str(DB_PATH if home == "new" else LEGACY_DB_PATH))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "tests/test_state_isolation.py::test_pytest_uses_isolated_state_db_not_tracked_repo_file"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


# --- the move away from research/state.db ---------------------------------------------------------------------

def test_the_database_lives_under_a_path_git_never_tracked():
    assert DB_PATH.parent.name == "var" and DB_PATH.name == "state.db"
    assert LEGACY_DB_PATH.parent.name == "research"
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "var/state.db"],
                             cwd=ROOT, capture_output=True, text=True)
    assert tracked.returncode != 0, "var/state.db must not be tracked by git"
    ignored = subprocess.run(["git", "check-ignore", "-q", "var/state.db"], cwd=ROOT)
    assert ignored.returncode == 0, "var/ must be in .gitignore"


def _legacy_db(path: pathlib.Path, note: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    st = State(path)
    st.log("legacy", note)


def test_an_older_research_db_is_adopted_once_and_left_in_place(tmp_path):
    legacy, new = tmp_path / "research" / "state.db", tmp_path / "var" / "state.db"
    _legacy_db(legacy, "written before the move")

    assert adopt_legacy_db(new, legacy) is True
    assert new.is_file() and legacy.is_file(), "the old file is copied, not moved"
    assert [e["message"] for e in State(new).events()] == ["written before the move"]

    # Second call: the new database already exists, so nothing is copied over the newer rows.
    State(new).log("test", "written after the move")
    assert adopt_legacy_db(new, legacy) is False
    assert len(State(new).events()) == 2


def test_nothing_happens_when_there_is_no_older_database(tmp_path):
    new = tmp_path / "var" / "state.db"
    assert adopt_legacy_db(new, tmp_path / "research" / "state.db") is False
    assert not new.exists(), "an absent legacy file must not create an empty new one"
    assert adopt_legacy_db(new, tmp_path / "research") is False, "a directory is not a database"


def test_a_fresh_state_at_the_default_path_adopts_the_legacy_file(tmp_path, monkeypatch):
    """State() must do the adoption itself -- the user never calls adopt_legacy_db by hand."""
    legacy, new = tmp_path / "research" / "state.db", tmp_path / "var" / "state.db"
    _legacy_db(legacy, "older row")
    monkeypatch.delenv("REA_STATE_DB", raising=False)
    monkeypatch.setattr("localbench.state.DB_PATH", new)
    monkeypatch.setattr("localbench.state.LEGACY_DB_PATH", legacy)

    assert [e["message"] for e in State().events()] == ["older row"]


def test_an_unreadable_legacy_file_leaves_no_target_or_temp_file(tmp_path):
    legacy, new = tmp_path / "research" / "state.db", tmp_path / "var" / "state.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"this is not a SQLite file")
    with pytest.raises(sqlite3.DatabaseError):
        adopt_legacy_db(new, legacy)
    assert not new.exists(), "a failed adoption must never leave an empty target file behind"
    assert list(new.parent.glob("*.tmp.*")) == []


def test_an_interrupted_backup_leaves_target_absent_so_the_next_start_retries(tmp_path, monkeypatch):
    legacy, new = tmp_path / "research" / "state.db", tmp_path / "var" / "state.db"
    _legacy_db(legacy, "must survive interrupted first copy")

    real_connect = sqlite3.connect

    class _FailingBackupConn:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, *a, **k):
            return self._inner.execute(*a, **k)

        def backup(self, target, *a, **k):
            # Write partial content to the temp file, then fail mid-copy (simulating disk full / crash).
            target.execute("CREATE TABLE partial(x INT)")
            target.commit()
            raise sqlite3.OperationalError("simulated disk full during backup")

        def close(self):
            return self._inner.close()

    def fake_connect(path, *a, **k):
        conn = real_connect(path, *a, **k)
        return _FailingBackupConn(conn) if pathlib.Path(path) == legacy else conn

    monkeypatch.setattr("localbench.state.sqlite3.connect", fake_connect)
    with pytest.raises(sqlite3.OperationalError, match="simulated disk full"):
        adopt_legacy_db(new, legacy)
    assert not new.exists(), "partial copy must never be published as var/state.db"
    assert list(new.parent.glob("*.tmp.*")) == []

    # Next start with normal sqlite3.connect must retry and preserve all legacy rows.
    monkeypatch.setattr("localbench.state.sqlite3.connect", real_connect)
    assert adopt_legacy_db(new, legacy) is True
    assert [e["message"] for e in State(new).events()] == ["must survive interrupted first copy"]


def test_an_exclusively_locked_legacy_file_times_out_cleanly_without_leaving_target(tmp_path):
    legacy, new = tmp_path / "research" / "state.db", tmp_path / "var" / "state.db"
    _legacy_db(legacy, "locked row")
    locker = sqlite3.connect(legacy, isolation_level=None)
    try:
        locker.execute("PRAGMA locking_mode = EXCLUSIVE")
        locker.execute("BEGIN EXCLUSIVE")
        locker.execute("INSERT INTO events(ts, tool, kind, message, data) VALUES ('t','x','k','m','{}')")
        with pytest.raises(sqlite3.OperationalError):
            adopt_legacy_db(new, legacy, timeout=0.2)
        assert not new.exists()
        assert list(new.parent.glob("*.tmp.*")) == []
    finally:
        locker.execute("ROLLBACK")
        locker.close()