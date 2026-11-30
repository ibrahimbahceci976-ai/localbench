"""Snapshot the irreplaceable small state (DB, config, checkpoints, research prompts, library, reports)
into backups/rea-state-<timestamp>.zip. Large re-creatable trees (sources, toolchains, builds) are excluded."""
import pathlib
import sqlite3
import sys
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
INCLUDE = ["config", "checkpoints", "research", "library", "reports", "baselines", "references/golden",
           "references/emboss-patches", "sources/LOCK.json", "PROJECT_STATUS.md"]


def main():
    out = ROOT / "backups" / f"rea-state-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    out.parent.mkdir(exist_ok=True)
    snap = ROOT / "backups" / ".state.db.snapshot"
    src = sqlite3.connect(ROOT / "research" / "state.db")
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
        z.write(snap, "research/state.db")
    snap.unlink()
    print(out, round(out.stat().st_size / 1024), "KB")


if __name__ == "__main__":
    sys.exit(main())
