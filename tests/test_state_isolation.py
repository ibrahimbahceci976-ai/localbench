"""Verify that pytest isolates SQLite writes away from tracked research/state.db."""
from __future__ import annotations

import os
import pathlib

from rea.state import DB_PATH, State, default_db_path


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