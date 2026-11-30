"""Source Manager: register archives / git checkouts, index files, discover dependencies, lock versions.

Each registered source gets sources/<name>/SOURCE.json (written once per version) holding the
origin URL, version or commit, archive SHA256, a file index summary and discovered dependencies.
`lock` (sources/LOCK.json) pins name -> version/sha256 so future sessions rebuild the same thing.
"""
from __future__ import annotations

import collections
import pathlib
import re
import subprocess
from typing import Optional

from .fsutil import ROOT, atomic_write_json, now_iso, read_json, rel, sha256_file
from .state import State

LOCK = ROOT / "sources" / "LOCK.json"
_INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)


def index_tree(root: pathlib.Path, max_files: int = 200000) -> dict:
    exts = collections.Counter()
    total = 0
    n = 0
    for p in root.rglob("*"):
        if p.is_file():
            n += 1
            total += p.stat().st_size
            exts[p.suffix.lower() or "<none>"] += 1
            if n >= max_files:
                break
    return {"files": n, "bytes": total, "by_extension": dict(exts.most_common(25))}


def c_dependencies(files: list[pathlib.Path], project_headers: set[str]) -> dict:
    """System vs project headers included by the given C files (dependency discovery)."""
    system, project = collections.Counter(), collections.Counter()
    for f in files:
        try:
            txt = f.read_text(encoding="latin-1")
        except OSError:
            continue
        for inc in _INCLUDE.findall(txt):
            (project if pathlib.Path(inc).name in project_headers else system)[inc] += 1
    return {"system_headers": sorted(system), "project_headers": len(project)}


class Sources:
    def __init__(self, state: Optional[State] = None):
        self.state = state or State()

    def register_archive(self, name: str, archive: pathlib.Path, extracted: pathlib.Path, *, version: str,
                         url: str, license: str = "", note: str = "") -> dict:
        meta_path = ROOT / "sources" / name / f"SOURCE-{version}.json"
        existing = read_json(meta_path)
        digest = sha256_file(archive)
        if existing and existing["archive_sha256"] != digest:
            raise RuntimeError(f"{name} {version}: archive checksum changed ({existing['archive_sha256']} -> {digest})")
        headers = {p.name for p in extracted.rglob("*.h")}
        cfiles = list(extracted.rglob("*.c"))
        meta = existing or {
            "name": name, "version": version, "kind": "archive", "url": url, "license": license,
            "archive": rel(archive), "archive_sha256": digest, "extracted": rel(extracted),
            "registered": now_iso(), "index": index_tree(extracted),
            "dependencies": c_dependencies(cfiles, headers), "note": note,
        }
        if not existing:
            atomic_write_json(meta_path, meta)
        self.state.add_artifact(name, "source_archive", archive, immutable=True, note=url)
        self.lock(name, version=version, sha256=digest, url=url)
        self.state.log("source", f"registered {name} {version}", tool=name, sha256=digest)
        return meta

    def register_git(self, name: str, url: str, checkout: pathlib.Path) -> dict:
        commit = subprocess.run(["git", "-C", str(checkout), "rev-parse", "HEAD"], capture_output=True,
                                text=True, check=True).stdout.strip()
        meta = {"name": name, "kind": "git", "url": url, "commit": commit, "checkout": rel(checkout),
                "registered": now_iso(), "index": index_tree(checkout)}
        atomic_write_json(ROOT / "sources" / name / f"SOURCE-{commit[:12]}.json", meta)
        self.lock(name, version=commit, sha256=None, url=url)
        return meta

    def lock(self, name: str, **pin) -> None:
        lock = read_json(LOCK, {})
        lock[name] = {**pin, "locked": now_iso()}
        atomic_write_json(LOCK, lock)

    def locked(self) -> dict:
        return read_json(LOCK, {})
