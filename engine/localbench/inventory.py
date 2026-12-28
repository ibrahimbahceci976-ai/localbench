"""Local laboratory inventory over var/state.db (saved plasmids, primers, sequences, artifacts & jobs).

Everything stays offline in SQLite (var/state.db). Saved inventory items are validated strictly on write
(allowed kinds, IUPAC alphabets, bounded lengths, clean tags) and never trust client-supplied file paths
when reading sequence artifacts or job inputs from disk.
"""
from __future__ import annotations

import json
import pathlib
import re
import uuid
from typing import Any

from .fsutil import ROOT, now_iso, sha256_bytes
from .state import State

KINDS = ("plasmid", "primer", "dna", "protein")
DNA_KINDS = ("plasmid", "primer", "dna")
MAX_SEQ_LEN = 2_000_000
MAX_NAME_LEN = 120
MAX_NOTES_LEN = 2000
MAX_TAGS = 10
MAX_TAG_LEN = 32
DNA_ALPHABET = frozenset("ACGTURYSWKMBDHVN")
PROTEIN_ALPHABET = frozenset("ACDEFGHIKLMNPQRSTVWYBXZJUO*")
SEQ_EXTS = frozenset({".fa", ".fasta", ".fna", ".faa"})
ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,80}$")


def _extract_fasta_body(raw: str) -> tuple[str, str]:
    """Return (header_token, uppercase_body_without_spaces_or_digits) for the first FASTA record."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Dizi boş olamaz.")
    lines = [ln.strip() for ln in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    header = ""
    parts: list[str] = []
    started = False
    for ln in lines:
        if not ln:
            continue
        if ln.startswith(">"):
            if started:
                break  # take the first FASTA record cleanly
            header = ln[1:].strip().split()[0] if ln[1:].strip() else ""
            started = True
            continue
        started = True
        parts.append(re.sub(r"[\s\d]", "", ln))
    return header, "".join(parts).upper()


def parse_sequence_input(raw: str, kind: str) -> tuple[str, str]:
    """Extract (default_name, clean_sequence) from raw sequence or FASTA text."""
    if kind not in KINDS:
        raise ValueError(f"Geçersiz kayıt türü: '{kind}'. İzin verilenler: {', '.join(KINDS)}")
    header, seq = _extract_fasta_body(raw)
    if not seq:
        raise ValueError("Geçerli dizi karakteri bulunamadı.")
    if len(seq) > MAX_SEQ_LEN:
        raise ValueError(f"Dizi çok uzun ({len(seq)} > {MAX_SEQ_LEN}).")
    allowed = DNA_ALPHABET if kind in DNA_KINDS else PROTEIN_ALPHABET
    bad = sorted(set(seq) - allowed)
    if bad:
        raise ValueError(f"Seçilen '{kind}' türü için geçersiz karakter(ler): {''.join(bad[:12])}")
    return header, seq


def gc_percent(seq: str, kind: str) -> float | None:
    if kind not in DNA_KINDS or not seq:
        return None
    gc = sum(1 for ch in seq if ch in ("G", "C"))
    return round(100.0 * gc / len(seq), 1)


def to_fasta(name: str, seq: str, width: int = 70) -> str:
    safe_name = re.sub(r"[\r\n]+", " ", (name or "kayit").strip()) or "kayit"
    wrapped = "\n".join(seq[i:i + width] for i in range(0, len(seq), width))
    return f">{safe_name}\n{wrapped}\n"


def _clean_tags(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [x.strip() for x in raw.split(",")]
    elif isinstance(raw, list):
        items = [str(x).strip() for x in raw]
    else:
        raise ValueError("Etiketler metin listesi ya da virgülle ayrılmış metin olmalı.")
    out: list[str] = []
    seen: set[str] = set()
    for t in items:
        if not t:
            continue
        t = t[:MAX_TAG_LEN]
        low = t.lower()
        if low not in seen:
            seen.add(low)
            out.append(t)
        if len(out) >= MAX_TAGS:
            break
    return out


def _detect_kind(seq: str) -> str:
    s = re.sub(r"[\s\d]", "", seq).upper()
    if not s:
        return "dna"
    if set(s) <= DNA_ALPHABET:
        return "dna"
    return "protein"


def _parse_bool(val: Any, field: str = "circular") -> bool:
    if isinstance(val, bool):
        return val
    raise ValueError(f"'{field}' alanı boolean (true/false) olmalı.")


def _parse_tags_json(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str) and raw.strip():
        try:
            val = json.loads(raw)
            return [str(x) for x in val] if isinstance(val, list) else []
        except ValueError:
            return []
    return []


def _format_row(row: dict, include_sequence: bool = False) -> dict:
    seq = row.get("sequence") or ""
    kind = row.get("kind") or "dna"
    out = {
        "id": row["id"],
        "name": row["name"],
        "kind": kind,
        "length": int(row.get("length") or len(seq)),
        "circular": bool(row.get("circular")),
        "gc_pct": gc_percent(seq, kind),
        "source": row.get("source") or "",
        "tags": _parse_tags_json(row.get("tags")),
        "notes": row.get("notes") or "",
        "sha256": row.get("sha256") or "",
        "job_id": row.get("job_id") or "",
        "created": row.get("created") or "",
        "updated": row.get("updated") or "",
        "preview": seq[:60] + ("…" if len(seq) > 60 else ""),
    }
    if include_sequence:
        out["sequence"] = seq
        out["fasta"] = to_fasta(row["name"], seq)
    return out


def save_item(state: State, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Kayıt gövdesi JSON nesnesi olmalı.")
    kind = str(payload.get("kind") or "dna").strip().lower()
    if kind not in KINDS:
        raise ValueError(f"Geçersiz tür '{kind}'. Geçerli türler: {', '.join(KINDS)}")
    raw_seq = payload.get("sequence")
    header, seq = parse_sequence_input(raw_seq if isinstance(raw_seq, str) else "", kind)
    name = str(payload.get("name") or header or "").strip()
    if not name:
        raise ValueError("Kayıt adı boş olamaz.")
    name = name[:MAX_NAME_LEN]
    tags = _clean_tags(payload.get("tags"))
    notes = str(payload.get("notes") or "").strip()[:MAX_NOTES_LEN]
    source = str(payload.get("source") or "elle").strip()[:120]
    job_id = str(payload.get("job_id") or "").strip()[:80]
    if "circular" in payload and payload.get("circular") is not None:
        circular = _parse_bool(payload.get("circular"), "circular")
    else:
        circular = (kind == "plasmid")
    if kind == "protein" or kind == "primer":
        circular = False

    now = now_iso()
    existing_id = str(payload.get("id") or "").strip()
    if existing_id:
        if not ID_RE.match(existing_id):
            raise ValueError("Geçersiz kayıt kimliği.")
        prev = state.get_inventory_item(existing_id)
        item_id = existing_id
        created = prev["created"] if prev else now
    else:
        item_id = f"inv-{uuid.uuid4().hex[:12]}"
        created = now

    row = {
        "id": item_id,
        "name": name,
        "kind": kind,
        "sequence": seq,
        "length": len(seq),
        "circular": int(circular),
        "source": source,
        "tags": tags,
        "notes": notes,
        "sha256": sha256_bytes(seq.encode("ascii")),
        "job_id": job_id,
        "created": created,
        "updated": now,
    }
    state.save_inventory_item(row)
    return _format_row(row, include_sequence=True)


def get_item(state: State, item_id: str) -> dict:
    if not item_id or not ID_RE.match(item_id):
        raise KeyError(item_id)
    row = state.get_inventory_item(item_id)
    if not row:
        raise KeyError(item_id)
    return _format_row(row, include_sequence=True)


def delete_item(state: State, item_id: str) -> bool:
    if not item_id or not ID_RE.match(item_id):
        raise KeyError(item_id)
    if not state.delete_inventory_item(item_id):
        raise KeyError(item_id)
    return True


def _safe_under_root(rel_path: str) -> pathlib.Path | None:
    if not rel_path:
        return None
    try:
        base = ROOT.resolve()
        cand = (ROOT / rel_path).resolve()
        if not cand.is_relative_to(base):
            return None
        return cand
    except (OSError, ValueError):
        return None


def _list_sequence_artifacts(state: State, limit: int = 80) -> list[dict]:
    out: list[dict] = []
    for a in reversed(state.artifacts()):
        p = _safe_under_root(a.get("path") or "")
        if p is None or p.suffix.lower() not in SEQ_EXTS or not p.is_file():
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size <= 0 or size > MAX_SEQ_LEN:
            continue
        out.append({
            "id": a["id"],
            "name": a.get("note") or p.stem,
            "kind": "artifact",
            "artifact_kind": a.get("kind") or "",
            "tool": a.get("tool") or "",
            "path": a.get("path") or "",
            "sha256": a.get("sha256") or "",
            "size_bytes": size,
            "created": a.get("created") or "",
        })
        if len(out) >= limit:
            break
    return out


def _job_input_fastas(out_dir: pathlib.Path) -> list[pathlib.Path]:
    """Return sequence input files for a job, preferring job.json['input_files'] over directory glob."""
    base = out_dir.resolve()
    from_meta: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    meta_file = out_dir / "job.json"
    if meta_file.is_file():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        raw_inputs = meta.get("input_files") if isinstance(meta, dict) else None
        candidates: list[str] = []
        if isinstance(raw_inputs, dict):
            candidates = [str(v) for v in raw_inputs.values() if isinstance(v, str)]
        elif isinstance(raw_inputs, list):
            candidates = [str(v) for v in raw_inputs if isinstance(v, str)]
        for fn in candidates:
            try:
                cand = (out_dir / fn).resolve()
            except (OSError, ValueError):
                continue
            if not cand.is_relative_to(base) or cand.suffix.lower() not in SEQ_EXTS or not cand.is_file():
                continue
            if cand not in seen:
                seen.add(cand)
                from_meta.append(cand)
    if from_meta:
        return from_meta
    return sorted(p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() in SEQ_EXTS)


def _list_recent_jobs(state: State, limit: int = 50) -> list[dict]:
    out: list[dict] = []
    for j in state.jobs(limit=limit * 2):
        if j.get("status") != "done":
            continue
        out_dir = _safe_under_root(j.get("out_dir") or "")
        if out_dir is None or not out_dir.is_dir():
            continue
        fastas = [p.name for p in _job_input_fastas(out_dir)]
        if not fastas:
            continue
        out.append({
            "id": j["id"],
            "name": f"{j.get('tool', '')} · {j['id']}",
            "kind": "job",
            "tool": j.get("tool") or "",
            "mode": j.get("mode") or "",
            "status": j.get("status") or "",
            "created": j.get("created") or "",
            "runtime_s": j.get("runtime_s"),
            "input_files": fastas,
        })
        if len(out) >= limit:
            break
    return out


def _parse_detected_fasta(raw: str) -> tuple[str, str, str]:
    header, body = _extract_fasta_body(raw)
    if not body:
        raise ValueError("Geçerli dizi karakteri bulunamadı.")
    if "-" in body:
        raise ValueError("Hizalama boşluğu ('-') içeren çoklu/hizalanmış FASTA dosyası tek dizi olarak açılamaz.")
    kind = _detect_kind(body)
    header, seq = parse_sequence_input(raw, kind)
    return header, seq, kind


def get_artifact_record(state: State, artifact_id: int) -> dict:
    row = state.artifact_by_id(artifact_id)
    if not row:
        raise KeyError(artifact_id)
    p = _safe_under_root(row.get("path") or "")
    if p is None or p.suffix.lower() not in SEQ_EXTS or not p.is_file():
        raise KeyError(artifact_id)
    if p.stat().st_size > MAX_SEQ_LEN:
        raise ValueError("Artefakt dosyası çok büyük.")
    raw = p.read_text(encoding="utf-8", errors="replace")
    header, seq, kind = _parse_detected_fasta(raw)
    name = row.get("note") or header or p.stem
    return {
        "id": row["id"],
        "name": name,
        "kind": kind,
        "sequence": seq,
        "fasta": to_fasta(name, seq),
        "length": len(seq),
        "gc_pct": gc_percent(seq, kind),
        "path": row.get("path") or "",
        "tool": row.get("tool") or "",
        "sha256": row.get("sha256") or sha256_bytes(seq.encode("ascii")),
        "created": row.get("created") or "",
    }


def get_job_record(state: State, job_id: str) -> dict:
    if not job_id or not ID_RE.match(job_id):
        raise KeyError(job_id)
    row = state.job_by_id(job_id)
    if not row:
        raise KeyError(job_id)
    out_dir = _safe_under_root(row.get("out_dir") or "")
    if out_dir is None or not out_dir.is_dir():
        raise KeyError(job_id)
    fastas = _job_input_fastas(out_dir)
    if not fastas:
        raise KeyError(job_id)
    p = fastas[0]
    if p.stat().st_size > MAX_SEQ_LEN:
        raise ValueError("İş girdi dosyası çok büyük.")
    raw = p.read_text(encoding="utf-8", errors="replace")
    header, seq, kind = _parse_detected_fasta(raw)
    name = header or f"{row.get('tool', 'is')}_{job_id}"
    return {
        "id": job_id,
        "job_id": job_id,
        "name": name,
        "kind": kind,
        "sequence": seq,
        "fasta": to_fasta(name, seq),
        "length": len(seq),
        "gc_pct": gc_percent(seq, kind),
        "tool": row.get("tool") or "",
        "created": row.get("created") or "",
    }


def _matches(q: str, *fields: Any) -> bool:
    if not q:
        return True
    needle = q.lower()
    for f in fields:
        if isinstance(f, list):
            if any(needle in str(x).lower() for x in f):
                return True
        elif f is not None and needle in str(f).lower():
            return True
    return False


def list_all(state: State, q: str = "", kind: str = "", scope: str = "all", limit: int = 200) -> dict:
    q = (q or "").strip()
    kind = (kind or "").strip().lower()
    scope = (scope or "all").strip().lower()

    raw_items = [_format_row(r, include_sequence=False) for r in state.list_inventory(limit=limit)]
    raw_artifacts = _list_sequence_artifacts(state, limit=80)
    raw_jobs = _list_recent_jobs(state, limit=50)

    counts = {
        "saved": len(raw_items),
        "plasmid": sum(1 for x in raw_items if x["kind"] == "plasmid"),
        "primer": sum(1 for x in raw_items if x["kind"] == "primer"),
        "dna": sum(1 for x in raw_items if x["kind"] == "dna"),
        "protein": sum(1 for x in raw_items if x["kind"] == "protein"),
        "artifact": len(raw_artifacts),
        "job": len(raw_jobs),
    }
    counts["total"] = counts["saved"] + counts["artifact"] + counts["job"]

    items = [x for x in raw_items
             if (not kind or kind in ("all", "saved") or x["kind"] == kind)
             and (scope in ("all", "saved"))
             and _matches(q, x["name"], x["kind"], x["tags"], x["notes"], x["source"], x["sha256"])]
    artifacts = [x for x in raw_artifacts
                 if (not kind or kind in ("all", "artifact"))
                 and (scope in ("all", "artifact"))
                 and _matches(q, x["name"], x["tool"], x["path"], x["sha256"], x["artifact_kind"])]
    jobs = [x for x in raw_jobs
            if (not kind or kind in ("all", "job"))
            and (scope in ("all", "job"))
            and _matches(q, x["id"], x["name"], x["tool"], x["input_files"])]

    return {
        "items": items,
        "artifacts": artifacts,
        "jobs": jobs,
        "counts": counts,
        "query": q,
        "kind": kind or "all",
    }
