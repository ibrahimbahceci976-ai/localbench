import atexit
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "applications" / "web"))

# Isolate SQLite job/state writes during pytest runs so tracked research/state.db stays clean.
if not os.environ.get("REA_STATE_DB"):
    _tmp_state_dir = tempfile.mkdtemp(prefix="rea_lab_pytest_state_")
    os.environ["REA_STATE_DB"] = str(pathlib.Path(_tmp_state_dir) / "state.db")
    atexit.register(shutil.rmtree, _tmp_state_dir, True)