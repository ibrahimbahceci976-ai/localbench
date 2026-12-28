"""File helpers: atomic writes, checksums, immutable baseline protection."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import pathlib
import stat
import tempfile
from typing import Any, Union

PathLike = Union[str, os.PathLike]

ROOT = pathlib.Path(__file__).resolve().parents[2]  # LocalBench/


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: PathLike, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _replace(src: str, dst: pathlib.Path, attempts: int = 50, delay: float = 0.02) -> None:
    """os.replace with a short retry: on Windows it fails with PermissionError (WinError 5/32) while another thread
    or process has the target open for reading (e.g. a UI poll reading job.json), which marked finished jobs as
    failed (found 2026-12-06 under the full test suite)."""
    import time
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(delay)


def atomic_write_bytes(path: PathLike, data: bytes, *, overwrite: bool = True) -> pathlib.Path:
    """Write via temp file + fsync + os.replace so readers never see a partial file."""
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite and p.exists():
        raise FileExistsError(f"refusing to overwrite {p}")
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def atomic_write_text(path: PathLike, text: str, *, overwrite: bool = True) -> pathlib.Path:
    return atomic_write_bytes(path, text.encode("utf-8"), overwrite=overwrite)


def atomic_write_json(path: PathLike, obj: Any, *, overwrite: bool = True) -> pathlib.Path:
    return atomic_write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n",
                             overwrite=overwrite)


def read_json(path: PathLike, default: Any = None) -> Any:
    p = pathlib.Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def write_baseline(path: PathLike, data: bytes) -> pathlib.Path:
    """Baseline artefacts are write-once: refuse to overwrite and mark read-only."""
    p = atomic_write_bytes(path, data, overwrite=False)
    os.chmod(p, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    return p


def rel(path: PathLike) -> str:
    try:
        return pathlib.Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)
