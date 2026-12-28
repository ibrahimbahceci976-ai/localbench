"""Local similarity search: NCBI BLAST+ against a database built from the user's own sequences.

What this tool is, and is not
-----------------------------
It is a **thin, honest interface** to a locally installed NCBI BLAST+ (public domain, not redistributed
with LocalBench). Every score, E-value and alignment in the result is BLAST's own output; this module

* builds a BLAST database from the FASTA the user supplies as 'subject' (``makeblastdb``), inside the
  job directory and nowhere else,
* runs ``blastn`` or ``blastp`` with tabular output (``-outfmt 6`` with named columns),
* re-reads BLAST's own alignment strings and **recounts** identity, alignment length, mismatches and gap
  columns from them, and checks that the aligned residues really are the input residues at the reported
  coordinates (reverse complement for a minus-strand hit). A reported number that does not survive this
  recount is a flagged disagreement, not a result.

It is **not** a web search: ``-remote`` and ``-entrez_query`` are refused by the backend wrapper before a
process starts, usage reporting is switched off (``BLAST_USAGE_REPORT=false``) and no database of the host
machine is visible to the search. E-values therefore describe the small database the user just built, not
NCBI nr; they are not comparable with E-values from the NCBI website.

Searching is a heuristic: BLAST finds seeds and extends them, so a weak but real similarity can be missed
entirely. An absent hit is not evidence of absence.
"""
from __future__ import annotations

import pathlib
import shutil
import tempfile

from ..backends import blast as backend
from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError

# ------------------------------------------------------------------------------------- scope limits
MAX_QUERIES = 50
MAX_SUBJECTS = 200
MAX_QUERY_LENGTH = 50_000
MAX_SUBJECT_LENGTH = 1_000_000
MAX_QUERY_TOTAL = 200_000
MAX_SUBJECT_TOTAL = 5_000_000
TIMEOUT_S = 300.0

PROGRAMS = ("auto", "blastn", "blastp")
TASKS = ("auto", "megablast", "dc-megablast", "blastn", "blastn-short")
STRANDS = ("both", "plus", "minus")

NT_LETTERS = set("ACGTU")
NT_AMBIG = set("RYSWKMBDHVN")
SHORT_QUERY = 30                     # below this, megablast's word size cannot seed a hit
AMBIGUOUS_MARGIN = 90.0              # runner-up bitscore (% of the best) above which "best hit" is unsafe
#: Word size accepted by each program (BLAST+ rejects anything outside; checked before the process starts).
WORD_LIMITS = {"blastn": (4, 64), "blastp": (2, 7)}

#: Tabular columns requested from BLAST+, in order. 'sstrand' exists for blastn only.
COLUMNS_NUCL = ("qseqid", "sseqid", "pident", "length", "mismatch", "gapopen", "qstart", "qend", "sstart",
                "send", "evalue", "bitscore", "qlen", "slen", "sstrand", "qseq", "sseq")
COLUMNS_PROT = tuple(c for c in COLUMNS_NUCL if c != "sstrand")

RISK_TYPES = ("no_hit", "low_coverage", "ambiguous_best_hit", "short_query_task", "recount_disagreement",
              "truncated_target_list")


# ------------------------------------------------------------------------------------- input parsing
def parse_fasta(text: str, field: str, max_records: int, max_length: int, max_total: int) -> list[dict]:
    """FASTA (or one bare sequence per line) -> records, with the caps this tool documents."""
    raw = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise ToolError("invalid_input", f"input '{field}' (FASTA) is required", field)
    recs: list[dict] = []
    if raw.startswith(">"):
        name, buf = None, []
        for line in raw.split("\n"):
            if line.startswith(">"):
                if name is not None:
                    recs.append({"name": name, "sequence": "".join(buf)})
                name, buf = line[1:].strip(), []
            elif name is not None:
                buf.append("".join(line.split()).upper())
        if name is not None:
            recs.append({"name": name, "sequence": "".join(buf)})
    else:
        for line in raw.split("\n"):
            s = "".join(line.split()).upper()
            if s:
                recs.append({"name": f"dizi{len(recs) + 1}", "sequence": s})
    for i, r in enumerate(recs, 1):
        if not r["name"]:
            r["name"] = f"dizi{i}"
        # BLAST's tabular output reports the first word of the header, so that is the identity used here
        r["label"] = r["name"].split()[0]
        r["sequence"] = r["sequence"].replace("-", "").replace(".", "").replace("*", "")
        r["length"] = len(r["sequence"])
    if not recs:
        raise ToolError("invalid_input", f"input '{field}' holds no sequence", field)
    if len(recs) > max_records:
        raise ToolError("resource", f"{len(recs)} sequences in '{field}'; at most {max_records} are searched",
                        field)
    for r in recs:
        if not r["length"]:
            raise ToolError("invalid_input", f"sequence '{r['label']}' in '{field}' is empty", field)
        if r["length"] > max_length:
            raise ToolError("resource", f"sequence '{r['label']}' is {r['length']:,} residues; the limit for "
                                        f"'{field}' is {max_length:,}", field)
    total = sum(r["length"] for r in recs)
    if total > max_total:
        raise ToolError("resource", f"'{field}' holds {total:,} residues; the limit is {max_total:,}", field)
    if len({r["label"] for r in recs}) != len(recs):
        raise ToolError("invalid_input", f"two sequences in '{field}' share the same name; BLAST reports hits "
                                         f"by name, so the names must be unique", field)
    return recs


def detect_type(recs: list[dict]) -> str:
    """'nucl' when every record is at least 90 % plain nucleotide letters, else 'prot'."""
    for r in recs:
        seq = r["sequence"]
        nt = sum(1 for c in seq if c in NT_LETTERS or c in NT_AMBIG)
        if nt * 10 < len(seq) * 9:
            return "prot"
    return "nucl"


def _int(params: dict, key: str, default: int, lo: int, hi: int) -> int:
    v = params.get(key, default)
    if v is None or v == "":
        v = default
    if isinstance(v, bool):
        raise ToolError("invalid_parameter", f"{key} must be a whole number", key)
    try:
        if int(v) != float(v):
            raise ValueError
        n = int(v)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{key} must be a whole number", key) from None
    if n < lo or n > hi:
        raise ToolError("invalid_parameter", f"{key} must be between {lo} and {hi}", key)
    return n


def _float(params: dict, key: str, default: float, lo: float, hi: float) -> float:
    v = params.get(key, default)
    if v is None or v == "":
        v = default
    if isinstance(v, bool):
        raise ToolError("invalid_parameter", f"{key} must be a number", key)
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{key} must be a number", key) from None
    if f != f or f < lo or f > hi:                       # f != f catches NaN
        raise ToolError("invalid_parameter", f"{key} must be between {lo:g} and {hi:g}", key)
    return f


def _choice(params: dict, key: str, allowed: tuple, default: str) -> str:
    v = params.get(key, default)
    if v is None or v == "":
        v = default
    v = str(v)
    if v not in allowed:
        raise ToolError("invalid_parameter", f"{key} must be one of {', '.join(allowed)}", key)
    return v


def parse_conditions(params: dict, query: list[dict], subject: list[dict]) -> dict:
    """Normalise parameters and decide program and task; refuses a mixed alphabet."""
    q_type, s_type = detect_type(query), detect_type(subject)
    program = _choice(params, "program", PROGRAMS, "auto")
    if program == "auto":
        program = "blastn" if q_type == "nucl" else "blastp"
    wanted = "nucl" if program == "blastn" else "prot"
    if q_type != wanted:
        raise ToolError("invalid_input", f"{program} expects "
                                         f"{'nucleotide' if wanted == 'nucl' else 'protein'} queries; the "
                                         f"query looks like {'nucleotide' if q_type == 'nucl' else 'protein'}",
                        "query")
    if s_type != wanted:
        raise ToolError("invalid_input", f"{program} searches a "
                                         f"{'nucleotide' if wanted == 'nucl' else 'protein'} database; the "
                                         f"subject looks like "
                                         f"{'nucleotide' if s_type == 'nucl' else 'protein'}", "subject")
    task = _choice(params, "task", TASKS, "auto")
    shortest = min(r["length"] for r in query)
    longest = max(r["length"] for r in query)
    if program == "blastp":
        task = "blastp"
    elif task == "auto":
        # 'blastn-short' retunes the word size and the scoring for primer-length queries, so it only fits a
        # set where every query is short; with a mixed set the plain 'blastn' task (word 11) still seeds a
        # 20-30 nt match while scoring the long queries properly. 'megablast' (word 28) is for near-identical
        # long sequences and would silently miss anything shorter than its word.
        if longest < SHORT_QUERY:
            task = "blastn-short"
        elif shortest < SHORT_QUERY:
            task = "blastn"
        else:
            task = "megablast"
    strand = _choice(params, "strand", STRANDS, "both")
    cfg = {
        "program": program,
        "task": task,
        "db_type": wanted,
        "evalue": _float(params, "evalue", 1e-5, 1e-200, 1e6),
        "max_targets": _int(params, "max_targets", 50, 1, 500),
        "min_identity": _float(params, "min_identity", 0.0, 0.0, 100.0),
        "min_coverage": _float(params, "min_coverage", 0.0, 0.0, 100.0),
        "word_size": _int(params, "word_size", 0, 0, 64),
        "strand": strand if program == "blastn" else "both",
        "filter_low_complexity": bool(params.get("filter_low_complexity", True)),
        "shortest_query": shortest,
        "longest_query": longest,
    }
    if cfg["word_size"]:
        floor, ceiling = WORD_LIMITS[cfg["program"]]
        if not floor <= cfg["word_size"] <= ceiling:
            raise ToolError("invalid_parameter", f"word_size must be between {floor} and {ceiling} for "
                                                 f"{cfg['program']}", "word_size")
        if cfg["word_size"] > shortest:
            raise ToolError("invalid_parameter", f"word_size {cfg['word_size']} is longer than the shortest "
                                                 f"query ({shortest} residues): no seed could ever match",
                            "word_size")
    return cfg


# ------------------------------------------------------------------------------------- BLAST calls
def command_line(cfg: dict, columns: tuple) -> list[str]:
    """The argument list handed to blastn / blastp, without the executable path."""
    args = ["-query", "query.fasta", "-db", "realdb", "-outfmt", "6 " + " ".join(columns),
            "-evalue", repr(cfg["evalue"]), "-max_target_seqs", str(cfg["max_targets"]),
            "-num_threads", "1"]
    if cfg["program"] == "blastn":
        args += ["-task", cfg["task"], "-strand", cfg["strand"],
                 "-dust", "yes" if cfg["filter_low_complexity"] else "no"]
    else:
        args += ["-seg", "yes" if cfg["filter_low_complexity"] else "no"]
    if cfg["word_size"]:
        args += ["-word_size", str(cfg["word_size"])]
    return args


def _fasta(recs: list[dict]) -> str:
    return "".join(f">{r['label']}\n{r['sequence']}\n" for r in recs)


def search(query: list[dict], subject: list[dict], cfg: dict) -> dict:
    """Build the database, run the search and return the raw tabular rows plus the exact commands."""
    columns = COLUMNS_NUCL if cfg["program"] == "blastn" else COLUMNS_PROT
    work = pathlib.Path(tempfile.mkdtemp(prefix="lb-blast-"))
    try:
        (work / "query.fasta").write_text(_fasta(query), encoding="utf-8")
        (work / "subject.fasta").write_text(_fasta(subject), encoding="utf-8")
        try:
            # The title also appears in the frozen golden's recorded makeblastdb command line, so the two
            # are renamed together and that golden is regenerated with the same BLAST+ build (2.17.0+).
            db_log = backend.make_db("subject.fasta", "realdb", cfg["db_type"], work, title="localbench-subject")
            args = command_line(cfg, columns)
            raw = backend.run(cfg["program"], args, work, timeout=TIMEOUT_S)
        except backend.BlastUnavailable as e:
            raise ToolError("unavailable", str(e), None) from None
        except backend.BlastFailed as e:
            # BLAST+ separates "your options are wrong" from "something broke": keep that distinction, so
            # the panel can point at the field instead of telling the user to file a bug.
            bad_option = "query/options error" in e.stderr.lower() or "command line argument" in e.stderr.lower()
            raise ToolError("invalid_parameter" if bad_option else "internal",
                            f"BLAST+ could not complete the search: {e.stderr}", None) from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    rows = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != len(columns):
            continue
        rows.append(dict(zip(columns, fields)))
    return {"rows": rows, "columns": list(columns), "db_log": db_log,
            "command": f"{cfg['program']} " + " ".join(command_line(cfg, columns)),
            "makeblastdb": "makeblastdb -in subject.fasta -dbtype " + cfg["db_type"] +
                           " -out realdb -title localbench-subject -parse_seqids -hash_index"}


# ------------------------------------------------------------------------------------- verification
COMPLEMENT = str.maketrans("ACGTURYSWKMBDHVNacgturyswkmbdhvn", "TGCAAYRSWMKVHDBNtgcaayrswmkvhdbn")


def reverse_complement(seq: str) -> str:
    return seq.translate(COMPLEMENT)[::-1]


def recount(qseq: str, sseq: str) -> dict:
    """Identity, alignment length, mismatches and gap columns counted from BLAST's own alignment."""
    columns = len(qseq)
    matches = mismatches = gaps = 0
    gap_opens = 0
    in_gap = False
    for a, b in zip(qseq, sseq):
        if a == "-" or b == "-":
            gaps += 1
            if not in_gap:
                gap_opens += 1
            in_gap = True
            continue
        in_gap = False
        if a == b:
            matches += 1
        else:
            mismatches += 1
    return {"columns": columns, "matches": matches, "mismatches": mismatches, "gap_columns": gaps,
            "gap_opens": gap_opens,
            "identity_percent": round(matches * 100.0 / columns, 3) if columns else 0.0}


def check_hit(hit: dict, query_seq: str, subject_seq: str) -> dict:
    """Verify one HSP against the input sequences: the aligned letters must be the input letters."""
    q_bare = hit["query_aligned"].replace("-", "")
    s_bare = hit["subject_aligned"].replace("-", "")
    q_slice = query_seq[hit["q_start"] - 1:hit["q_end"]]
    lo, hi = sorted((hit["s_start"], hit["s_end"]))
    s_slice = subject_seq[lo - 1:hi]
    if hit["strand"] == "minus":
        s_slice = reverse_complement(s_slice)
    return {
        "query_letters_match_input": q_bare == q_slice,
        "subject_letters_match_input": s_bare == s_slice,
        "identity_recount_agrees": abs(hit["identity"] - hit["recount"]["identity_percent"]) <= 0.1,
        "length_recount_agrees": hit["length"] == hit["recount"]["columns"],
        "mismatch_recount_agrees": hit["mismatches"] == hit["recount"]["mismatches"],
    }


# ------------------------------------------------------------------------------------- result shaping
def shape(raw: dict, query: list[dict], subject: list[dict], cfg: dict) -> dict:
    """Turn the tabular rows into hits, per-query summaries and the verification of each HSP."""
    q_by_label = {r["label"]: r for r in query}
    s_by_label = {r["label"]: r for r in subject}
    hits: list[dict] = []
    for i, row in enumerate(raw["rows"], 1):
        q, s = q_by_label.get(row["qseqid"]), s_by_label.get(row["sseqid"])
        if q is None or s is None:                      # BLAST renamed a record: report nothing invented
            continue
        qlen, slen = int(row["qlen"]), int(row["slen"])
        s_start, s_end = int(row["sstart"]), int(row["send"])
        strand = row.get("sstrand") or ("minus" if s_end < s_start else "plus")
        hit = {
            "id": f"H{i}",
            "query": row["qseqid"],
            "subject": row["sseqid"],
            "identity": float(row["pident"]),
            "length": int(row["length"]),
            "mismatches": int(row["mismatch"]),
            "gap_opens": int(row["gapopen"]),
            "q_start": int(row["qstart"]),
            "q_end": int(row["qend"]),
            "s_start": s_start,
            "s_end": s_end,
            "evalue": float(row["evalue"]),
            "bitscore": float(row["bitscore"]),
            "query_length": qlen,
            "subject_length": slen,
            "strand": strand,
            "query_aligned": row["qseq"],
            "subject_aligned": row["sseq"],
        }
        hit["query_coverage"] = round((hit["q_end"] - hit["q_start"] + 1) * 100.0 / qlen, 2) if qlen else 0.0
        hit["subject_coverage"] = round((abs(s_end - s_start) + 1) * 100.0 / slen, 2) if slen else 0.0
        hit["recount"] = recount(row["qseq"], row["sseq"])
        hit["verification"] = check_hit(hit, q["sequence"], s["sequence"])
        hit["verified"] = all(hit["verification"].values())
        hits.append(hit)

    kept = [h for h in hits
            if h["identity"] >= cfg["min_identity"] and h["query_coverage"] >= cfg["min_coverage"]]
    # BLAST already sorts by E-value; make the order explicit so the result is reproducible
    kept.sort(key=lambda h: (h["query"], h["evalue"], -h["bitscore"], h["subject"], h["q_start"]))
    for n, h in enumerate(kept, 1):
        h["id"] = f"H{n}"

    queries = []
    for r in query:
        own = [h for h in kept if h["query"] == r["label"]]
        best = min(own, key=lambda h: (h["evalue"], -h["bitscore"])) if own else None
        # The runner-up on a *different* subject: "is the best hit really distinguishable?" is a question
        # about two targets, not about two HSPs of the same target.
        rival = [h for h in own if best and h["subject"] != best["subject"]]
        second = max(rival, key=lambda h: h["bitscore"]) if rival else None
        queries.append({
            "id": r["label"], "name": r["name"], "length": r["length"], "n_hits": len(own),
            "n_subjects": len({h["subject"] for h in own}),
            "best_subject": best["subject"] if best else None,
            "best_identity": best["identity"] if best else None,
            "best_coverage": best["query_coverage"] if best else None,
            "best_evalue": best["evalue"] if best else None,
            "best_bitscore": best["bitscore"] if best else None,
            "best_strand": best["strand"] if best else None,
            "second_subject": second["subject"] if second else None,
            "second_identity": second["identity"] if second else None,
            "second_evalue": second["evalue"] if second else None,
            "second_bitscore": second["bitscore"] if second else None,
            "bitscore_margin": (round(second["bitscore"] * 100.0 / best["bitscore"], 2)
                                if second and best and best["bitscore"] else None),
        })
    return {"hits": kept, "queries": queries, "dropped_by_filter": len(hits) - len(kept)}


def advise(shaped: dict, cfg: dict, subject: list[dict]) -> tuple[list, list]:
    """Machine-readable risks plus one Turkish sentence each, in the same order."""
    risks, notes = [], []
    blank = [q["id"] for q in shaped["queries"] if not q["n_hits"]]
    if blank:
        risks.append({"type": "no_hit", "severity": "medium", "value": len(blank)})
        notes.append(f"{len(blank)} sorgu için eşik üstünde hiç isabet yok ({', '.join(blank[:5])}"
                     f"{'…' if len(blank) > 5 else ''}). BLAST bir sezgisel (heuristic) aramadır: tohum "
                     "bulamadığı zayıf bir benzerliği hiç raporlamaz. İsabetsizlik, benzerliğin yokluğunun "
                     "kanıtı değildir; kısa sorgularda 'blastn-short' görevini ve daha küçük kelime boyutunu "
                     "deneyin.")
    low = [q["id"] for q in shaped["queries"] if q["n_hits"] and (q["best_coverage"] or 0) < 50.0]
    if low:
        risks.append({"type": "low_coverage", "severity": "medium", "value": len(low)})
        notes.append(f"{len(low)} sorgunun en iyi isabeti sorgunun yarısından azını kapsıyor "
                     f"({', '.join(low[:5])}{'…' if len(low) > 5 else ''}). Yerel bir hizalama parçası "
                     "tam bir eşleşme değildir: kapsama (coverage) değerini kimlik yüzdesiyle birlikte okuyun.")
    # Ambiguous = the runner-up target scores almost as well as the winner, so "best hit" does not single
    # out one target. Several hits on several targets are not ambiguous when the winner is far ahead.
    ambiguous = [q["id"] for q in shaped["queries"] if (q.get("bitscore_margin") or 0) >= AMBIGUOUS_MARGIN]
    if ambiguous:
        risks.append({"type": "ambiguous_best_hit", "severity": "low", "value": len(ambiguous)})
        notes.append(f"{len(ambiguous)} sorguda ikinci hedefin bit skoru, en iyi isabetin "
                     f"%{AMBIGUOUS_MARGIN:.0f}'i veya üzerinde ({', '.join(ambiguous[:5])}"
                     f"{'…' if len(ambiguous) > 5 else ''}). Hedef kümesinde tekrar eden bölgeler (ortak "
                     "omurga, aynı promotör) olabilir; bu durumda 'en iyi isabet' tek başına kimlik "
                     "tayini değildir.")
    if cfg["program"] == "blastn" and cfg["task"] in ("megablast", "dc-megablast") \
            and cfg["shortest_query"] < SHORT_QUERY:
        risks.append({"type": "short_query_task", "severity": "medium", "value": cfg["shortest_query"]})
        notes.append(f"En kısa sorgu {cfg['shortest_query']} nükleotid, görev ise '{cfg['task']}'. "
                     f"Megablast'ın 28'lik kelime boyutu {SHORT_QUERY} nükleotidden kısa sorgularda tohum "
                     "bulamaz; primer gibi kısa diziler için 'blastn-short' seçin.")
    unverified = [h["id"] for h in shaped["hits"] if not h["verified"]]
    if unverified:
        risks.append({"type": "recount_disagreement", "severity": "high", "value": len(unverified)})
        notes.append(f"{len(unverified)} isabetin bildirdiği sayılar kendi hizalama dizisinden yeniden "
                     f"sayıldığında tutmadı ({', '.join(unverified[:5])}). Bu sonucu kullanmayın ve "
                     "hata olarak bildirin: bu araç BLAST'ın her satırını girdiye karşı doğrular.")
    per_query = max((q["n_hits"] for q in shaped["queries"]), default=0)
    if per_query >= cfg["max_targets"]:
        risks.append({"type": "truncated_target_list", "severity": "low", "value": per_query})
        notes.append(f"Bir sorgu için isabet sayısı hedef sınırına ({cfg['max_targets']}) ulaştı: liste "
                     "kesilmiş olabilir. 'En çok hedef' değerini artırın ya da eşikleri sıkılaştırın.")
    notes.append(f"E-değeri veri tabanı boyutuna bağlıdır. Burada aranan veri tabanı sizin verdiğiniz "
                 f"{len(subject)} diziden ({sum(r['length'] for r in subject):,} kalıntı) bu koşu için "
                 f"kuruldu; NCBI nr üzerinde hesaplanmış E-değerleriyle karşılaştırılamaz.")
    if shaped["dropped_by_filter"]:
        notes.append(f"{shaped['dropped_by_filter']} isabet, verdiğiniz kimlik/kapsama eşiklerinin altında "
                     "kaldığı için listede yok; BLAST onları bulmuştu.")
    for risk, note in zip(risks, notes):
        risk["message"] = note
    return risks, notes


# ------------------------------------------------------------------------------------- tool
class BlastTool(NativeTool):
    method = ("Local NCBI BLAST+ search against a database built in the job directory from the user's own "
              "'subject' FASTA (makeblastdb + blastn/blastp, tabular -outfmt 6). Every reported hit is "
              "re-counted from BLAST's own alignment strings and checked against the input residues at the "
              "reported coordinates; remote modes are refused and usage reporting is disabled.")
    references = [
        "Altschul SF, Gish W, Miller W, Myers EW, Lipman DJ (1990) Basic local alignment search tool. "
        "J. Mol. Biol. 215(3):403-410. doi:10.1016/S0022-2836(05)80360-2",
        "Altschul SF, Madden TL, Schäffer AA, Zhang J, Zhang Z, Miller W, Lipman DJ (1997) Gapped BLAST and "
        "PSI-BLAST: a new generation of protein database search programs. Nucleic Acids Res. 25(17):3389-3402. "
        "doi:10.1093/nar/25.17.3389",
        "Camacho C, Coulouris G, Avagyan V, Ma N, Papadopoulos J, Bealer K, Madden TL (2009) BLAST+: "
        "architecture and applications. BMC Bioinformatics 10:421. doi:10.1186/1471-2105-10-421",
        "Zhang Z, Schwartz S, Wagner L, Miller W (2000) A greedy algorithm for aligning DNA sequences. "
        "J. Comput. Biol. 7(1-2):203-214. doi:10.1089/10665270050081478 (megablast)",
        "Karlin S, Altschul SF (1990) Methods for assessing the statistical significance of molecular sequence "
        "features by using general scoring schemes. PNAS 87(6):2264-2268. doi:10.1073/pnas.87.6.2264 (E-value)",
        "NCBI (2023) BLAST+ usage reporting and how to opt out. NCBI Book NBK569851 — the reason this "
        "interface always sets BLAST_USAGE_REPORT=false.",
    ]
    validation = {
        "oracle": "BLAST+ itself is the reference implementation; every HSP it reports is re-counted here "
                  "from its own alignment strings and checked against the input residues at the reported "
                  "coordinates (exact letter equality, reverse complement for minus-strand hits), with "
                  "Biopython 1.85 as the independent reverse-complement and slicing reference in the tests",
        "golden": "references/golden/native/blast_recount.json",
        "test": "tests/test_native_blast.py",
    }
    spec = ToolSpec(
        id="native.blast", name="blast", version="1.0.0", suite="LocalBench native",
        purpose="Search sequences against a local BLAST database built from your own sequences",
        backend="python:localbench.native.blast",
        params=[
            Param("query", "sequence", label="Query sequences (FASTA)", required=True, level="parameter",
                  formats=["fasta"], help="What you are looking for: up to 50 sequences"),
            Param("subject", "sequence", label="Database sequences (FASTA)", required=True,
                  level="parameter", formats=["fasta"],
                  help="What is searched: the database is built from these sequences in the job directory"),
            Param("program", "choice", label="Program", default="auto", level="standard",
                  choices=[["auto", "Otomatik (alfabeden)"], ["blastn", "blastn (nükleotid)"],
                           ["blastp", "blastp (protein)"]]),
            Param("task", "choice", label="blastn task", default="auto", level="standard",
                  choices=[["auto", "Otomatik (kısa sorguda blastn-short)"], ["megablast", "megablast"],
                           ["dc-megablast", "dc-megablast"], ["blastn", "blastn"],
                           ["blastn-short", "blastn-short"]],
                  help="Only used by blastn; blastp always runs the blastp task"),
            Param("evalue", "float", label="E-value threshold", default=1e-5, minimum=1e-200, maximum=1e6,
                  level="standard"),
            Param("max_targets", "integer", label="Max targets per query", default=50, minimum=1,
                  maximum=500, level="standard"),
            Param("min_identity", "float", label="Minimum identity (%)", default=0.0, minimum=0.0,
                  maximum=100.0, level="additional"),
            Param("min_coverage", "float", label="Minimum query coverage (%)", default=0.0, minimum=0.0,
                  maximum=100.0, level="additional"),
            Param("word_size", "integer", label="Word size (0 = program default)", default=0, minimum=0,
                  maximum=64, level="advanced"),
            Param("strand", "choice", label="Strand (blastn)", default="both", level="additional",
                  choices=[["both", "Her iki iplik"], ["plus", "Yalnız artı"], ["minus", "Yalnız eksi"]]),
            Param("filter_low_complexity", "boolean", label="Mask low-complexity regions (dust/seg)",
                  default=True, level="additional"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "hits with identity, coverage, E-value, strand and the recount of each HSP"},
                 {"name": "hits.tsv", "format": "tsv", "description": "BLAST tabular output with a header"},
                 {"name": "alignments.txt", "format": "text", "description": "the reported HSP alignments"},
                 {"name": "command.txt", "format": "text",
                  "description": "the exact BLAST+ commands, version and privacy environment"}],
        resources={"timeout_s": int(TIMEOUT_S), "max_input_mb": 20, "cpu": "medium"},
        groups=["nucleotide", "protein"],
        status={"availability": "needs a local NCBI BLAST+ installation; absent is reported as 'unavailable'",
                "network": "none: -remote and -entrez_query are refused, BLAST_USAGE_REPORT=false",
                "scope": "the database is built from the given 'subject' FASTA only"},
    )

    # ------------------------------------------------------------------ contract
    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        query = parse_fasta(inputs.get("query"), "query", MAX_QUERIES, MAX_QUERY_LENGTH, MAX_QUERY_TOTAL)
        subject = parse_fasta(inputs.get("subject"), "subject", MAX_SUBJECTS, MAX_SUBJECT_LENGTH,
                              MAX_SUBJECT_TOTAL)
        cfg = parse_conditions(params, query, subject)
        warnings: list[str] = []
        if not backend.available("makeblastdb") or not backend.available(cfg["program"]):
            raise ToolError("unavailable",
                            f"NCBI BLAST+ ({cfg['program']} and makeblastdb) is not installed on this "
                            f"machine. It is public domain but is not shipped with LocalBench: install it and "
                            f"set REA_BLAST_PREFIX, or place it in references/ncbi-blast/bin.", None)
        ver = backend.version(cfg["program"])
        warnings.append(f"NCBI BLAST+ {ver or 'unknown version'}, usage reporting disabled "
                        f"(BLAST_USAGE_REPORT=false), no network mode")
        warnings.append(f"database built for this run from {len(subject)} subject sequence(s), "
                        f"{sum(r['length'] for r in subject):,} residues")
        if cfg["program"] == "blastn" and cfg["task"] in ("megablast", "dc-megablast") \
                and cfg["shortest_query"] < SHORT_QUERY:
            warnings.append(f"shortest query is {cfg['shortest_query']} nt: megablast may seed nothing, "
                            f"consider the blastn-short task")
        return ({"query": _fasta(query), "subject": _fasta(subject)}, warnings)

    def run(self, params: dict, inputs: dict) -> dict:
        query = parse_fasta(inputs.get("query"), "query", MAX_QUERIES, MAX_QUERY_LENGTH, MAX_QUERY_TOTAL)
        subject = parse_fasta(inputs.get("subject"), "subject", MAX_SUBJECTS, MAX_SUBJECT_LENGTH,
                              MAX_SUBJECT_TOTAL)
        cfg = parse_conditions(params, query, subject)
        if not backend.available("makeblastdb") or not backend.available(cfg["program"]):
            raise ToolError("unavailable",
                            f"NCBI BLAST+ ({cfg['program']} and makeblastdb) is not installed on this "
                            f"machine; nothing was searched.", None)
        raw = search(query, subject, cfg)
        shaped = shape(raw, query, subject, cfg)
        risks, notes = advise(shaped, cfg, subject)
        verified = sum(1 for h in shaped["hits"] if h["verified"])
        return {
            "program": cfg["program"],
            "task": cfg["task"],
            "db_type": cfg["db_type"],
            "blast_version": backend.version(cfg["program"]),
            "n_queries": len(query),
            "n_subjects": len(subject),
            "subject_residues": sum(r["length"] for r in subject),
            "queries": shaped["queries"],
            "hits": shaped["hits"],
            "n_hits": len(shaped["hits"]),
            "n_verified_hits": verified,
            "dropped_by_filter": shaped["dropped_by_filter"],
            "queries_without_hit": [q["id"] for q in shaped["queries"] if not q["n_hits"]],
            "conditions": cfg,
            "command": raw["command"],
            "makeblastdb_command": raw["makeblastdb"],
            "columns": raw["columns"],
            "usage_report": "disabled",
            "network": "none",
            "risks": risks,
            "advisories": notes,
            "clean": not risks,
            "n_risks": len(risks),
            "n_advisories": len(notes),
        }

    def evidence_results(self, result: dict) -> list:
        subject = (f"{result['n_queries']} query / {result['n_subjects']} subject sequences, "
                   f"{result['program']} {result['task']}")
        best = max((h["bitscore"] for h in result["hits"]), default=0.0)
        return [
            {"name": "hits", "value": result["n_hits"], "unit": "HSPs", "subject": subject},
            {"name": "verified_hits", "value": result["n_verified_hits"], "unit": "HSPs", "subject": subject},
            {"name": "queries_without_hit", "value": len(result["queries_without_hit"]), "unit": "queries",
             "subject": subject},
            {"name": "best_bitscore", "value": best, "unit": "bits", "subject": subject},
            {"name": "blast_version", "value": result.get("blast_version") or "unknown", "unit": None,
             "subject": subject},
        ]

    def table(self, result: dict) -> tuple[list, list]:
        head = ["hit", "query", "subject", "identity_percent", "alignment_length", "mismatches", "gap_opens",
                "q_start", "q_end", "s_start", "s_end", "strand", "query_coverage_percent", "evalue",
                "bitscore", "verified"]
        rows = [[h["id"], h["query"], h["subject"], h["identity"], h["length"], h["mismatches"],
                 h["gap_opens"], h["q_start"], h["q_end"], h["s_start"], h["s_end"], h["strand"],
                 h["query_coverage"], h["evalue"], h["bitscore"], "yes" if h["verified"] else "NO"]
                for h in result["hits"]]
        return head, rows

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        cols = result["columns"]
        tsv = ["# " + "\t".join(cols)]
        for h in result["hits"]:
            tsv.append("\t".join(str(x) for x in [
                h["query"], h["subject"], h["identity"], h["length"], h["mismatches"], h["gap_opens"],
                h["q_start"], h["q_end"], h["s_start"], h["s_end"], h["evalue"], h["bitscore"],
                h["query_length"], h["subject_length"]] + ([h["strand"]] if "sstrand" in cols else []) +
                [h["query_aligned"], h["subject_aligned"]]))
        aln = [f"# {result['program']} {result['task']} — {result['n_hits']} HSP"]
        for h in result["hits"]:
            marks = "".join("|" if a == b and a != "-" else " " for a, b in
                            zip(h["query_aligned"], h["subject_aligned"]))
            aln += [
                "",
                f">{h['id']}  {h['query']} ({h['q_start']}-{h['q_end']}) vs {h['subject']} "
                f"({h['s_start']}-{h['s_end']}, {h['strand']})",
                f"# identity {h['identity']}%  length {h['length']}  coverage {h['query_coverage']}%  "
                f"E {h['evalue']}  bits {h['bitscore']}  verified {'yes' if h['verified'] else 'NO'}",
                f"query   {h['query_aligned']}",
                f"        {marks}",
                f"subject {h['subject_aligned']}",
            ]
        cmd = [
            f"# NCBI BLAST+ {result.get('blast_version') or 'unknown'} — local search, no network",
            f"# usage reporting: {result['usage_report']} (BLAST_USAGE_REPORT=false)",
            "# the database was built in a temporary job directory and deleted afterwards",
            result["makeblastdb_command"],
            result["command"],
        ]
        return {"hits.tsv": "\n".join(tsv) + "\n", "alignments.txt": "\n".join(aln) + "\n",
                "command.txt": "\n".join(cmd) + "\n"}

    def estimate_mem_mb(self, inputs: dict) -> float:
        total = sum(len(v) for v in inputs.values())
        return round(96.0 + total * 8 / 2**20, 1)


TOOL = BlastTool()
