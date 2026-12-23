"""Research state database (SQLite). One file: var/state.db.

Tables
  tools        researched / integrated tools and their status
  artifacts    every preserved file (source snapshot, baseline, golden output, patch, report) + sha256
  api_calls    every Abliteration request: tokens, estimated and provider-reported cost, paths to prompt/response
  budgets      per-tool spending limits (USD)
  jobs         application-engine job history (runtime, peak memory, exit status)
  events       append-only log of decisions, findings and failures
  checkpoints  named resumable checkpoints
"""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterable, Optional

from .fsutil import ROOT, now_iso, rel, sha256_file

# The database lives under var/, a path git has never tracked. It used to live at research/state.db, which git
# still tracks on older branches; because the file is listed in .gitignore here, `git checkout` of such a branch
# silently overwrites it and coming back deletes it ("Silently overwrite ignored files when switching branches.
# This is the default behavior." - git-checkout, --overwrite-ignore). An ignored file under a path that was never
# tracked anywhere is not touched by a branch switch, so the research log survives one.
DB_PATH = ROOT / "var" / "state.db"
LEGACY_DB_PATH = ROOT / "research" / "state.db"

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS tools(
  name TEXT PRIMARY KEY, suite TEXT, version TEXT, status TEXT NOT NULL DEFAULT 'planned',
  backend TEXT, independent_impl TEXT DEFAULT 'none', notes TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS artifacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, kind TEXT NOT NULL, path TEXT NOT NULL,
  sha256 TEXT, immutable INTEGER DEFAULT 0, note TEXT, created TEXT, UNIQUE(tool, kind, path));
CREATE TABLE IF NOT EXISTS budgets(tool TEXT PRIMARY KEY, limit_usd REAL NOT NULL, approved INTEGER DEFAULT 0,
  approved_by TEXT, approved_at TEXT);
CREATE TABLE IF NOT EXISTS api_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, ts TEXT, model TEXT, status TEXT,
  prompt_tokens INTEGER, completion_tokens INTEGER, est_cost_usd REAL, reported_cost_usd REAL,
  request_path TEXT, response_path TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, tool TEXT, mode TEXT, backend TEXT, params TEXT, status TEXT, created TEXT,
  started TEXT, finished TEXT, runtime_s REAL, peak_mem_mb REAL, input_bytes INTEGER, exit_code INTEGER,
  out_dir TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, tool TEXT, kind TEXT, message TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS checkpoints(name TEXT PRIMARY KEY, ts TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS inventory(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, sequence TEXT NOT NULL,
  length INTEGER NOT NULL, circular INTEGER DEFAULT 0, source TEXT DEFAULT '',
  tags TEXT DEFAULT '[]', notes TEXT DEFAULT '', sha256 TEXT NOT NULL,
  job_id TEXT DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
"""

_lock = threading.RLock()


def default_db_path() -> pathlib.Path:
    env = os.environ.get("REA_STATE_DB", "").strip()
    return pathlib.Path(env) if env else DB_PATH


def adopt_legacy_db(new: pathlib.Path, legacy: pathlib.Path, timeout: float = 5.0) -> bool:
    """One-time atomic copy of an older research/state.db to the new home. Returns True if it copied something.

    Copies through SQLite's backup API into a sibling temporary file, closes both handles, and publishes `new`
    via os.replace(). If the legacy file is corrupt, exclusively locked past `timeout`, or backup fails mid-copy,
    the temporary file is removed and `new` is never left half-written or empty (so the next start retries).
    The legacy file is left in place because older branches still track it.
    """
    if new.exists() or not legacy.is_file():
        return False
    new.parent.mkdir(parents=True, exist_ok=True)
    tmp = new.parent / f".{new.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    src = None
    dst = None
    try:
        src = sqlite3.connect(legacy, timeout=timeout)
        # Probe schema first: verifies SQLite validity AND honors busy timeout (backup() retries SQLITE_BUSY forever).
        src.execute("SELECT name FROM sqlite_master LIMIT 1").fetchall()
        dst = sqlite3.connect(tmp, timeout=timeout)
        src.backup(dst)
        dst.close()
        dst = None
        src.close()
        src = None
        os.replace(tmp, new)
        return True
    except BaseException:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()
        tmp.unlink(missing_ok=True)
        raise


class State:
    def __init__(self, path=None):
        self.path = pathlib.Path(path) if path is not None else default_db_path()
        if path is None and self.path == DB_PATH:
            adopt_legacy_db(DB_PATH, LEGACY_DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        with _lock:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()

    # ---- tools
    def upsert_tool(self, name: str, **fields: Any) -> None:
        fields["updated"] = now_iso()
        with self.conn() as c:
            c.execute("INSERT OR IGNORE INTO tools(name) VALUES (?)", (name,))
            for k, v in fields.items():
                c.execute(f"UPDATE tools SET {k}=? WHERE name=?", (v, name))

    def tools(self) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM tools ORDER BY name")]

    # ---- artifacts
    def add_artifact(self, tool: Optional[str], kind: str, path, immutable: bool = False, note: str = "") -> str:
        digest = sha256_file(path)
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO artifacts(tool,kind,path,sha256,immutable,note,created)"
                      " VALUES (?,?,?,?,?,?,?)", (tool, kind, rel(path), digest, int(immutable), note, now_iso()))
        return digest

    def artifacts(self, tool: Optional[str] = None) -> list[dict]:
        with self.conn() as c:
            q = "SELECT * FROM artifacts" + (" WHERE tool=?" if tool else "") + " ORDER BY id"
            return [dict(r) for r in c.execute(q, (tool,) if tool else ())]

    def artifact_by_id(self, artifact_id: int) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM artifacts WHERE id=?", (int(artifact_id),)).fetchone()
            return dict(r) if r else None

    # ---- events
    def log(self, kind: str, message: str, tool: Optional[str] = None, **data: Any) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO events(ts,tool,kind,message,data) VALUES (?,?,?,?,?)",
                      (now_iso(), tool, kind, message, json.dumps(data, default=str) if data else None))

    def events(self, limit: int = 50) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))]

    # ---- budgets / api calls
    def set_budget(self, tool: str, limit_usd: float) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO budgets(tool,limit_usd) VALUES (?,?) ON CONFLICT(tool) DO UPDATE SET limit_usd="
                      "MIN(limit_usd, excluded.limit_usd)", (tool, limit_usd))  # never silently increases

    def approve_budget(self, tool: str, by: str) -> None:
        with self.conn() as c:
            c.execute("UPDATE budgets SET approved=1, approved_by=?, approved_at=? WHERE tool=?", (by, now_iso(), tool))

    def budget(self, tool: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM budgets WHERE tool=?", (tool,)).fetchone()
            return dict(r) if r else None

    def spent(self, tool: str) -> float:
        """Spend counted conservatively: max(reported, estimated) per call, including failed calls."""
        with self.conn() as c:
            r = c.execute("SELECT COALESCE(SUM(MAX(COALESCE(reported_cost_usd,0), COALESCE(est_cost_usd,0))),0) "
                          "FROM api_calls WHERE tool=? AND status!='not_sent'", (tool,)).fetchone()
            return float(r[0])

    def record_call(self, **f: Any) -> int:
        f.setdefault("ts", now_iso())
        keys = ",".join(f)
        with self.conn() as c:
            cur = c.execute(f"INSERT INTO api_calls({keys}) VALUES ({','.join('?' * len(f))})", tuple(f.values()))
            return cur.lastrowid

    def api_calls(self, tool: Optional[str] = None) -> list[dict]:
        with self.conn() as c:
            q = "SELECT * FROM api_calls" + (" WHERE tool=?" if tool else "") + " ORDER BY id"
            return [dict(r) for r in c.execute(q, (tool,) if tool else ())]

    # ---- jobs
    def save_job(self, job: dict) -> None:
        cols = ["id", "tool", "mode", "backend", "params", "status", "created", "started", "finished", "runtime_s",
                "peak_mem_mb", "input_bytes", "exit_code", "out_dir", "error"]
        vals = [json.dumps(job[k]) if k == "params" else job.get(k) for k in cols]
        with self.conn() as c:
            c.execute(f"INSERT OR REPLACE INTO jobs({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)

    def jobs(self, limit: int = 100) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY created DESC LIMIT ?", (limit,))]

    def job_by_id(self, job_id: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(r) if r else None

    # ---- inventory (saved plasmids, primers, DNA/protein records)
    def save_inventory_item(self, item: dict) -> dict:
        cols = ["id", "name", "kind", "sequence", "length", "circular", "source",
                "tags", "notes", "sha256", "job_id", "created", "updated"]
        vals = [json.dumps(item[k], ensure_ascii=False) if k == "tags" else item.get(k) for k in cols]
        with self.conn() as c:
            c.execute(f"INSERT OR REPLACE INTO inventory({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        return item

    def list_inventory(self, kind: Optional[str] = None, limit: int = 500) -> list[dict]:
        with self.conn() as c:
            if kind:
                rows = c.execute("SELECT * FROM inventory WHERE kind=? ORDER BY updated DESC LIMIT ?",
                                 (kind, limit)).fetchall()
            else:
                rows = c.execute("SELECT * FROM inventory ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def get_inventory_item(self, item_id: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM inventory WHERE id=?", (item_id,)).fetchone()
            return dict(r) if r else None

    def delete_inventory_item(self, item_id: str) -> bool:
        with self.conn() as c:
            cur = c.execute("DELETE FROM inventory WHERE id=?", (item_id,))
            return cur.rowcount > 0

    # ---- checkpoints
    def checkpoint(self, name: str, data: Optional[dict] = None) -> Optional[dict]:
        with self.conn() as c:
            if data is not None:
                c.execute("INSERT OR REPLACE INTO checkpoints(name,ts,data) VALUES (?,?,?)",
                          (name, now_iso(), json.dumps(data, default=str)))
                return data
            r = c.execute("SELECT data FROM checkpoints WHERE name=?", (name,)).fetchone()
            return json.loads(r[0]) if r else None

    def all_checkpoints(self) -> Iterable[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT name, ts FROM checkpoints ORDER BY ts")]
