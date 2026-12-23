"""Verify that pytest isolates SQLite writes away from the project's own research/state.db."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

from rea.state import DB_PATH, State, default_db_path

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


def test_an_inherited_env_var_pointing_at_the_real_db_is_overridden():
    """Someone who exports REA_STATE_DB=research/state.db must not have a test run write into it.

    conftest.py decides this at import time, so the only honest check is a second pytest run in a child process.
    """
    env = dict(os.environ, REA_STATE_DB=str(DB_PATH))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "tests/test_state_isolation.py::test_pytest_uses_isolated_state_db_not_tracked_repo_file"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]