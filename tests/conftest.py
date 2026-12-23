import atexit
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "applications" / "web"))

# Isolate SQLite job/state writes during pytest runs so the real research/state.db stays clean. An inherited
# REA_STATE_DB is honoured (a run may want to look at its own database afterwards), except when it points at the
# project's own file: a test run writes hundreds of job records, and a developer who exports that variable out of
# habit should not lose the research log to it.
_REAL_DB = ROOT / "research" / "state.db"
_env_db = os.environ.get("REA_STATE_DB", "").strip()
if not _env_db or pathlib.Path(_env_db).expanduser().resolve() == _REAL_DB.resolve():
    _tmp_state_dir = tempfile.mkdtemp(prefix="rea_lab_pytest_state_")
    os.environ["REA_STATE_DB"] = str(pathlib.Path(_tmp_state_dir) / "state.db")
    atexit.register(shutil.rmtree, _tmp_state_dir, True)