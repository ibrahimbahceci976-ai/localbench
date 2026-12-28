"""Safe, read-only file import/export with explicit field accounting (P0).

Every import returns a *field report* that separates

* ``preserved``   – understood and kept with its meaning,
* ``unsupported`` – recognised but not interpreted by LocalBench; kept verbatim (raw text) so it is not lost
                    inside a LocalBench project, but no analysis uses it,
* ``unknown``     – not recognised at all; kept verbatim where the format allows,
* ``lost``        – dropped by this operation.

The original file is never modified: functions take bytes and return new objects. Standard library only;
Biopython is used *only* for SnapGene ``.dna`` (optional, read-only) and never required by the core.
"""
from __future__ import annotations

import hashlib
import re
import struct
from typing import Optional

FORMAT_VERSION = "1.0.0"
MAX_FILE_BYTES = 20_000_000
MAX_RECORDS = 1000

PROTEIN = set("ACDEFGHIKLMNPQRSTVWYBZJXUO*")
NUCLEOTIDE = set("ACGTUNRYKMSWBDHV")
NUC_STRICT = set("ACGTUN")
SHORT = 20          # below this a string of A/C/G/T letters is also a valid peptide: report 'ambiguous'


def _report() -> dict:
    return {"preserved": [], "unsupported": [], "unknown": [], "lost": []}


def _ascii_upper(s: str) -> str:
    """Upper-case ASCII letters only. ``str.upper`` maps Turkish 'ı' (U+0131) to 'I' and 'ﬀ' to 'FF', which
    would silently turn an invalid character into a valid residue."""
    return re.sub(r"[a-z]+", lambda m: m.group(0).upper(), s)


def clean_sequence(s: str) -> str:
    return _ascii_upper(re.sub(r"[\s\d]", "", s))


def classify(seq: str) -> str:
    """'dna' | 'rna' | 'protein' | 'ambiguous' | 'invalid' (same thresholds as seqio.looks_nucleotide)."""
    if not seq:
        return "invalid"
    letters = set(seq)
    if letters <= NUCLEOTIDE and sum(seq.count(c) for c in "ACGTUN") / len(seq) >= 0.9:
        if len(seq) < SHORT:
            return "ambiguous" if letters <= PROTEIN else ("rna" if "U" in letters and "T" not in letters else "dna")
        return "rna" if "U" in letters and "T" not in letters else "dna"
    if letters <= PROTEIN:
        return "protein"
    return "invalid"


def _decode(data: bytes, warnings: list) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
        warnings.append("file is not valid UTF-8; decoded as Latin-1 (header text may be wrong)")
    # normalise CRLF and old-Mac CR line endings without merging lines
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sniff(name: str, data: bytes) -> str:
    head = data[:4096]
    if head[:1] == b"\x09" and head[5:13] == b"SnapGene":
        return "snapgene"
    if head[:4] == b"ABIF":
        return "abif"
    if b"\x00" in head:
        return "binary"
    text = head.decode("latin-1").lstrip("﻿\xef\xbb\xbf \t\r\n")
    low = name.lower()
    if text.startswith("LOCUS"):
        return "genbank"
    if text.startswith(">") or text.startswith(";") or re.search(r"^>", text, re.M):
        return "fasta"            # a '>' header after stray lines is still FASTA (reported as malformed)
    if text.startswith("data_") or low.endswith((".cif", ".mmcif")):
        return "mmcif"
    if re.match(r"^(HEADER|ATOM  |HETATM|TITLE |REMARK|CRYST1|MODEL |COMPND|EXPDTA)", text) or low.endswith(".pdb"):
        return "pdb"
    if low.endswith((".gb", ".gbk", ".genbank")):
        return "genbank"
    if low.endswith(".dna"):
        return "snapgene"
    return "raw"


def _finish_records(records: list, warnings: list, errors: list) -> None:
    """Assign unique ids, classify, and flag problems. Records are never silently dropped."""
    seen: dict[str, int] = {}
    kinds = set()
    for i, r in enumerate(records):
        base = r["name"] or f"seq{i + 1}"
        n = seen.get(base, 0) + 1
        seen[base] = n
        r["id"] = base if n == 1 else f"{base}__{n}"
        if n == 2:
            warnings.append(f"duplicate header '{base}': later records get ids '{base}__2', '{base}__3', …; "
                            "the original header text is kept unchanged")
        r["length"] = len(r["sequence"])
        r["problems"] = []
        if not r["sequence"]:
            r["type"] = "invalid"
            r["problems"].append("empty sequence")
            errors.append(f"record {i + 1} ('{base}') has no sequence")
            continue
        r["type"] = classify(r["sequence"])
        if r["type"] == "invalid":
            bad = sorted(set(r["sequence"]) - PROTEIN - NUCLEOTIDE)
            r["problems"].append("invalid characters: " + "".join(bad))
            errors.append(f"record {i + 1} ('{base}') contains invalid characters: {''.join(bad)}")
        elif r["type"] == "ambiguous":
            r["problems"].append(f"shorter than {SHORT} residues and uses only nucleotide letters: "
                                 "could be DNA or a peptide; choose the type explicitly")
        if r["type"] != "invalid":
            kinds.add("protein" if r["type"] == "protein" else "nucleotide" if r["type"] != "ambiguous" else "?")
    if {"protein", "nucleotide"} <= kinds:
        warnings.append("file mixes nucleotide and protein records")


# ---------------------------------------------------------------- FASTA
def read_fasta(text: str, warnings: list, errors: list, report: dict) -> list:
    records, cur, preamble, comments = [], None, [], 0
    for ln, line in enumerate(text.split("\n"), 1):
        if line.startswith(">"):
            head = line[1:].strip()
            sp = re.search(r"\s", head)
            cur = {"name": head[:sp.start()] if sp else head, "description": head[sp.end():].strip() if sp else "",
                   "header": head, "sequence": "", "circular": False, "features": [], "annotations": {}}
            records.append(cur)
        elif line.startswith(";"):
            comments += 1
        elif cur is None:
            if line.strip():
                preamble.append(ln)
        else:
            cur["sequence"] += clean_sequence(line)
        if len(records) > MAX_RECORDS:
            raise ValueError(f"too many records (> {MAX_RECORDS})")
    if preamble and records:
        errors.append(f"text before the first '>' header (line {preamble[0]}): file is malformed; "
                      "those lines are not part of any record")
        report["lost"].append(f"{len(preamble)} line(s) before the first header")
    if comments:
        warnings.append(f"{comments} ';' comment line(s) ignored (old FASTA convention)")
        report["unknown"].append(f"{comments} ';' comment line(s) — not kept")
        report["lost"].append(f"{comments} ';' comment line(s)")
    report["preserved"] += ["header text (name + description)", "sequence letters (upper-cased ASCII)"]
    report["lost"].append("line wrapping, letter case, digits and whitespace inside sequences")
    return records


# ---------------------------------------------------------------- GenBank
_LOCUS = re.compile(r"^LOCUS\s+(\S+)\s+(\d+)\s+(bp|aa)\s*(\S*)\s*(linear|circular)?\s*(\S*)\s*(\S*)")
_KNOWN_TOP = {"LOCUS", "DEFINITION", "ACCESSION", "VERSION", "FEATURES", "ORIGIN", "KEYWORDS", "SOURCE"}
_RAW_TOP = {"REFERENCE", "COMMENT", "DBLINK", "DBSOURCE", "PROJECT", "SEGMENT", "CONTIG", "BASE", "PRIMARY", "NID"}


def _parse_location(loc: str) -> dict:
    # whole location complemented -> minus; complement only inside join/order -> mixed (0)
    strand = -1 if loc.startswith("complement(") else 0 if "complement(" in loc else 1
    nums = [int(x) for x in re.findall(r"\d+", loc)]
    out = {"raw": loc, "strand": strand}
    if nums:
        out.update(start=min(nums), end=max(nums))      # 1-based inclusive span (join/order: overall span)
    out["simple"] = bool(re.fullmatch(r"(complement\()?\d+\.\.\d+\)?|\d+", loc))
    return out


def read_genbank(text: str, warnings: list, errors: list, report: dict) -> list:
    records = []
    raw_kinds, unknown_kinds = set(), set()
    for chunk in re.split(r"^//\s*$", text, flags=re.M):
        if not chunk.strip():
            continue
        lines = chunk.strip("\n").split("\n")
        if not lines[0].startswith("LOCUS"):
            errors.append("GenBank record does not start with LOCUS; skipped as malformed")
            continue
        m = _LOCUS.match(lines[0])
        rec = {"name": m.group(1) if m else lines[0].split()[1] if len(lines[0].split()) > 1 else "",
               "description": "", "header": lines[0], "sequence": "", "features": [],
               "circular": bool(m and m.group(5) == "circular"),
               "annotations": {"molecule_type": (m.group(4) if m else "") or "", "division": (m.group(6) if m else ""),
                               "date": (m.group(7) if m else ""), "raw_blocks": []}}
        declared = int(m.group(2)) if m else None
        i, section = 1, None
        while i < len(lines):
            line = lines[i]
            key = line[:12].strip() if line[:1] != " " else ""
            if key:
                section = key
                block = [line]
                j = i + 1
                while j < len(lines) and (lines[j][:1] == " " or not lines[j].strip()):
                    block.append(lines[j])
                    j += 1
                body = " ".join(b[12:].strip() for b in block)
                if key == "DEFINITION":
                    rec["description"] = body.rstrip(".")
                elif key in ("ACCESSION", "VERSION", "KEYWORDS"):
                    rec["annotations"][key.lower()] = body
                elif key == "SOURCE":
                    rec["annotations"]["source"] = block[0][12:].strip()
                    org = [b for b in block if b[:12].strip() == "ORGANISM"]
                    if org:
                        rec["annotations"]["organism"] = org[0][12:].strip()
                    rec["annotations"]["raw_blocks"].append("\n".join(block))
                elif key == "FEATURES":
                    rec["features"] = _parse_features(block[1:])
                elif key == "ORIGIN":
                    rec["sequence"] = clean_sequence("".join(b for b in block[1:]))
                elif key in _RAW_TOP:
                    rec["annotations"]["raw_blocks"].append("\n".join(block))
                    raw_kinds.add(key)
                else:
                    rec["annotations"]["raw_blocks"].append("\n".join(block))
                    unknown_kinds.add(key)
                i = j
                continue
            i += 1
        if declared is not None and rec["sequence"] and declared != len(rec["sequence"]):
            warnings.append(f"{rec['name']}: LOCUS declares {declared} but ORIGIN has {len(rec['sequence'])} letters")
        complex_locs = sum(1 for f in rec["features"] if not f["location"]["simple"])
        if complex_locs:
            warnings.append(f"{rec['name']}: {complex_locs} feature(s) with join/order/fuzzy locations — kept "
                            "verbatim; LocalBench shows only their overall span")
        records.append(rec)
    report["preserved"] += ["LOCUS name, length, molecule type, topology, division, date", "DEFINITION",
                            "ACCESSION / VERSION / KEYWORDS", "SOURCE / ORGANISM",
                            "FEATURES (key, location text, qualifiers)", "ORIGIN sequence"]
    if raw_kinds:
        report["unsupported"].append("kept verbatim, not interpreted: " + ", ".join(sorted(raw_kinds)))
    if unknown_kinds:
        report["unknown"].append("unrecognised blocks kept verbatim: " + ", ".join(sorted(unknown_kinds)))
    return records


def _parse_features(lines: list) -> list:
    feats, cur, qual = [], None, None
    for line in lines:
        if len(line) > 5 and line[5] != " " and line[:5].strip() == "":
            parts = line[5:].split(None, 1)
            cur = {"key": parts[0], "location": {"raw": parts[1].strip() if len(parts) > 1 else ""}, "qualifiers": []}
            feats.append(cur)
            qual = None
        elif cur is not None:
            t = line.strip()
            if t.startswith("/"):
                k, eq, v = t[1:].partition("=")
                qual = [k, v if eq else None]
                cur["qualifiers"].append(qual)
            elif qual is not None:                      # continuation of a qualifier value
                sep = "" if qual[0] == "translation" else " "
                qual[1] = (qual[1] or "") + sep + t
            else:                                       # continuation of a location
                cur["location"]["raw"] += t
    for f in feats:
        f["location"] = _parse_location(f["location"]["raw"])
        f["qualifiers"] = [[k, (v[1:-1].replace('""', '"') if v and v.startswith('"') and v.endswith('"') else v)]
                           for k, v in f["qualifiers"]]
    return feats


def write_genbank(records: list) -> tuple[str, dict]:
    """GenBank text from records. Returns (text, field report). Raw blocks are written back unchanged."""
    report = _report()
    out = []
    for r in records:
        seq = r["sequence"]
        ann = r.get("annotations", {})
        mol = ann.get("molecule_type") or ("aa" if r.get("type") == "protein" else "DNA")
        unit = "aa" if r.get("type") == "protein" else "bp"
        topo = "circular" if r.get("circular") else "linear"
        name = re.sub(r"\s+", "_", r.get("name") or r.get("id") or "seq")[:16]
        # NCBI column layout: name 13-28, length 30-40, unit 42-43, molecule 48-53, topology 56-63, division 65-67,
        # date 69-79 (GenBank release notes, section 3.4.4)
        out.append(f"LOCUS       {name:<16} {len(seq):>11} {unit}    {(mol if unit == 'bp' else ''):<6}  {topo:<8} "
                   f"{(ann.get('division', '') or 'UNK'):<3} {ann.get('date', '') or '01-JAN-1980'}")
        out.append("DEFINITION  " + (r.get("description") or ".") + ("" if (r.get("description") or ".").endswith(".") else "."))
        for k in ("accession", "version", "keywords"):
            if ann.get(k):
                out.append(f"{k.upper():<12}{ann[k]}")
        out.extend(ann.get("raw_blocks", []))
        if r.get("features"):
            out.append("FEATURES             Location/Qualifiers")
            for f in r["features"]:
                out.append(f"     {f['key']:<16}{f['location']['raw']}")
                for k, v in f["qualifiers"]:
                    out.append(f"                     /{k}" + ("" if v is None else
                               ("=" + v if re.fullmatch(r"\d+", v) else '="' + v.replace('"', '""') + '"')))
        out.append("ORIGIN")
        s = seq.lower()
        for i in range(0, len(s), 60):
            out.append(f"{i + 1:>9} " + " ".join(s[j:j + 10] for j in range(i, min(i + 60, len(s)), 10)))
        out.append("//")
    report["preserved"] += ["name (max 16 characters, spaces → '_')", "description", "topology", "sequence",
                            "features with qualifiers", "verbatim raw blocks"]
    if any(len(r.get("name") or "") > 16 or re.search(r"\s", r.get("name") or "") for r in records):
        report["lost"].append("part of names longer than 16 characters or containing spaces (LOCUS limit)")
    return "\n".join(out) + "\n", report


def write_fasta(records: list) -> tuple[str, dict]:
    report = _report()
    out = []
    for r in records:
        out.append(">" + (r.get("header") if r.get("header") and not r.get("header").startswith("LOCUS")
                          else (r.get("name", "") + (" " + r["description"] if r.get("description") else ""))))
        out.extend(r["sequence"][i:i + 60] for i in range(0, len(r["sequence"]), 60))
    report["preserved"] += ["header (name + description)", "sequence"]
    if any(r.get("features") for r in records):
        report["lost"].append("features (FASTA cannot store them)")
    if any(r.get("circular") for r in records):
        report["lost"].append("circular topology")
    if any(r.get("annotations", {}).get(k) for r in records for k in ("accession", "organism", "raw_blocks")):
        report["lost"].append("annotations (accession, organism, references, comments)")
    return "\n".join(out) + "\n", report


# ---------------------------------------------------------------- SnapGene .dna (read-only, via Biopython)
SNAPGENE_PACKETS = {0x09: "cookie", 0x00: "DNA sequence", 0x05: "primers", 0x06: "notes", 0x0A: "features",
                    0x08: "other sequence properties", 0x01: "compressed DNA / history", 0x07: "history tree",
                    0x0D: "display settings", 0x0E: "custom enzyme sets", 0x10: "alignable sequences",
                    0x11: "alignable sequence", 0x1C: "enzyme visibilities", 0x03: "enzymes"}
BIOPYTHON_HANDLES = {0x09, 0x00, 0x05, 0x06, 0x0A}       # Bio/SeqIO/SnapGeneIO.py _packet_handlers + cookie


def snapgene_packets(data: bytes) -> list[tuple[int, int]]:
    """Walk the TLV packet structure (type byte, big-endian uint32 length). Read-only; bounds-checked."""
    out, i = [], 0
    while i < len(data):
        if i + 5 > len(data):
            raise ValueError("truncated SnapGene packet header")
        t, n = data[i], struct.unpack(">I", data[i + 1:i + 5])[0]
        if i + 5 + n > len(data):
            raise ValueError(f"SnapGene packet 0x{t:02X} claims {n} bytes beyond end of file")
        out.append((t, n))
        i += 5 + n
        if len(out) > 10_000:
            raise ValueError("too many SnapGene packets")
    return out


def read_abif_preview(data: bytes, warnings: list, errors: list, report: dict) -> list:
    """A Sanger trace as one record: the base calls exactly as the instrument wrote them.

    Opening an .ab1 here gives the raw read, not an analysed one: no quality trimming, no orientation and no
    comparison with an expected sequence happen in a file preview. Those need the parameters the Sanger panel
    asks for, so the preview says where to go instead of quietly showing an untrimmed read as if it were the
    result. The file itself is only read, never written.
    """
    from . import abif
    try:
        trace = abif.read_trace(data)
    except abif.AbifError as e:
        errors.append(f"ABIF (.ab1) file could not be read: {e}")
        report["unsupported"].append("whole file (not a readable ABIF trace)")
        return []
    warnings.extend(trace["warnings"])
    warnings.append("Sanger trace: these are the instrument's raw base calls, with no quality trimming and no "
                    "comparison with an expected sequence. Use the Sanger panel (native.sanger) for the "
                    "quality report, the trimmed read and the differences.")
    q = [int(x) for x in trace["qualities"]]
    desc = (f"Sanger iz dosyası ({trace['model'] or 'cihaz bilinmiyor'}), {len(trace['sequence'])} baz çağrısı, "
            f"{trace['points']} ölçüm noktası" + (f", ortalama Q{sum(q) / len(q):.1f}" if q else ""))
    rec = {"name": trace["sample"] or "sanger_okuma", "description": desc,
           "header": trace["sample"] or "sanger_okuma",
           "sequence": clean_sequence(trace["sequence"]), "circular": False, "features": [],
           "annotations": {"molecule_type": "DNA", "abif_version": trace["version"],
                           "instrument": trace["instrument"], "run_start": trace["run_start"],
                           "calls_tag": trace["channel_used"], "quality_tag": trace["quality_tag"],
                           "mean_quality": round(sum(q) / len(q), 2) if q else None}}
    fr = abif.field_report(data, trace)
    report["preserved"] += fr["preserved"]
    report["unsupported"] += fr["unsupported"]
    report["unknown"] += fr["unknown"]
    report["lost"] += fr["lost"]
    return [rec]


def read_snapgene(data: bytes, warnings: list, errors: list, report: dict) -> list:
    packets = snapgene_packets(data)
    present = sorted({t for t, _ in packets})
    try:
        import io
        from Bio import SeqIO  # optional dependency
    except ImportError:
        errors.append("SnapGene .dna reading needs the optional Biopython package (pip install biopython)")
        report["unsupported"].append("whole file (Biopython not installed)")
        return []
    rec = SeqIO.read(io.BytesIO(data), "snapgene")
    feats = []
    for f in rec.features:
        loc = f.location
        strand = -1 if getattr(loc, "strand", 1) == -1 else 1
        raw = f"{int(loc.start) + 1}..{int(loc.end)}"
        feats.append({"key": f.type, "location": {"raw": f"complement({raw})" if strand == -1 else raw,
                                                  "start": int(loc.start) + 1, "end": int(loc.end), "strand": strand,
                                                  "simple": len(getattr(loc, "parts", [loc])) == 1},
                      "qualifiers": [[k, str(v)] for k, vs in f.qualifiers.items() for v in (vs if isinstance(vs, list) else [vs])]})
    r = {"name": rec.name or rec.id, "description": rec.description or "", "header": rec.name or rec.id,
         "sequence": clean_sequence(str(rec.seq)), "circular": rec.annotations.get("topology") == "circular",
         "features": feats, "annotations": {"molecule_type": rec.annotations.get("molecule_type", "DNA"),
                                            "snapgene_packets": [f"0x{t:02X}" for t in present]}}
    report["preserved"] += ["DNA sequence and topology (packet 0x00)", "features (0x0A) and primers (0x05) as "
                            "features, as parsed by Biopython", "notes (0x06): description/date where present"]
    for t in present:
        if t not in BIOPYTHON_HANDLES:
            label = SNAPGENE_PACKETS.get(t)
            (report["unsupported"] if label else report["unknown"]).append(
                f"packet 0x{t:02X} ({label or 'undocumented'}) — not read")
            report["lost"].append(f"packet 0x{t:02X}")
    warnings.append("SnapGene file read with Biopython's read-only parser; LocalBench never writes .dna files")
    return [r]


# ---------------------------------------------------------------- entry point
def read_file(name: str, data: bytes, fmt: Optional[str] = None) -> dict:
    """Preview/import a file. Never raises on content problems: they are reported in ``errors``."""
    warnings, errors, report = [], [], _report()
    result = {"schema": "localbench.file-preview", "schema_version": FORMAT_VERSION, "file": {
        "name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},
        "records": [], "warnings": warnings, "errors": errors, "fields": report}
    if len(data) > MAX_FILE_BYTES:
        errors.append(f"file too large ({len(data)} bytes > {MAX_FILE_BYTES})")
        result["format"] = "unknown"
        return result
    fmt = fmt or sniff(name, data)
    result["format"] = fmt
    try:
        if fmt == "binary":
            errors.append("binary file (contains NUL bytes) that is not a recognised SnapGene file")
            return result
        if fmt == "abif":
            result["records"] = read_abif_preview(data, warnings, errors, report)
        elif fmt == "snapgene":
            result["records"] = read_snapgene(data, warnings, errors, report)
        elif fmt in ("pdb", "mmcif"):
            from . import structure
            result["structure"] = structure.read_structure(_decode(data, warnings), fmt, warnings, report)
            result["records"] = structure.chain_records(result["structure"])
        else:
            text = _decode(data, warnings)
            if not text.strip():
                errors.append("file is empty")
                return result
            if fmt == "genbank":
                result["records"] = read_genbank(text, warnings, errors, report)
            elif fmt == "fasta":
                result["records"] = read_fasta(text, warnings, errors, report)
            else:
                result["records"] = [{"name": "query", "description": "", "header": "", "sequence": clean_sequence(text),
                                      "circular": False, "features": [], "annotations": {}}]
                report["preserved"].append("sequence letters")
                report["lost"].append("everything except letters (no header in a plain sequence)")
    except (ValueError, struct.error) as e:
        errors.append(f"malformed {fmt} file: {e}")
    if fmt not in ("pdb", "mmcif"):
        _finish_records(result["records"], warnings, errors)
    report["preserved"].append("original file untouched (read-only; sha256 recorded)")
    return result
