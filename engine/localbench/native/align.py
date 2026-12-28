"""Pairwise sequence alignment with affine gap costs (Gotoh), standard library only.

Why this exists instead of a dependency: LocalBench ships as a portable, offline folder, and every extra wheel
has to be carried, licensed and audited. The algorithm here is textbook and small enough to read in one
sitting, so it is written out rather than imported:

* **Needleman & Wunsch (1970)** gave the global dynamic programme; **Smith & Waterman (1981)** the local one.
* **Gotoh (1982)** reduced affine gap costs (``open`` once + ``extend`` per residue) to three coupled
  matrices, which is what ``align_pair`` fills: ``M`` (residue against residue), ``X`` (gap in the target)
  and ``Y`` (gap in the query).

Three end-gap policies are offered, because the biology differs:

``global``        both ends of both sequences are penalised (two full-length sequences).
``glocal``       the query must align end to end, the target's ends are free. This is the Sanger case: a
                 read is a window of a much longer reference, so overhanging reference costs nothing.
``local``        Smith-Waterman; both ends free on both sequences, the best scoring segment wins.

The score matrix is a flat ``match``/``mismatch`` pair with ``N`` treated as neutral (score 0 against
anything), because a Sanger base caller writes ``N`` where it could not decide and a mismatch there is an
instrument limitation, not a variant.

Determinism: ties in the traceback are broken in a fixed order (diagonal, then gap in target, then gap in
query), so the same input always produces the same alignment. The result is therefore reproducible but not
"the" alignment: equally scoring alignments exist and the caller is told how many optimal cells were tied at
the start of the traceback (``ties``).
"""
from __future__ import annotations

from .base import ToolError

MODES = ("global", "glocal", "local")
MAX_CELLS = 24_000_000          # ~24 MB traceback at one byte per cell; above this the caller must band
NEUTRAL = frozenset("Nn-")      # letters that neither match nor mismatch

# traceback codes, one byte per cell per matrix
_STOP, _DIAG, _UP, _LEFT, _OPEN_X, _OPEN_Y = 0, 1, 2, 3, 4, 5


def score_pair(x: str, y: str, match: int, mismatch: int) -> int:
    if x in NEUTRAL or y in NEUTRAL:
        return 0
    return match if x == y else mismatch


def align_pair(query: str, target: str, *, mode: str = "global", match: int = 5, mismatch: int = -4,
               gap_open: int = -10, gap_extend: int = -1) -> dict:
    """Align ``query`` against ``target`` and return the alignment plus its bookkeeping.

    ``gap_open`` is the cost of the first gap position (it is *not* added on top of ``gap_extend``), so a gap
    of length L costs ``gap_open + (L - 1) * gap_extend``. Both are negative numbers.

    Returns ``{"query_aligned", "target_aligned", "score", "mode", "query_start", "query_end",
    "target_start", "target_end", "matches", "mismatches", "ambiguous", "gaps", "gap_openings",
    "identity_percent", "cigar", "ties"}``. An ambiguous column (N on either side) scores zero and is counted
    in ``ambiguous``, not in ``mismatches``; ``matches + mismatches + ambiguous + gaps == columns``; the ``*_start`` offsets are 0-based and ``*_end`` is exclusive, so
    ``target[target_start:target_end]`` is the aligned part of the target.
    """
    if mode not in MODES:
        raise ToolError("invalid_parameter", f"bilinmeyen hizalama modu {mode!r}", "mode")
    if gap_open > 0 or gap_extend > 0:
        raise ToolError("invalid_parameter", "boşluk cezaları negatif olmalı", "gap_open")
    # The three-matrix recursion deliberately forbids going straight from an insertion run into a deletion
    # run: a gap must be closed through an aligned column before the other kind opens. That restriction is
    # harmless only while such a pair of adjacent gaps is never cheaper than the mismatch it would replace.
    # With a very cheap gap (gap_open + gap_extend above the mismatch score) the true optimum can use that
    # jump and this implementation would return a score one or two points below it, measured against
    # Bio.Align.PairwiseAligner. Refused rather than returned as if it were optimal.
    if gap_open + gap_extend > mismatch:
        raise ToolError("invalid_parameter",
                        f"boşluk açma ve uzatma cezası toplamı ({gap_open + gap_extend}) uyumsuzluk "
                        f"cezasından ({mismatch}) ağır olmalı; bu kadar ucuz bir boşluk affine modelin "
                        "yan yana ekleme+silme yasağını geçersiz kılar", "gap_open")
    if match <= 0 or mismatch >= 0:
        raise ToolError("invalid_parameter", "eşleşme puanı pozitif, uyumsuzluk puanı negatif olmalı", "match")
    n, m = len(query), len(target)
    if n == 0 or m == 0:
        raise ToolError("invalid_input", "hizalama için iki dizi de boş olmamalı", "sequence")
    if (n + 1) * (m + 1) > MAX_CELLS:
        raise ToolError("resource", f"hizalama matrisi çok büyük ({n} x {m} hücre); diziyi kısaltın", "sequence")

    neg = float("-inf")
    width = m + 1
    # three traceback planes; one byte per cell each
    tb_m, tb_x, tb_y = bytearray(width * (n + 1)), bytearray(width * (n + 1)), bytearray(width * (n + 1))

    # row 0
    free_target_start = mode in ("glocal", "local")
    free_query_start = mode == "local"
    prev_m = [neg] * width
    prev_x = [neg] * width
    prev_y = [neg] * width
    prev_m[0] = 0
    for j in range(1, width):
        if free_target_start:
            prev_m[j] = 0                      # starting anywhere in the target is free
        else:
            prev_y[j] = gap_open + (j - 1) * gap_extend
            tb_y[j] = _LEFT if j > 1 else _OPEN_Y
    best = (neg, 0, 0)
    ties = 0
    if mode == "local":
        best = (0, 0, 0)

    for i in range(1, n + 1):
        qi = query[i - 1]
        row = i * width
        cur_m = [neg] * width
        cur_x = [neg] * width
        cur_y = [neg] * width
        if free_query_start:
            cur_m[0] = 0
        elif i == 1:
            cur_x[0] = gap_open
            tb_x[row] = _OPEN_X
        else:
            cur_x[0] = prev_x[0] + gap_extend
            tb_x[row] = _UP
        for j in range(1, width):
            cell = row + j
            # M: query[i-1] against target[j-1]
            s = score_pair(qi, target[j - 1], match, mismatch)
            d_m, d_x, d_y = prev_m[j - 1], prev_x[j - 1], prev_y[j - 1]
            if d_m >= d_x and d_m >= d_y:
                bestd, src = d_m, _DIAG
            elif d_x >= d_y:
                bestd, src = d_x, _OPEN_X
            else:
                bestd, src = d_y, _OPEN_Y
            val = bestd + s if bestd != neg else neg
            if mode == "local" and (val == neg or val < 0):
                val, src = 0, _STOP
            cur_m[j] = val
            tb_m[cell] = src
            # X: gap in the target (the query letter is unpaired) -> move down a row
            up_open = prev_m[j] + gap_open if prev_m[j] != neg else neg
            up_ext = prev_x[j] + gap_extend if prev_x[j] != neg else neg
            if up_open >= up_ext:
                cur_x[j], tb_x[cell] = up_open, _OPEN_X
            else:
                cur_x[j], tb_x[cell] = up_ext, _UP
            # Y: gap in the query (the target letter is unpaired) -> move right a column
            left_open = cur_m[j - 1] + gap_open if cur_m[j - 1] != neg else neg
            left_ext = cur_y[j - 1] + gap_extend if cur_y[j - 1] != neg else neg
            if left_open >= left_ext:
                cur_y[j], tb_y[cell] = left_open, _OPEN_Y
            else:
                cur_y[j], tb_y[cell] = left_ext, _LEFT
            if mode == "local" and cur_m[j] > best[0]:
                best, ties = (cur_m[j], i, j), 1
            elif mode == "local" and cur_m[j] == best[0] and cur_m[j] > 0:
                ties += 1
        # end of the query: in glocal mode the alignment may finish anywhere in the target
        if mode == "glocal" and i == n:
            for j in range(1, width):
                v = max(cur_m[j], cur_x[j])
                if v > best[0]:
                    best, ties = (v, i, j), 1
                elif v == best[0]:
                    ties += 1
        prev_m, prev_x, prev_y = cur_m, cur_x, cur_y

    if mode == "global":
        end_vals = {_DIAG: prev_m[m], _OPEN_X: prev_x[m], _OPEN_Y: prev_y[m]}
        best = (max(end_vals.values()), n, m)
        ties = sum(1 for v in end_vals.values() if v == best[0])
    if best[0] == neg:
        raise ToolError("numerical", "hizalama puanı hesaplanamadı", "sequence")

    qa, ta, qi, tj = _traceback(query, target, tb_m, tb_x, tb_y, width, best, mode, prev_m, prev_x, prev_y)
    return _describe(qa, ta, int(best[0]), mode, ties, qi, tj)


def _traceback(query: str, target: str, tb_m: bytearray, tb_x: bytearray, tb_y: bytearray, width: int,
               best: tuple, mode: str, last_m: list, last_x: list, last_y: list) -> tuple[str, str, int, int]:
    """Walk back from the best cell. ``plane`` is which of M/X/Y we are standing in.

    Returns the two gapped strings plus the 0-based offsets where the aligned block starts in the query and
    in the target, which the walk knows exactly and nothing downstream has to guess.
    """
    _, i, j = best
    i, j = int(i), int(j)
    if mode == "global":
        plane = max((last_m[j], "M"), (last_x[j], "X"), (last_y[j], "Y"))[1]
    elif mode == "glocal":
        plane = "M" if last_m[j] >= last_x[j] else "X"
    else:
        plane = "M"
    qa, ta = [], []
    while i > 0 and j > 0:
        cell = i * width + j
        if plane == "M":
            code = tb_m[cell]
            if code == _STOP:
                break
            qa.append(query[i - 1])
            ta.append(target[j - 1])
            i, j = i - 1, j - 1
            plane = {_DIAG: "M", _OPEN_X: "X", _OPEN_Y: "Y"}[code]
        elif plane == "X":
            qa.append(query[i - 1])
            ta.append("-")
            code = tb_x[cell]
            i -= 1
            plane = "M" if code == _OPEN_X else "X"
        else:
            qa.append("-")
            ta.append(target[j - 1])
            code = tb_y[cell]
            j -= 1
            plane = "M" if code == _OPEN_Y else "Y"
    if mode == "global":
        while i > 0:
            qa.append(query[i - 1])
            ta.append("-")
            i -= 1
        while j > 0:
            qa.append("-")
            ta.append(target[j - 1])
            j -= 1
    elif mode == "glocal":
        # the query must align end to end, so any remaining query head is kept against target gaps
        while i > 0:
            qa.append(query[i - 1])
            ta.append("-")
            i -= 1
    qa.reverse()
    ta.reverse()
    return "".join(qa), "".join(ta), i, j


def _describe(qa: str, ta: str, score: int, mode: str, ties: int, q_start: int, t_start: int) -> dict:
    matches = mismatches = gaps = openings = ambiguous = 0
    prev_gap = ""
    for x, y in zip(qa, ta):
        if x == "-" or y == "-":
            gaps += 1
            side = "q" if x == "-" else "t"
            if side != prev_gap:
                openings += 1
            prev_gap = side
            continue
        prev_gap = ""
        if x in NEUTRAL or y in NEUTRAL:
            # an ambiguous base scores zero, so it is counted as neither a match nor a mismatch: calling it a
            # mismatch would contradict the score, and calling it a match would claim evidence there is none
            if x == y:
                matches += 1
            else:
                ambiguous += 1
            continue
        if x == y:
            matches += 1
        else:
            mismatches += 1
    q_used = len(qa) - qa.count("-")
    t_used = len(ta) - ta.count("-")
    columns = len(qa)
    identity = round(100.0 * matches / columns, 2) if columns else 0.0
    return {"query_aligned": qa, "target_aligned": ta, "score": score, "mode": mode,
            "query_start": q_start, "query_end": q_start + q_used,
            "target_start": t_start, "target_end": t_start + t_used,
            "columns": columns, "matches": matches, "mismatches": mismatches, "ambiguous": ambiguous,
            "gaps": gaps, "gap_openings": openings, "identity_percent": identity,
            "cigar": cigar(qa, ta), "ties": ties}


def cigar(qa: str, ta: str) -> str:
    """SAM-style CIGAR from the query's point of view: M (aligned column), I (query insert), D (query gap)."""
    out, run, kind = [], 0, ""
    for x, y in zip(qa, ta):
        k = "I" if y == "-" else "D" if x == "-" else "M"
        if k == kind:
            run += 1
        else:
            if kind:
                out.append(f"{run}{kind}")
            run, kind = 1, k
    if kind:
        out.append(f"{run}{kind}")
    return "".join(out)


def differences(aln: dict, *, target_offset: int = 1) -> list[dict]:
    """Per-column differences between the two aligned strings, as 1-based target coordinates.

    Runs of adjacent gaps are merged into one insertion/deletion event, because an instrument that slipped
    three bases made one mistake, not three. ``target_offset`` is the coordinate of the first target base
    (1 by default, so the numbers read as positions in the reference).
    """
    qa, ta = aln["query_aligned"], aln["target_aligned"]
    t_pos = aln["target_start"] + target_offset           # coordinate of the next target base
    q_pos = aln["query_start"] + 1
    out: list[dict] = []
    i = 0
    while i < len(qa):
        x, y = qa[i], ta[i]
        if y == "-":                                      # insertion in the read
            j = i
            while j < len(qa) and ta[j] == "-":
                j += 1
            out.append({"type": "insertion", "target_position": t_pos - 1, "query_position": q_pos,
                        "reference": "", "observed": qa[i:j], "length": j - i})
            q_pos += j - i
            i = j
            continue
        if x == "-":                                      # deletion in the read
            j = i
            while j < len(qa) and qa[j] == "-":
                j += 1
            out.append({"type": "deletion", "target_position": t_pos, "query_position": q_pos - 1,
                        "reference": ta[i:j], "observed": "", "length": j - i})
            t_pos += j - i
            i = j
            continue
        if x != y:
            kind = "ambiguous" if x in NEUTRAL or y in NEUTRAL else "substitution"
            out.append({"type": kind, "target_position": t_pos, "query_position": q_pos,
                        "reference": y, "observed": x, "length": 1})
        t_pos += 1
        q_pos += 1
        i += 1
    return out


def format_alignment(aln: dict, width: int = 60, *, query_label: str = "okuma",
                     target_label: str = "referans") -> list[str]:
    """Three-line blocks (query / match bars / target) with 1-based coordinates at both ends."""
    qa, ta = aln["query_aligned"], aln["target_aligned"]
    pad = max(len(query_label), len(target_label))
    q_pos, t_pos = aln["query_start"] + 1, aln["target_start"] + 1
    lines: list[str] = []
    for start in range(0, len(qa), width):
        qs, ts = qa[start:start + width], ta[start:start + width]
        bars = "".join("|" if a == b and a != "-" else " " if "-" in (a, b) else "." for a, b in zip(qs, ts))
        q_end = q_pos + len(qs) - qs.count("-") - 1
        t_end = t_pos + len(ts) - ts.count("-") - 1
        lines.append(f"{query_label:<{pad}} {q_pos:>7} {qs} {max(q_pos, q_end):>7}")
        lines.append(f"{'':<{pad}} {'':>7} {bars}")
        lines.append(f"{target_label:<{pad}} {t_pos:>7} {ts} {max(t_pos, t_end):>7}")
        lines.append("")
        q_pos = q_end + 1
        t_pos = t_end + 1
    return lines[:-1] if lines else lines
