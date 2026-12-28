"""Snapshot the irreplaceable small state (DB, config, checkpoints, research prompts, library, reports)
into backups/localbench-state-<timestamp>.zip. Large re-creatable trees (sources, toolchains, builds) are excluded."""
import pathlib
import sqlite3
import sys
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.state import default_db_path  # noqa: E402  (ROOT/engine has to be on the path first)

INCLUDE = ["config", "checkpoints", "research", "library", "reports", "baselines", "references/golden",
           "references/emboss-patches", "sources/LOCK.json", "PROJECT_STATUS.md"]


def main():
    out = ROOT / "backups" / f"localbench-state-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    out.parent.mkdir(exist_ok=True)
    snap = ROOT / "backups" / ".state.db.snapshot"
    db = default_db_path()                 # honours REA_STATE_DB; otherwise var/state.db
    if not db.is_file():
        print(f"state DB not found: {db}")
        return 1
    src = sqlite3.connect(db)
    dst = sqlite3.connect(snap)
    src.backup(dst)          # consistent copy even while the app is running
    dst.close()
    src.close()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for inc in INCLUDE:
            p = ROOT / inc
            files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()] if p.exists() else []
            for f in files:
                if f.name.startswith("state.db"):
                    continue
                z.write(f, f.relative_to(ROOT).as_posix())
        z.write(snap, "var/state.db")        # restored to the canonical repo path, wherever it was read from
    # (older archives in backups/ carry the database as research/state.db, the home it had until 23 Dec 2026)
    snap.unlink()
    print(out, round(out.stat().st_size / 1024), "KB")


if __name__ == "__main__":
    sys.exit(main())
