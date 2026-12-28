"""Progressive multiple sequence alignment, standard library only.

What this is
------------
A classic three-stage progressive aligner, written out rather than imported because LocalBench ships as a
portable offline folder and MAFFT/MUSCLE/Clustal are external binaries (and Clustal Omega is GPL):

1. **Distances.** Either a k-tuple distance (Wilbur & Lipman 1983, the fast route Clustal uses for its guide
   tree) or, when the input is small enough, the identity of a full pairwise alignment of every pair.
2. **Guide tree.** UPGMA (Sokal & Michener 1958) over that distance matrix, with ties broken by index so the
   same input always gives the same tree. The tree is reported as Newick.
3. **Progressive alignment.** The tree is walked from the closest pair outward and the two alignments at each
   node are joined with one affine-gap dynamic programme over *profiles* (Feng & Doolittle 1987; Higgins &
   Sharp 1988). Gaps already placed are never re-opened ("once a gap, always a gap"), which is the defining
   approximation of progressive alignment and the reason the result is a good alignment, not a proven optimal
   one.

The same Gotoh (1982) recursion runs for a pair of single sequences and for a pair of profiles: a profile
column scores against another profile column as the average substitution score over all non-gap residue
pairs. That shared kernel is what makes the engine checkable - with one sequence on each side the dynamic
programme must reproduce the optimal pairwise score, and every run verifies exactly that against Biopython's
``PairwiseAligner`` (see ``localbench.crosscheck.msa``).

What is claimed and what is not
-------------------------------
* Claimed: each input sequence appears in the output unchanged once its gaps are removed; the pairwise
  kernel is optimal under the stated scoring scheme; the guide tree, the merge order and the sum-of-pairs
  score are reported, so the result can be reproduced and criticised.
* Not claimed: that this is the best multiple alignment under sum-of-pairs (that problem is NP-hard), that it
  matches MAFFT/MUSCLE/Clustal column for column, or that the column symbols are Clustal's. There is no
  iterative refinement, no consistency (T-Coffee) step, no structure or profile-HMM information and no
  sequence weighting: a badly skewed input set (ten near-identical sequences and one outlier) is aligned as
  the tree dictates, with the outlier joined last.

Scoring data: the BLOSUM matrices are NCBI's published tables (public domain, Henikoff & Henikoff 1992) in
``data/substitution_matrices.json``; nucleotide scoring is a flat match/mismatch pair. Scores are kept in
integers scaled by %d (SCALE) so that profile averages stay exact and the traceback is deterministic.
"""
from __future__ import annotations

import json
import pathlib

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError

DATA = pathlib.Path(__file__).with_name("data") / "substitution_matrices.json"
_RAW = json.loads(DATA.read_text(encoding="utf-8"))
MATRICES: dict[str, dict] = _RAW["matrices"]
MATRIX_NAMES = sorted(MATRICES)
MATRIX_SOURCE = _RAW["source"]

SCALE = 1000                    # profile column scores are averages; kept as integers scaled by this
__doc__ = __doc__ % SCALE

SEQ_TYPES = ("auto", "dna", "protein")
DISTANCES = ("kmer", "alignment")
GAP = "-"
NT_ALPHABET = set("ACGTUN")
NT_AMBIG = set("RYSWKMBDHVN")
AA_ALPHABET = set("ACDEFGHIKLMNPQRSTVWY")
AA_EXTRA = set("BZXJOU*")

MIN_SEQUENCES = 2
MAX_SEQUENCES = 50
MAX_LENGTH = 2000               # residues per sequence
# Measured on this engine: the pure-Python Gotoh fills about one million cells per second, so one merge of
# 2000 x 2000 takes roughly 4 s and the whole-run budget is about a minute - inside the tool's 600 s timeout
# with room for a slow machine.
MAX_CELLS = 4_000_000           # per merge (the longest profile pair)
MAX_TOTAL_CELLS = 60_000_000    # whole run, so 50 short sequences and 3 long ones are both allowed
MAX_ALIGNMENT_CELLS = 5_000_000  # sequences x columns in the result
KMER_DNA, KMER_PROTEIN = 4, 3


# --------------------------------------------------------------------------------- input
def parse_fasta(text: str, field: str = "sequences") -> list[dict]:
    """FASTA (or one bare sequence per line) -> records. Gaps in the input are removed: this tool makes the
    alignment, so a previously aligned file is realigned from its residues."""
    raw = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise ToolError("invalid_input", "input 'sequences' (FASTA) is required", field)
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
        r["label"] = r["name"].split()[0]
        r["id"] = f"S{i}"
        r["sequence"] = r["sequence"].replace(GAP, "").replace(".", "")
        r["length"] = len(r["sequence"])
    if len(recs) < MIN_SEQUENCES:
        raise ToolError("invalid_input", f"at least {MIN_SEQUENCES} sequences are needed for an alignment; "
                                        f"{len(recs)} given", field)
    if len(recs) > MAX_SEQUENCES:
        raise ToolError("resource", f"{len(recs)} sequences given; at most {MAX_SEQUENCES} are aligned", field)
    for r in recs:
        if not r["length"]:
            raise ToolError("invalid_input", f"sequence '{r['label']}' is empty", field)
        if r["length"] > MAX_LENGTH:
            raise ToolError("resource", f"sequence '{r['label']}' is {r['length']} residues; the limit is "
                                        f"{MAX_LENGTH:,}", field)
    if len({r["label"] for r in recs}) != len(recs):
        raise ToolError("invalid_input", "two sequences share the same name; names are used to report the "
                                        "alignment", field)
    return recs


def detect_type(recs: list[dict]) -> str:
    """'dna' when every record is at least 90 % plain nucleotide letters, else 'protein'."""
    for r in recs:
        seq = r["sequence"]
        nt = sum(1 for c in seq if c in NT_ALPHABET or c in NT_AMBIG)
        if nt * 10 < len(seq) * 9:
            return "protein"
    return "dna"


def _int(params: dict, key: str, default: int, lo: int, hi: int) -> int:
    v = params.get(key, default)
    if v is None or v == "":
        v = default
    try:
        n = int(v)
        if int(v) != float(v):
            raise ValueError
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{key} must be a whole number", key)
    if n < lo or n > hi:
        raise ToolError("invalid_parameter", f"{key} must be between {lo} and {hi}", key)
    return n


def parse_conditions(params: dict, recs: list[dict]) -> dict:
    seq_type = str(params.get("seq_type", "auto") or "auto").strip().lower()
    if seq_type not in SEQ_TYPES:
        raise ToolError("invalid_parameter", f"seq_type must be one of {', '.join(SEQ_TYPES)}", "seq_type")
    resolved = detect_type(recs) if seq_type == "auto" else seq_type
    matrix = str(params.get("matrix", "BLOSUM62") or "BLOSUM62").strip().upper()
    if matrix not in MATRICES:
        raise ToolError("invalid_parameter", f"matrix must be one of {', '.join(MATRIX_NAMES)}", "matrix")
    distance = str(params.get("distance", "kmer") or "kmer").strip().lower()
    if distance not in DISTANCES:
        raise ToolError("invalid_parameter", f"distance must be one of {', '.join(DISTANCES)}", "distance")
    cfg = {
        "seq_type": resolved, "seq_type_requested": seq_type, "matrix": matrix, "distance": distance,
        "match": _int(params, "match", 5, 1, 100),
        "mismatch": _int(params, "mismatch", -4, -100, -1),
        "gap_open": _int(params, "gap_open", -11 if resolved == "protein" else -10, -200, -1),
        "gap_extend": _int(params, "gap_extend", -1, -50, -1),
    }
    # The three-matrix affine recursion never goes straight from an insertion run into a deletion run, so a
    # gap pair must not be cheaper than the worst aligned column it would replace; otherwise this engine
    # would silently return a sub-optimal score (the same guard as localbench.native.align).
    worst = cfg["mismatch"] if resolved == "dna" else min(_matrix_scores(matrix))
    if cfg["gap_open"] + cfg["gap_extend"] > worst:
        raise ToolError("invalid_parameter",
                        f"gap_open + gap_extend ({cfg['gap_open'] + cfg['gap_extend']}) must not be lighter "
                        f"than the worst aligned column ({worst}); with a gap that cheap the affine model's "
                        "ban on adjacent insertion+deletion would change the optimum", "gap_open")
    total = 0
    lengths = sorted(r["length"] for r in recs)
    if lengths[-1] * lengths[-1] > MAX_CELLS:
        raise ToolError("resource", f"the longest sequence ({lengths[-1]} residues) needs "
                                    f"{lengths[-1] ** 2:,} dynamic-programming cells per merge; the limit is "
                                    f"{MAX_CELLS:,}", "sequences")
    for i in range(1, len(lengths)):
        total += lengths[-1] * lengths[i]
    if total > MAX_TOTAL_CELLS:
        raise ToolError("resource", f"this set needs about {total:,} dynamic-programming cells; the limit is "
                                    f"{MAX_TOTAL_CELLS:,}. Align fewer or shorter sequences.", "sequences")
    cfg["estimated_cells"] = total
    return cfg


def _matrix_scores(name: str) -> list[int]:
    m = MATRICES[name]
    letters = [c for c in m["alphabet"] if c != "*"]
    return [m["scores"][a + b] for a in letters for b in letters]


# --------------------------------------------------------------------------------- scoring
def substitution(cfg: dict):
    """Return ``(sub, letters)``: a dict-of-dicts scoring table (scaled by SCALE) and its alphabet.

    Unknown letters are mapped onto the matrix' own wildcard (``X`` for protein, ``N`` for nucleotide), so a
    sequence with a rare symbol is aligned instead of refused, and the mapping is reported.
    """
    if cfg["seq_type"] == "dna":
        letters = sorted(NT_ALPHABET | NT_AMBIG)
        # An ambiguous base scores 0 against everything, itself included: 'N' means the caller could not
        # decide, so neither a match nor a mismatch may be claimed there (the same reading as localbench.native.align
        # and localbench.native.restriction's conservative one).
        sub = {a: {b: (0 if (a in NT_AMBIG or b in NT_AMBIG)
                       else (cfg["match"] if a == b else cfg["mismatch"]) * SCALE)
                   for b in letters} for a in letters}
        for a, b in (("T", "U"), ("U", "T")):      # the same base, written for RNA
            sub[a][b] = cfg["match"] * SCALE
        return sub, set(letters)
    m = MATRICES[cfg["matrix"]]
    letters = [c for c in m["alphabet"]]
    sub = {a: {b: m["scores"][a + b] * SCALE for b in letters} for a in letters}
    return sub, set(letters)


def canonical(seq: str, letters: set, seq_type: str) -> str:
    wild = "N" if seq_type == "dna" else "X"
    return "".join(c if c in letters else wild for c in seq)


# --------------------------------------------------------------------------------- distances
def kmer_distance(a: str, b: str, k: int) -> float:
    """1 - (shared k-tuples / possible shared k-tuples), counted with multiplicity (Wilbur & Lipman 1983)."""
    if len(a) < k or len(b) < k:
        return 1.0
    ca: dict[str, int] = {}
    for i in range(len(a) - k + 1):
        ca[a[i:i + k]] = ca.get(a[i:i + k], 0) + 1
    cb: dict[str, int] = {}
    for i in range(len(b) - k + 1):
        cb[b[i:i + k]] = cb.get(b[i:i + k], 0) + 1
    shared = sum(min(v, cb[key]) for key, v in ca.items() if key in cb)
    possible = min(len(a) - k + 1, len(b) - k + 1)
    return round(1.0 - shared / possible, 6)


def distance_matrix(recs: list[dict], cfg: dict, sub: dict) -> tuple[list[list[float]], list[dict]]:
    """Pairwise distances plus, for the 'alignment' route, the pairwise alignments they came from."""
    n = len(recs)
    dist = [[0.0] * n for _ in range(n)]
    pairs: list[dict] = []
    k = KMER_DNA if cfg["seq_type"] == "dna" else KMER_PROTEIN
    for i in range(n):
        for j in range(i + 1, n):
            a, b = recs[i]["canonical"], recs[j]["canonical"]
            if cfg["distance"] == "kmer":
                d = kmer_distance(a, b, k)
            else:
                res = align_profiles([a], [b], cfg, sub)
                ident = identity_percent(res["aligned"][0], res["aligned"][1])
                d = round(1.0 - ident / 100.0, 6)
                pairs.append({"i": recs[i]["id"], "j": recs[j]["id"], "score": res["score"] / SCALE,
                              "identity_percent": ident})
            dist[i][j] = dist[j][i] = d
    return dist, pairs


# --------------------------------------------------------------------------------- guide tree
def upgma(dist: list[list[float]], labels: list[str]) -> dict:
    """UPGMA over ``dist``; returns ``{"newick", "merges", "root"}``.

    Each merge records the two *node names* it joined (``S#`` for an input sequence, ``N#`` for an earlier
    merge), which is also the order the progressive stage walks. Ties go to the pair that comes first in the
    input, so the same input always gives the same tree.
    """
    n = len(labels)
    active = list(range(n))
    size = {i: 1 for i in range(n)}
    height = {i: 0.0 for i in range(n)}
    name = {i: labels[i] for i in range(n)}
    newick = {i: labels[i] for i in range(n)}
    d = {(i, j): dist[i][j] for i in range(n) for j in range(n) if i != j}
    merges: list[dict] = []
    nxt = n
    while len(active) > 1:
        best = None
        for x in range(len(active)):
            for y in range(x + 1, len(active)):
                i, j = active[x], active[y]
                v = d[(i, j)]
                if best is None or v < best[0] - 1e-12:
                    best = (v, i, j)
        v, i, j = best
        h = v / 2.0
        node = f"N{len(merges) + 1}"
        merges.append({"node": node, "left": name[i], "right": name[j], "distance": round(v, 6),
                       "height": round(h, 6), "left_size": size[i], "right_size": size[j]})
        name[nxt] = node
        newick[nxt] = (f"({newick[i]}:{round(max(h - height[i], 0.0), 6)},"
                       f"{newick[j]}:{round(max(h - height[j], 0.0), 6)})")
        size[nxt] = size[i] + size[j]
        height[nxt] = h
        for other in active:
            if other in (i, j):
                continue
            mixed = (d[(i, other)] * size[i] + d[(j, other)] * size[j]) / (size[i] + size[j])
            d[(nxt, other)] = d[(other, nxt)] = mixed
        active = [a for a in active if a not in (i, j)] + [nxt]
        nxt += 1
    root = active[0]
    return {"newick": newick[root] + ";", "merges": merges, "root": name[root]}


# --------------------------------------------------------------------------------- profile alignment
def _profile_columns(rows: list[str]) -> tuple[list[list[tuple[str, int]]], list[int]]:
    """Per column: the (letter, count) pairs of its non-gap residues and how many there are."""
    width = len(rows[0])
    cols, nong = [], []
    for c in range(width):
        counts: dict[str, int] = {}
        for r in rows:
            ch = r[c]
            if ch != GAP:
                counts[ch] = counts.get(ch, 0) + 1
        items = sorted(counts.items())
        cols.append(items)
        nong.append(sum(counts.values()))
    return cols, nong


def align_profiles(a_rows: list[str], b_rows: list[str], cfg: dict, sub: dict) -> dict:
    """Join two alignments with one affine-gap (Gotoh) dynamic programme over profile columns.

    A column pair scores as the mean substitution score of its non-gap residue pairs (a column of pure gaps
    scores 0 against anything). Gap penalties are charged once per column of the growing alignment, not per
    sequence in it - the standard progressive simplification, and the reason a gap inside a large profile
    costs the same as a gap inside a single sequence.

    Returns ``{"aligned", "score", "columns", "ties"}``: ``aligned`` holds the rows of ``a_rows`` followed by
    the rows of ``b_rows``, all padded to the same width.
    """
    acols, anon = _profile_columns(a_rows)
    bcols, bnon = _profile_columns(b_rows)
    la, lb = len(acols), len(bcols)
    if la * lb > MAX_CELLS:
        raise ToolError("resource", f"this merge needs {la * lb:,} dynamic-programming cells; the limit is "
                                    f"{MAX_CELLS:,}", "sequences")
    go, ge = cfg["gap_open"] * SCALE, cfg["gap_extend"] * SCALE
    neg = -(1 << 50)

    # score row cache: for each letter, its score against every column of B (scaled sums, not yet averaged)
    bscore: dict[str, list[int]] = {}
    for x in sorted({ch for col in acols for ch, _ in col}):
        row_sub = sub[x]
        bscore[x] = [sum(row_sub[y] * cnt for y, cnt in col) for col in bcols]

    m_prev = [neg] * (lb + 1)
    x_prev = [neg] * (lb + 1)       # gap in B (consumes a column of A)
    y_prev = [neg] * (lb + 1)       # gap in A (consumes a column of B)
    m_prev[0] = 0
    for j in range(1, lb + 1):
        y_prev[j] = go if j == 1 else y_prev[j - 1] + ge
    tb_m = bytearray((la + 1) * (lb + 1))
    tb_x = bytearray((la + 1) * (lb + 1))
    tb_y = bytearray((la + 1) * (lb + 1))
    _DIAG, _FROM_X, _FROM_Y = 1, 2, 3
    for i in range(1, la + 1):
        acol, an = acols[i - 1], anon[i - 1]
        m_cur = [neg] * (lb + 1)
        x_cur = [neg] * (lb + 1)
        y_cur = [neg] * (lb + 1)
        x_cur[0] = go if i == 1 else x_prev[0] + ge
        tb_x[i * (lb + 1)] = _FROM_X if i > 1 else _DIAG
        # mean substitution score of this column of A against every column of B
        if an:
            acc = [0] * lb
            for ch, cnt in acol:
                row = bscore[ch]
                for j in range(lb):
                    acc[j] += row[j] * cnt
            srow = [acc[j] // (an * bnon[j]) if bnon[j] else 0 for j in range(lb)]
        else:
            srow = [0] * lb
        base = i * (lb + 1)
        prev_base = (i - 1) * (lb + 1)
        for j in range(1, lb + 1):
            s = srow[j - 1]
            dm, dx, dy = m_prev[j - 1], x_prev[j - 1], y_prev[j - 1]
            if dm >= dx and dm >= dy:
                m_cur[j], tb_m[base + j] = dm + s, _DIAG
            elif dx >= dy:
                m_cur[j], tb_m[base + j] = dx + s, _FROM_X
            else:
                m_cur[j], tb_m[base + j] = dy + s, _FROM_Y
            open_x, ext_x = m_prev[j] + go, x_prev[j] + ge
            if open_x >= ext_x:
                x_cur[j], tb_x[base + j] = open_x, _DIAG
            else:
                x_cur[j], tb_x[base + j] = ext_x, _FROM_X
            open_y, ext_y = m_cur[j - 1] + go, y_cur[j - 1] + ge
            if open_y >= ext_y:
                y_cur[j], tb_y[base + j] = open_y, _DIAG
            else:
                y_cur[j], tb_y[base + j] = ext_y, _FROM_Y
        m_prev, x_prev, y_prev = m_cur, x_cur, y_cur
    best = max(m_prev[lb], x_prev[lb], y_prev[lb])
    ties = sum(1 for v in (m_prev[lb], x_prev[lb], y_prev[lb]) if v == best)
    state = "M" if m_prev[lb] == best else ("X" if x_prev[lb] == best else "Y")

    # traceback: build the two gap patterns, then pad every row with them
    i, j = la, lb
    pat_a: list[bool] = []          # True where a column of A is consumed
    pat_b: list[bool] = []
    while i > 0 or j > 0:
        if i == 0:
            pat_a.append(False), pat_b.append(True)
            j -= 1
            continue
        if j == 0:
            pat_a.append(True), pat_b.append(False)
            i -= 1
            continue
        code = (tb_m if state == "M" else tb_x if state == "X" else tb_y)[i * (lb + 1) + j]
        if state == "M":
            pat_a.append(True), pat_b.append(True)
            i, j = i - 1, j - 1
            state = "M" if code == _DIAG else ("X" if code == _FROM_X else "Y")
        elif state == "X":
            pat_a.append(True), pat_b.append(False)
            i -= 1
            state = "M" if code == _DIAG else "X"
        else:
            pat_a.append(False), pat_b.append(True)
            j -= 1
            state = "M" if code == _DIAG else "Y"
    pat_a.reverse(), pat_b.reverse()

    def pad(rows: list[str], pattern: list[bool]) -> list[str]:
        out = []
        for r in rows:
            buf, k = [], 0
            for take in pattern:
                if take:
                    buf.append(r[k])
                    k += 1
                else:
                    buf.append(GAP)
            out.append("".join(buf))
        return out

    aligned = pad(a_rows, pat_a) + pad(b_rows, pat_b)
    return {"aligned": aligned, "score": best, "columns": len(pat_a), "ties": ties}


def pairwise_score(a: str, b: str, cfg: dict, sub: dict) -> int:
    """The engine's own optimal global score for two bare sequences, in matrix units (not scaled)."""
    res = align_profiles([a], [b], cfg, sub)
    return res["score"] // SCALE


# --------------------------------------------------------------------------------- the alignment itself
def identity_percent(a: str, b: str) -> float:
    """Identical columns as a percentage of the columns where both rows have a residue."""
    both = ident = 0
    for x, y in zip(a, b):
        if x == GAP or y == GAP:
            continue
        both += 1
        if x == y:
            ident += 1
    return round(ident * 100.0 / both, 2) if both else 0.0


def column_symbols(rows: list[str], cfg: dict, sub: dict) -> str:
    """LocalBench's own column marks (deliberately not Clustal's groups).

    ``*`` every sequence has the same residue; ``:`` every residue pair in the column scores above zero;
    ``.`` every pair scores zero or better; a space means the column has a gap or a negative pair. Clustal's
    ``:``/``.`` stand for its own strong/weak group lists, which are not used here.
    """
    out = []
    for c in range(len(rows[0])):
        col = [r[c] for r in rows]
        res = [ch for ch in col if ch != GAP]
        if len(res) != len(col) or not res:
            out.append(" ")
            continue
        if len(set(res)) == 1:
            out.append("*")
            continue
        scores = [sub[x][y] for i, x in enumerate(res) for y in res[i + 1:]]
        if all(s > 0 for s in scores):
            out.append(":")
        elif all(s >= 0 for s in scores):
            out.append(".")
        else:
            out.append(" ")
    return "".join(out)


def consensus(rows: list[str], threshold: float = 50.0) -> str:
    """Majority residue per column, lower-cased when it is below ``threshold`` %, ``-`` for a gap majority."""
    n = len(rows)
    out = []
    for c in range(len(rows[0])):
        counts: dict[str, int] = {}
        for r in rows:
            counts[r[c]] = counts.get(r[c], 0) + 1
        ch, cnt = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        if ch == GAP:
            out.append(GAP)
        else:
            out.append(ch if cnt * 100.0 / n >= threshold else ch.lower())
    return "".join(out)


def sum_of_pairs(rows: list[str], cfg: dict, sub: dict) -> int:
    """Sum-of-pairs score of the finished alignment, in matrix units, with affine gaps per row pair."""
    go, ge = cfg["gap_open"], cfg["gap_extend"]
    total = 0
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            in_gap = False
            for x, y in zip(a, b):
                if x == GAP and y == GAP:
                    in_gap = False
                    continue
                if x == GAP or y == GAP:
                    total += ge if in_gap else go
                    in_gap = True
                else:
                    total += sub[x][y] // SCALE
                    in_gap = False
    return total


def align(recs: list[dict], cfg: dict, sub: dict) -> dict:
    """Run the three stages and return everything needed to report and reproduce the alignment."""
    dist, pairs = distance_matrix(recs, cfg, sub)
    tree = upgma(dist, [r["id"] for r in recs])
    groups: dict[str, list[tuple[str, str]]] = {r["id"]: [(r["id"], r["canonical"])] for r in recs}
    steps = []
    for mg in tree["merges"]:
        left, right = groups.pop(mg["left"]), groups.pop(mg["right"])
        res = align_profiles([s for _, s in left], [s for _, s in right], cfg, sub)
        ids = [i for i, _ in left] + [i for i, _ in right]
        groups[mg["node"]] = list(zip(ids, res["aligned"]))
        steps.append({"node": mg["node"], "left": mg["left"], "right": mg["right"],
                      "left_size": mg["left_size"], "right_size": mg["right_size"],
                      "distance": mg["distance"], "columns": res["columns"],
                      "score": res["score"] / SCALE, "ties": res["ties"]})
    final = groups[tree["root"]]
    by_id = dict(final)
    rows = [by_id[r["id"]] for r in recs]
    return {"rows": rows, "dist": dist, "tree": tree, "steps": steps, "pairs": pairs}


# --------------------------------------------------------------------------------- advisories
def advise(recs: list[dict], rows: list[str], cfg: dict, idents: list[list[float]]) -> tuple[list, list]:
    """Machine-readable risks plus one Turkish sentence each, in the same order."""
    risks, notes = [], []
    n = len(rows)
    flat = [idents[i][j] for i in range(n) for j in range(i + 1, n)]
    worst = min(flat) if flat else 100.0
    if worst < 30.0:
        risks.append({"type": "twilight_zone", "severity": "high", "value": worst})
        notes.append(f"En düşük ikili kimlik %{worst:.1f}. %25-30 altındaki benzerlikte progressive hizalama "
                     "artık güvenilir değildir (\"alacakaranlık bölgesi\", Rost 1999): sütunlar hizalamanın "
                     "kendi kararıdır, homoloji kanıtı değildir.")
    width = len(rows[0]) if rows else 0
    longest = max((r["length"] for r in recs), default=0)
    if width > longest * 2 and longest:
        risks.append({"type": "gap_inflation", "severity": "medium", "value": width})
        notes.append(f"Hizalama {width} sütun; en uzun dizi {longest} kalıntı. Uzunluk iki katından fazla "
                     "şişmiş: diziler muhtemelen aynı bölgeyi paylaşmıyor ya da boşluk cezası çok düşük.")
    gappy = sum(1 for c in range(width) if sum(1 for r in rows if r[c] == GAP) * 2 > n)
    if width and gappy * 2 > width:
        risks.append({"type": "mostly_gaps", "severity": "medium", "value": gappy})
        notes.append(f"{gappy}/{width} sütunda dizilerin yarısından fazlası boşluk. Böyle bir hizalamadan "
                     "korunma (conservation) puanı çıkarmak yanıltıcıdır.")
    lengths = sorted(r["length"] for r in recs)
    if lengths[0] * 2 < lengths[-1]:
        risks.append({"type": "length_spread", "severity": "low", "value": lengths[-1] - lengths[0]})
        notes.append(f"En kısa dizi {lengths[0]}, en uzun {lengths[-1]} kalıntı. Global hizalama uçlardaki "
                     "boşlukları da cezalandırır; kısa parçalar için yerel arama (BLAST) daha doğru olur.")
    if cfg["distance"] == "kmer":
        notes.append("Kılavuz ağaç k-tuple (k-mer) mesafesinden kuruldu; bu hızlı bir yaklaşıklıktır. "
                     "\"Hizalama mesafesi\" seçeneği her çifti baştan hizalar ve ağacı daha sağlam kurar.")
    notes.append("Progressive hizalama erken verilen bir boşluğu geri almaz; sonuç iyi bir hizalamadır, "
                 "kanıtlanmış en iyi hizalama değildir. Yinelemeli iyileştirme (MUSCLE/MAFFT) ve tutarlılık "
                 "(T-Coffee) adımları bu pakette yoktur.")
    # Each flagged risk carries its own sentence as well, so a reader of 'risks' alone (the panel's table,
    # another tool) never sees a flag without its explanation. The notes list keeps the general remarks too.
    for risk, note in zip(risks, notes):
        risk["message"] = note
    return risks, notes


# --------------------------------------------------------------------------------- tool
class MsaTool(NativeTool):
    method = ("progressive multiple sequence alignment: k-tuple or alignment distances, UPGMA guide tree, "
              "affine-gap (Gotoh) profile-profile dynamic programming")
    references = [
        "Needleman SB, Wunsch CD (1970) A general method applicable to the search for similarities in the "
        "amino acid sequence of two proteins. J. Mol. Biol. 48(3):443-453. doi:10.1016/0022-2836(70)90057-4",
        "Gotoh O (1982) An improved algorithm for matching biological sequences. J. Mol. Biol. 162(3):705-708. "
        "doi:10.1016/0022-2836(82)90398-9",
        "Feng DF, Doolittle RF (1987) Progressive sequence alignment as a prerequisite to correct phylogenetic "
        "trees. J. Mol. Evol. 25(4):351-360. doi:10.1007/BF02603120",
        "Higgins DG, Sharp PM (1988) CLUSTAL: a package for performing multiple sequence alignment on a "
        "microcomputer. Gene 73(1):237-244. doi:10.1016/0378-1119(88)90330-7",
        "Wilbur WJ, Lipman DJ (1983) Rapid similarity searches of nucleic acid and protein data banks. "
        "PNAS 80(3):726-730. doi:10.1073/pnas.80.3.726",
        "Sokal RR, Michener CD (1958) A statistical method for evaluating systematic relationships. "
        "Univ. Kansas Sci. Bull. 38:1409-1438. (UPGMA)",
        "Henikoff S, Henikoff JG (1992) Amino acid substitution matrices from protein blocks. "
        "PNAS 89(22):10915-10919. doi:10.1073/pnas.89.22.10915",
        "Rost B (1999) Twilight zone of protein sequence alignments. Protein Eng. 12(2):85-94. "
        "doi:10.1093/protein/12.2.85",
    ]
    validation = {"oracle": "Bio.Align.PairwiseAligner (global, affine) on every leaf pair; the progressive "
                            "result itself has no oracle in this package",
                  "golden": "references/golden/native/msa_biopython.json",
                  "test": "tests/test_native_msa.py"}
    spec = ToolSpec(
        id="native.msa", name="msa", version="1.0.0", suite="LocalBench native",
        purpose="Align 2-%d sequences with a progressive aligner (guide tree + profile alignment)" % MAX_SEQUENCES,
        backend="python:localbench.native.msa",
        params=[
            Param("sequences", "sequence", label="Sequences (multi-FASTA, 2-%d records)" % MAX_SEQUENCES,
                  required=True, level="parameter", multiple=True, formats=["fasta"],
                  help="Gaps in the input are removed: this tool builds the alignment from the residues"),
            Param("seq_type", "choice", label="Sequence type", default="auto", level="standard",
                  choices=[["auto", "Detect"], ["dna", "Nucleotide"], ["protein", "Protein"]]),
            Param("matrix", "choice", label="Substitution matrix (protein)", default="BLOSUM62",
                  level="standard", condition="seq_type != dna", depends_on=["seq_type"],
                  choices=[[n, n] for n in MATRIX_NAMES]),
            Param("match", "integer", label="Match (nucleotide)", default=5, minimum=1, maximum=100,
                  level="standard", condition="seq_type != protein", depends_on=["seq_type"]),
            Param("mismatch", "integer", label="Mismatch (nucleotide)", default=-4, minimum=-100, maximum=-1,
                  level="standard", condition="seq_type != protein", depends_on=["seq_type"]),
            Param("gap_open", "integer", label="Gap open", default=-11, minimum=-200, maximum=-1,
                  level="standard", help="Cost of the first position of a gap (nucleotide default -10)"),
            Param("gap_extend", "integer", label="Gap extend", default=-1, minimum=-50, maximum=-1,
                  level="standard"),
            Param("distance", "choice", label="Guide-tree distances", default="kmer", level="additional",
                  choices=[["kmer", "k-tuple (fast)"], ["alignment", "Full pairwise alignment (slower)"]]),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "alignment, guide tree, identity matrix, merge steps, advisories"},
                 {"name": "alignment.fasta", "format": "fasta", "description": "aligned FASTA"},
                 {"name": "alignment.txt", "format": "text", "description": "blocked alignment with marks"},
                 {"name": "tree.nwk", "format": "text", "description": "guide tree (Newick)"},
                 {"name": "identity.csv", "format": "csv", "description": "pairwise identity matrix"}],
        resources={"timeout_s": 600, "max_input_mb": 20, "cpu": "high"},
        groups=["alignment"],
        status={"pairwise_kernel": "cross-checked against Bio.Align.PairwiseAligner on every run",
                "progressive_result": "no oracle in this package: reported as a good alignment, not optimal"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        recs = parse_fasta(inputs.get("sequences"))
        cfg = parse_conditions(params, recs)
        sub, letters = substitution(cfg)
        warnings = []
        if cfg["seq_type_requested"] == "auto":
            warnings.append(f"sequence type detected as {cfg['seq_type']}")
        unknown = sorted({c for r in recs for c in r["sequence"]} - letters)
        if unknown:
            wild = "N" if cfg["seq_type"] == "dna" else "X"
            warnings.append(f"letters not in the scoring table ({''.join(unknown)}) are scored as '{wild}'")
        if cfg["seq_type"] == "protein" and any("U" in r["sequence"] for r in recs):
            warnings.append("'U' (selenocysteine) has no row in the BLOSUM tables and is scored as 'X'")
        if cfg["distance"] == "alignment":
            warnings.append(f"{len(recs) * (len(recs) - 1) // 2} pairwise alignments are computed for the "
                            "guide tree; this is the slow route")
        norm = "".join(f">{r['name']}\n{r['sequence']}\n" for r in recs)
        return {"sequences": norm}, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        recs = parse_fasta(inputs["sequences"])
        cfg = parse_conditions(params, recs)
        sub, letters = substitution(cfg)
        for r in recs:
            r["canonical"] = canonical(r["sequence"], letters, cfg["seq_type"])
        n = len(recs)
        out = align(recs, cfg, sub)
        rows = out["rows"]
        width = len(rows[0])
        if n * width > MAX_ALIGNMENT_CELLS:
            raise ToolError("resource", f"the alignment is {n} x {width} = {n * width:,} cells; the limit is "
                                        f"{MAX_ALIGNMENT_CELLS:,}", "sequences")
        # every input must come back unchanged once its gaps are removed: the one invariant that needs no oracle
        for r, row in zip(recs, rows):
            if row.replace(GAP, "") != r["canonical"]:
                raise ToolError("internal", f"sequence '{r['label']}' is not preserved by the alignment")
        idents = [[100.0 if i == j else identity_percent(rows[i], rows[j]) for j in range(n)] for i in range(n)]
        flat = [idents[i][j] for i in range(n) for j in range(i + 1, n)]
        symbols = column_symbols(rows, cfg, sub)
        risks, notes = advise(recs, rows, cfg, idents)
        seqs = [{"id": r["id"], "name": r["name"], "label": r["label"], "length": r["length"],
                 "aligned": row, "gaps": row.count(GAP),
                 "gap_percent": round(row.count(GAP) * 100.0 / width, 2),
                 "identity_to_consensus": identity_percent(row, consensus(rows))}
                for r, row in zip(recs, rows)]
        return {
            "seq_type": cfg["seq_type"], "matrix": cfg["matrix"] if cfg["seq_type"] == "protein" else None,
            "n_sequences": n, "n_columns": width,
            "sequences": seqs,
            "symbols": symbols,
            "consensus": consensus(rows),
            "fully_conserved_columns": symbols.count("*"),
            "gap_free_columns": sum(1 for c in range(width) if all(r[c] != GAP for r in rows)),
            "identity_matrix": idents,
            "mean_identity": round(sum(flat) / len(flat), 2) if flat else 100.0,
            "min_identity": round(min(flat), 2) if flat else 100.0,
            "max_identity": round(max(flat), 2) if flat else 100.0,
            "sum_of_pairs": sum_of_pairs(rows, cfg, sub),
            "guide_tree_newick": out["tree"]["newick"],
            "distance_matrix": out["dist"],
            "merges": out["steps"],
            "distance_pairs": out["pairs"],
            "conditions": {k: cfg[k] for k in ("seq_type", "matrix", "distance", "match", "mismatch",
                                               "gap_open", "gap_extend")},
            "symbol_scale": ("* aynı kalıntı · : her kalıntı çifti pozitif puan · . her çift sıfır veya üstü · "
                             "boşluk: sütunda boşluk ya da negatif çift var (Clustal'ın grup listeleri "
                             "kullanılmaz)"),
            "risks": risks, "advisories": notes, "clean": not risks,
            "n_risks": len(risks), "n_advisories": len(notes),
        }

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        fasta = "".join(f">{s['name']}\n{s['aligned']}\n" for s in result["sequences"])
        width = 60
        label_w = max(len(s["label"]) for s in result["sequences"])
        label_w = min(max(label_w, 10), 30)
        blocks = []
        for start in range(0, result["n_columns"], width):
            for s in result["sequences"]:
                blocks.append(f"{s['label'][:label_w]:<{label_w}} {s['aligned'][start:start + width]}")
            blocks.append(f"{'':<{label_w}} {result['symbols'][start:start + width]}")
            blocks.append("")
        head = (f"LocalBench native.msa — {result['n_sequences']} dizi x {result['n_columns']} sütun "
                f"({result['seq_type']}" + (f", {result['matrix']}" if result["matrix"] else "") + ")\n"
                f"Sütun işaretleri: {result['symbol_scale']}\n\n")
        ids = [s["label"] for s in result["sequences"]]
        csv = ["name," + ",".join(ids)]
        for s, row in zip(result["sequences"], result["identity_matrix"]):
            csv.append(s["label"] + "," + ",".join(f"{v:.2f}" for v in row))
        return {"alignment.fasta": fasta,
                "alignment.txt": head + "\n".join(blocks),
                "tree.nwk": result["guide_tree_newick"] + "\n",
                "identity.csv": "\n".join(csv) + "\n"}

    def evidence_results(self, result: dict) -> list:
        subject = f"{result['n_sequences']} sequences x {result['n_columns']} columns"
        return [{"name": "columns", "value": result["n_columns"], "unit": "columns", "subject": subject},
                {"name": "mean_identity", "value": result["mean_identity"], "unit": "%", "subject": subject},
                {"name": "fully_conserved_columns", "value": result["fully_conserved_columns"],
                 "unit": "columns", "subject": subject},
                {"name": "sum_of_pairs", "value": result["sum_of_pairs"], "unit": "score", "subject": subject},
                {"name": "guide_tree", "value": result["guide_tree_newick"], "unit": None, "subject": subject}]

    def table(self, result: dict) -> tuple[list, list]:
        head = ["id", "name", "length", "aligned_length", "gaps", "gap_percent", "identity_to_consensus"]
        rows = [[s["id"], s["label"], s["length"], result["n_columns"], s["gaps"], s["gap_percent"],
                 s["identity_to_consensus"]] for s in result["sequences"]]
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        try:
            recs = parse_fasta(inputs.get("sequences"))
        except ToolError:
            return 64.0
        lengths = sorted(r["length"] for r in recs)
        cells = lengths[-1] * lengths[-1] if lengths else 0
        # three traceback bytearrays plus three score rows
        return round(64.0 + cells * 3 / (1024 * 1024), 1)


TOOL = MsaTool()
