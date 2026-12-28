"""Sanger trace (``.ab1``) quality control and reference comparison.

Purpose
-------
A sequencing facility returns a chromatogram. The questions a cloning experiment actually asks of it are:

1. **How far is this read trustworthy?** Phred qualities fall off at both ends; the useful window has to be
   found before anything is concluded.
2. **Does the read match what was ordered?** Aligned against the expected reference, every difference is
   either a real variant, a base the instrument could not call, or an alignment artefact.
3. **Is a difference believable?** A mismatch under Q20 and a mismatch at Q50 are not the same claim. Each
   difference is reported with the quality of the base behind it and with the secondary-peak height at that
   position, which is what distinguishes a clean substitution from a mixed or heterozygous peak.

Model and limits (read this before quoting a number)
----------------------------------------------------
* **Trimming** uses Richard Mott's modified algorithm (the one phred and most vendors implement): each base
  scores ``cutoff - 10^(-Q/10)`` and the highest-scoring contiguous window is kept. The window is the
  *maximum-scoring segment*, inclusive of its last base.
* **Alignment** is the affine-gap Gotoh algorithm in :mod:`localbench.native.align`, in ``glocal`` mode: the read is
  aligned end to end while the reference's overhanging ends are free, because a read is a window of a longer
  plasmid. Scores are the EDNAFULL-like defaults (+5 / -4, gap open -10, extend -1); ``N`` scores 0 against
  anything, since a no-call is an instrument limitation, not a variant.
* **A single read is not a genotype.** One Sanger direction cannot separate a true heterozygote from a dye
  blob or a mixed colony: the secondary-peak ratio is reported as a *flag*, never as an allele call. Confirm
  with the opposite primer.
* **Indels in a homopolymer are placed by the aligner's tie-break**, not by evidence. A one-base deletion in
  ``AAAAA`` is reported at the leftmost possible coordinate; the ``ties`` field says when other placements
  score the same.
* **No base re-calling.** The instrument's calls and qualities are read as given; this tool never re-reads
  the raw channel data to call a base, and never edits the file.

Validation
----------
Four independently checkable quantities, all covered by ``tests/test_native_sanger.py`` and frozen in
``references/golden/native/sanger_biopython.json``:

* the base calls and the per-base qualities, against Biopython 1.85 ``Bio.SeqIO`` ``abi`` on the same file
  (byte-for-byte equality, two real instrument traces from the Biopython test suite);
* the alignment score, against ``Bio.Align.PairwiseAligner`` with the same gap model;
* the trim window, against Biopython's ``abi-trim``: the start agrees, and this implementation keeps exactly
  **one more base at the 3' end**, because ``abi-trim`` returns ``record[start:argmax]`` and so drops the
  highest-scoring base itself. The difference is reported, not hidden;
* the reverse complement of the read, against ``Bio.Seq.reverse_complement``.
"""
from __future__ import annotations

import base64
import binascii
import hashlib

from .. import abif
from ..registry.schema import Param, ToolSpec
from . import align
from .base import NativeTool, ToolError
from .primer import revcomp
from .restriction import parse_sequence

MAX_TRACE_BYTES = 8_000_000          # an .ab1 is typically 0.1-0.5 MB; 8 MB is a generous ceiling
MAX_REFERENCE_NT = 60_000
MIN_REFERENCE_NT = 20
MAX_VARIANT_WINDOWS = 20             # fine trace curves are only kept around this many differences
CONTEXT_NT = 10                      # bases of sequence context reported around a difference
WINDOW_PEAKS = 6                     # called bases either side of a difference in the fine curve
BASES = "ACGT"
ORIENTATIONS = ("auto", "forward", "reverse")


# --------------------------------------------------------------------------- input handling
def decode_trace(text: str) -> bytes:
    """Base64 (optionally a ``data:`` URL) -> the original bytes, bounds- and format-checked."""
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_input", "'trace' girdisi (base64 kodlanmış .ab1 dosyası) gerekli", "trace")
    blob = text.strip()
    if blob.startswith("data:"):
        _, _, blob = blob.partition(",")
    blob = "".join(blob.split())
    if len(blob) > MAX_TRACE_BYTES * 4 // 3 + 16:
        raise ToolError("resource", f".ab1 dosyası çok büyük (en çok {MAX_TRACE_BYTES // 1000} kB)", "trace")
    try:
        data = base64.b64decode(blob, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ToolError("invalid_input", f"'trace' base64 olarak çözülemedi: {e}", "trace") from None
    if len(data) > MAX_TRACE_BYTES:
        raise ToolError("resource", f".ab1 dosyası çok büyük ({len(data)} bayt)", "trace")
    if not abif.is_abif(data):
        raise ToolError("invalid_input", "dosya ABIF (.ab1) değil: ilk dört bayt 'ABIF' olmalı", "trace")
    return data


def _num(params: dict, name: str, default: float, lo: float, hi: float, integer: bool = False):
    raw = params.get(name, default)
    if raw is None or raw == "" or isinstance(raw, bool):
        raw = default
    try:
        val = int(raw) if integer else float(raw)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{name} sayı olmalı", name) from None
    if not lo <= val <= hi:
        raise ToolError("invalid_parameter", f"{name} {lo:g} ile {hi:g} arasında olmalı", name)
    return val


def parse_params(params: dict) -> dict:
    orientation = str(params.get("orientation") or "auto").strip().lower()
    if orientation not in ORIENTATIONS:
        raise ToolError("invalid_parameter", f"yön 'auto', 'forward' veya 'reverse' olmalı ({orientation!r})",
                        "orientation")
    cfg = {
        "orientation": orientation,
        "trim_cutoff": _num(params, "trim_cutoff", 0.05, 0.0001, 0.5),
        "trim_min_len": _num(params, "trim_min_len", 20, 1, 5000, integer=True),
        "min_variant_qv": _num(params, "min_variant_qv", 20, 0, 93, integer=True),
        "secondary_peak_ratio": _num(params, "secondary_peak_ratio", 0.25, 0.01, 1.0),
        "match": _num(params, "match", 5, 1, 100, integer=True),
        "mismatch": _num(params, "mismatch", -4, -100, -1, integer=True),
        "gap_open": _num(params, "gap_open", -10, -200, -1, integer=True),
        "gap_extend": _num(params, "gap_extend", -1, -200, -1, integer=True),
    }
    if cfg["gap_extend"] < cfg["gap_open"]:
        raise ToolError("invalid_parameter", "boşluk uzatma cezası, açma cezasından daha ağır olamaz",
                        "gap_extend")
    # the aligner's own limit, stated here so the message names the parameters the panel shows: a gap cheap
    # enough to beat a mismatch would need the insertion->deletion transition the affine recursion forbids
    if cfg["gap_open"] + cfg["gap_extend"] > cfg["mismatch"]:
        raise ToolError("invalid_parameter",
                        f"boşluk açma + uzatma cezası ({cfg['gap_open'] + cfg['gap_extend']}) uyumsuzluk "
                        f"cezasından ({cfg['mismatch']}) ağır olmalı; daha ucuz bir boşluk bu hizalama "
                        "modelinde optimal sonucu garanti etmez", "gap_open")
    return cfg


def parse_reference(text: str) -> tuple:
    """FASTA or bare DNA -> ``(name, sequence, warnings)``.

    An empty reference is allowed and returns empty strings: the quality report then runs on its own, without
    a comparison, which is the honest answer when the user has no expected sequence at hand.
    """
    if not isinstance(text, str) or not text.strip():
        return ("", "", [])
    try:
        name, seq, warnings = parse_sequence(text)
    except ToolError as e:
        # the shared parser names the field it was written for ("sequence"); the panel has no such field, so
        # the error is re-labelled to the box the user actually typed in
        raise ToolError(e.code, e.message, "reference") from None
    if len(seq) < MIN_REFERENCE_NT:
        raise ToolError("invalid_input", f"referans dizi en az {MIN_REFERENCE_NT} nt olmalı ({len(seq)} verildi)",
                        "reference")
    if len(seq) > MAX_REFERENCE_NT:
        raise ToolError("resource", f"referans dizi en çok {MAX_REFERENCE_NT} nt olabilir ({len(seq)} verildi)",
                        "reference")
    return (name, seq, warnings)


# --------------------------------------------------------------------------- quality statistics
def quality_stats(qualities: list) -> dict:
    n = len(qualities)
    if not n:
        return {"n_calls": 0, "mean_qv": None, "median_qv": None, "q20_bases": 0, "q30_bases": 0,
                "q20_percent": 0.0, "q30_percent": 0.0, "longest_q20_run_nt": 0, "min_qv": None, "max_qv": None}
    ordered = sorted(qualities)
    mid = n // 2
    median = float(ordered[mid]) if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0
    q20 = sum(1 for q in qualities if q >= 20)
    q30 = sum(1 for q in qualities if q >= 30)
    run = best = 0
    for q in qualities:
        run = run + 1 if q >= 20 else 0
        best = max(best, run)
    return {"n_calls": n, "mean_qv": round(sum(qualities) / n, 2), "median_qv": round(median, 2),
            "q20_bases": q20, "q30_bases": q30, "q20_percent": round(100.0 * q20 / n, 2),
            "q30_percent": round(100.0 * q30 / n, 2), "longest_q20_run_nt": best,
            "min_qv": min(qualities), "max_qv": max(qualities)}


def peak_table(trace: dict, start: int, end: int) -> list:
    """For every called base in ``[start, end)``: the four channel heights at its peak position.

    This is what lets a panel draw a chromatogram and what makes a secondary peak visible, without shipping
    the whole 16 000-point trace in the result.

    ``position`` counts from the first base of the trimmed read, the same coordinate every other read
    position in the result uses, so a difference and its peak can be matched by that number alone.
    ``call_index`` keeps the base's number in the file itself, which is what the raw ABIF tables show and
    the only way back to the untrimmed trace; a reversed read renumbers ``position`` and leaves it alone.
    """
    peaks, channels = trace["peak_positions"], trace["channels"]
    if not peaks or not channels:
        return []
    out = []
    for i in range(start, min(end, len(peaks), len(trace["sequence"]))):
        p = peaks[i]
        row = {"base": trace["sequence"][i], "position": i - start + 1, "call_index": i + 1, "peak": p}
        heights = {}
        for b in BASES:
            series = channels.get(b) or []
            heights[b] = int(series[p]) if 0 <= p < len(series) else 0
        row["heights"] = [heights[b] for b in BASES]
        called = heights.get(row["base"], 0)
        others = sorted((v for b, v in heights.items() if b != row["base"]), reverse=True)
        second = others[0] if others else 0
        row["secondary_ratio"] = round(second / called, 3) if called > 0 else None
        out.append(row)
    return out


# --------------------------------------------------------------------------- variant calling
def _context(seq: str, pos0: int, width: int = CONTEXT_NT) -> str:
    lo, hi = max(0, pos0 - width), min(len(seq), pos0 + width + 1)
    return seq[lo:hi]


def describe_differences(aln: dict, read: str, read_qv: list, reference: str, peaks: list, cfg: dict) -> list:
    """Turn alignment columns into reported differences, each with the evidence behind it."""
    out = []
    for d in align.differences(aln):
        q_pos = d["query_position"]                      # 1-based in the trimmed, oriented read
        idx = q_pos - 1
        quals = []
        if d["type"] == "insertion":
            quals = read_qv[idx:idx + d["length"]]
        elif d["type"] == "deletion":
            quals = [q for q in read_qv[max(0, idx - 1):idx + 1]]
        elif 0 <= idx < len(read_qv):
            quals = [read_qv[idx]]
        qv = min(quals) if quals else None
        peak = next((p for p in peaks if p["position"] == q_pos), None)
        item = {"type": d["type"], "reference_position": d["target_position"], "read_position": q_pos,
                "reference": d["reference"], "observed": d["observed"], "length": d["length"],
                "quality": qv, "confident": bool(qv is not None and qv >= cfg["min_variant_qv"]),
                "secondary_ratio": (peak or {}).get("secondary_ratio"),
                "mixed_peak": bool((peak or {}).get("secondary_ratio") is not None
                                   and peak["secondary_ratio"] >= cfg["secondary_peak_ratio"]),
                "reference_context": _context(reference, d["target_position"] - 1),
                "read_context": _context(read, idx)}
        if d["type"] == "substitution":
            item["label"] = f"c.{d['target_position']}{d['reference']}>{d['observed']}"
        elif d["type"] == "insertion":
            item["label"] = f"c.{d['target_position']}_{d['target_position'] + 1}ins{d['observed']}"
        elif d["type"] == "deletion":
            end = d["target_position"] + d["length"] - 1
            span = f"{d['target_position']}" if d["length"] == 1 else f"{d['target_position']}_{end}"
            item["label"] = f"c.{span}del{d['reference']}"
        else:
            item["label"] = f"c.{d['target_position']}{d['reference']}>N (çağrılamadı)"
        out.append(item)
    return out


def trace_windows(trace: dict, variants: list, trim_start: int, reversed_read: bool) -> list:
    """Fine (per-point) curves around the first few differences, for drawing a real chromatogram slice."""
    peaks, channels = trace["peak_positions"], trace["channels"]
    if not peaks or not channels:
        return []
    out = []
    n_calls = len(trace["sequence"])
    for v in variants[:MAX_VARIANT_WINDOWS]:
        # map the read coordinate back to the original call index in the file
        read_idx = v["read_position"] - 1
        call_idx = (n_calls - 1 - (trim_start + read_idx)) if reversed_read else trim_start + read_idx
        if not 0 <= call_idx < min(len(peaks), n_calls):
            continue
        lo_call, hi_call = max(0, call_idx - WINDOW_PEAKS), min(n_calls, call_idx + WINDOW_PEAKS + 1)
        lo_pt = max(0, peaks[lo_call] - 4)
        hi_pt = min(trace["points"], peaks[hi_call - 1] + 5)
        if hi_pt <= lo_pt:
            continue
        out.append({"reference_position": v["reference_position"], "read_position": v["read_position"],
                    "call_index": call_idx + 1, "from_point": lo_pt, "to_point": hi_pt,
                    "bases": [{"base": trace["sequence"][i], "call_index": i + 1, "peak": peaks[i]}
                              for i in range(lo_call, hi_call)],
                    "channels": {b: [int(x) for x in (channels.get(b) or [])[lo_pt:hi_pt]] for b in BASES}})
    return out


# --------------------------------------------------------------------------- advisories
def advise(result: dict, cfg: dict) -> list:
    out = []
    q = result["quality"]
    trim = result["trim"]
    if q["n_calls"] == 0:
        out.append("dosyada hiç baz çağrısı yok")
        return out
    if trim["length_nt"] == 0:
        out.append(f"kalite süzgecinden geçen pencere yok (kesme {cfg['trim_cutoff']:g}, en az "
                   f"{cfg['trim_min_len']} nt): bu iz değerlendirilemez, dizileme tekrarlanmalı")
    elif trim["length_nt"] < 100:
        out.append(f"güvenilir pencere yalnız {trim['length_nt']} nt: kısa okuma, tekrar önerilir")
    if q["mean_qv"] is not None and q["mean_qv"] < 20:
        out.append(f"ortalama kalite Q{q['mean_qv']:.0f} (< Q20): iz genelinde gürültü yüksek")
    if q["q20_percent"] < 50:
        out.append(f"bazların yalnız %{q['q20_percent']:.0f}'i Q20 üzerinde")
    if result["read"]["n_ambiguous"]:
        out.append(f"güvenilir pencerede {result['read']['n_ambiguous']} adet N (çağrılamayan baz) var")
    mixed = [v for v in result["variants"] if v.get("mixed_peak")]
    if mixed:
        out.append(f"{len(mixed)} farkta ikincil tepe oranı %{cfg['secondary_peak_ratio'] * 100:.0f} üzerinde: "
                   "karışık koloni ya da heterozigot olabilir; ters yönden doğrulayın")
    elif result["mixed_bases"]:
        out.append(f"güvenilir pencerede {len(result['mixed_bases'])} bazda ikincil tepe oranı "
                   f"%{cfg['secondary_peak_ratio'] * 100:.0f} üzerinde (farkların dışında): tepe altı gürültü "
                   "ya da karışık şablon göstergesi olabilir")
    weak = [v for v in result["variants"] if not v["confident"]]
    if weak:
        out.append(f"{len(weak)} fark Q{cfg['min_variant_qv']} eşiğinin altında: bu farklar okuma hatası olabilir")
    aln = result.get("alignment")
    if aln:
        if aln["identity_percent"] < 98.0:
            out.append(f"hizalama benzerliği %{aln['identity_percent']:.1f}: beklenen diziden belirgin sapma "
                       "(yanlış şablon, yanlış primer ya da düşük kalite)")
            if cfg["orientation"] != "auto":
                # the strand was forced, so the other one was never scored: with identity this low the first
                # thing to rule out is that the read simply runs the other way
                out.append(f"yön '{cfg['orientation']}' olarak zorlandı ve diğer şeridin puanı hiç "
                           "hesaplanmadı: benzerliğin bu kadar düşük olmasının ilk nedeni yanlış şerit "
                           "olabilir, 'auto' ile tekrar çalıştırın")
        if aln["ties"] > 1:
            out.append(f"aynı puanı veren {aln['ties']} hizalama bitişi var: boşluk konumları tek değil "
                       "(tekrar bölgesi olabilir)")
        if result["reference"]["coverage_percent"] < 20.0 and result["reference"]["length_nt"] > 200:
            out.append(f"okuma referansın yalnız %{result['reference']['coverage_percent']:.0f}'ini kapsıyor")
    elif result["reference"]["length_nt"] == 0:
        out.append("referans dizi verilmedi: yalnız kalite raporu üretildi, fark araması yapılmadı")
    return out


def _flip(qv_fwd: list, peaks_fwd: list, read_len: int) -> tuple:
    """Qualities and the peak table, re-expressed on the other strand.

    The peak table follows the read: positions count from the other end, the called base is complemented and
    so are the four channel heights (A<->T, C<->G), so ``heights[0]`` still means "A". ``call_index`` is the
    base's number in the file and stays as it is.
    """
    peaks = [dict(p, position=read_len - p["position"] + 1,
                  base=revcomp(p["base"]) if p["base"] in BASES else p["base"],
                  heights=[p["heights"][BASES.index(revcomp(b))] for b in BASES])
             for p in reversed(peaks_fwd)]
    return (list(reversed(qv_fwd)), peaks)


# --------------------------------------------------------------------------- main analysis
def analyse(trace_text: str, reference_text: str, params: dict | None = None) -> dict:
    cfg = parse_params(params or {})
    data = decode_trace(trace_text)
    try:
        trace = abif.read_trace(data)
    except abif.AbifError as e:
        raise ToolError("invalid_input", f".ab1 dosyası okunamadı: {e}", "trace") from None
    ref_name, reference, ref_warnings = parse_reference(reference_text)

    calls, quals = trace["sequence"], trace["qualities"]
    start, end = abif.mott_trim(quals, cfg["trim_cutoff"], cfg["trim_min_len"]) if quals else (0, len(calls))
    read_fwd = calls[start:end]
    qv_fwd = quals[start:end] if quals else []
    peaks_fwd = peak_table(trace, start, end)

    orientation, aln, variants = cfg["orientation"], None, []
    read, read_qv, peaks = read_fwd, qv_fwd, peaks_fwd
    reversed_read = False
    orientation_scores = {}
    if reference and read_fwd:
        opts = ("forward", "reverse") if orientation == "auto" else (orientation,)
        best = None
        for o in opts:
            q = read_fwd if o == "forward" else revcomp(read_fwd)
            a = align.align_pair(q, reference, mode="glocal", match=cfg["match"], mismatch=cfg["mismatch"],
                                 gap_open=cfg["gap_open"], gap_extend=cfg["gap_extend"])
            orientation_scores[o] = a["score"]
            if best is None or a["score"] > best[1]["score"]:
                best = (o, a, q)
        orientation, aln, read = best[0], best[1], best[2]
        reversed_read = orientation == "reverse"
        if reversed_read:
            read_qv, peaks = _flip(qv_fwd, peaks_fwd, len(read_fwd))
        variants = describe_differences(aln, read, read_qv, reference, peaks, cfg)
    else:
        # nothing to align against, so no strand can be *detected*: "forward" here means the bases as the
        # instrument called them, and a forced "reverse" still flips the read, which is what the setting asks
        # for and the only way the exported sequence matches the strand the user says they sequenced
        reversed_read = orientation == "reverse"
        orientation = "reverse" if reversed_read else "forward"
        if reversed_read and read_fwd:
            read = revcomp(read_fwd)
            read_qv, peaks = _flip(qv_fwd, peaks_fwd, len(read_fwd))

    result = {
        "trace": {"sample": trace["sample"], "model": trace["model"], "instrument": trace["instrument"],
                  "dye_set": trace["dye_set"], "run_start": trace["run_start"], "well": trace["well"],
                  "lane": trace["lane"], "software": trace["software"], "comment": trace["comment"],
                  "mobility_file": trace["mobility_file"], "points": trace["points"],
                  "abif_version": trace["version"], "calls_tag": trace["channel_used"],
                  "quality_tag": trace["quality_tag"], "peak_tag": trace["peak_tag"],
                  "channel_order": trace["channel_order"], "bytes": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(), "tags_in_file": len(trace["tags_present"])},
        "quality": quality_stats(quals),
        # the per-base Phred values exactly as the instrument wrote them, so a panel can draw the quality
        # profile and the trim window over it without a second request and without re-deriving anything
        "quality_track": [int(q) for q in quals],
        "trim": {"cutoff": cfg["trim_cutoff"], "min_length_nt": cfg["trim_min_len"], "start": start + 1 if end > start else 0,
                 "end": end, "length_nt": max(0, end - start), "trimmed_5p_nt": start,
                 "trimmed_3p_nt": max(0, len(calls) - end),
                 "mean_qv": round(sum(qv_fwd) / len(qv_fwd), 2) if qv_fwd else None,
                 "algorithm": "Mott maximum-scoring segment (inclusive end)"},
        "read": {"name": (trace["sample"] or "okuma"), "sequence": read, "length_nt": len(read),
                 "orientation": orientation, "reverse_complemented": reversed_read,
                 "n_ambiguous": sum(1 for c in read if c not in BASES),
                 "gc_percent": round(100.0 * sum(1 for c in read if c in "GC") / len(read), 2) if read else None},
        "reference": {"name": ref_name, "length_nt": len(reference),
                      "coverage_percent": round(100.0 * (aln["target_end"] - aln["target_start"]) / len(reference), 2)
                      if aln and reference else 0.0,
                      "aligned_start": (aln["target_start"] + 1) if aln else None,
                      "aligned_end": aln["target_end"] if aln else None},
        "alignment": None if not aln else {
            "mode": aln["mode"], "score": aln["score"], "identity_percent": aln["identity_percent"],
            "columns": aln["columns"], "matches": aln["matches"], "mismatches": aln["mismatches"],
            "gaps": aln["gaps"], "gap_openings": aln["gap_openings"], "cigar": aln["cigar"],
            "ties": aln["ties"], "orientation_scores": orientation_scores,
            "lines": align.format_alignment(aln, 60, query_label="okuma", target_label="referans")},
        "variants": variants,
        "peaks": peaks,
        "trace_windows": trace_windows(trace, variants, start, reversed_read),
        "conditions": {"match": cfg["match"], "mismatch": cfg["mismatch"], "gap_open": cfg["gap_open"],
                       "gap_extend": cfg["gap_extend"], "min_variant_qv": cfg["min_variant_qv"],
                       "secondary_peak_ratio": cfg["secondary_peak_ratio"],
                       "trim_cutoff": cfg["trim_cutoff"], "trim_min_len": cfg["trim_min_len"],
                       "orientation_requested": cfg["orientation"]},
        "file_warnings": list(trace["warnings"]) + list(ref_warnings),
        "fields": abif.field_report(data, trace),
    }
    result["mixed_bases"] = [{"read_position": p["position"], "base": p["base"],
                              "secondary_ratio": p["secondary_ratio"]}
                             for p in peaks
                             if p.get("secondary_ratio") is not None
                             and p["secondary_ratio"] >= cfg["secondary_peak_ratio"]]
    result["verification"] = _verify(trace, calls, quals, start, end, read, read_fwd, aln, reference, reversed_read)
    result["advisories"] = advise(result, cfg)
    result["n_advisories"] = len(result["advisories"])
    result["clean"] = result["n_advisories"] == 0
    return result


def _verify(trace: dict, calls: str, quals: list, start: int, end: int, read: str, read_fwd: str,
            aln: dict | None, reference: str, reversed_read: bool) -> dict:
    """Checks that must hold whatever the data looks like; a False here is a bug, not a bad trace."""
    out = {
        "quality_length_matches_calls": (not quals) or len(quals) == len(calls),
        "trim_window_inside_read": 0 <= start <= end <= len(calls),
        "trimmed_read_is_a_slice_of_the_calls": read_fwd == calls[start:end],
        "read_is_forward_or_its_reverse_complement": read == (revcomp(read_fwd) if reversed_read else read_fwd),
        "peaks_match_calls": (not trace["peak_positions"]) or len(trace["peak_positions"]) == len(calls),
    }
    if aln:
        qa, ta = aln["query_aligned"], aln["target_aligned"]
        out["alignment_columns_equal_length"] = len(qa) == len(ta)
        out["alignment_rebuilds_the_read"] = qa.replace("-", "") == read
        out["alignment_rebuilds_the_reference_window"] = (
            ta.replace("-", "") == reference[aln["target_start"]:aln["target_end"]])
        out["cigar_covers_every_column"] = sum(int(n) for n in _cigar_lengths(aln["cigar"])) == len(qa)
    return out


def _cigar_lengths(cig: str) -> list:
    out, num = [], ""
    for ch in cig:
        if ch.isdigit():
            num += ch
        else:
            out.append(num or "0")
            num = ""
    return out


# --------------------------------------------------------------------------- tool
class SangerTool(NativeTool):
    method = ("ABIF (.ab1) read with an own standard-library parser; Mott maximum-scoring-segment quality "
              "trimming; affine-gap Gotoh alignment (glocal) against the expected reference; differences "
              "reported with per-base Phred quality and secondary-peak ratio")
    references = [
        "Applied Biosystems (2006/2009) ABIF File Format Specification and Sample Data (tag directory, "
        "element types, PBAS/PCON/PLOC/DATA tags).",
        "Ewing B, Hillier L, Wendl MC, Green P (1998) Base-calling of automated sequencer traces using phred. "
        "I. Accuracy assessment. Genome Research 8(3):175-185.",
        "Ewing B, Green P (1998) Base-calling of automated sequencer traces using phred. II. Error "
        "probabilities. Genome Research 8(3):186-194.",
        "Mott R (1998) Trimming and clustering sequence reads (the modified maximum-scoring-segment algorithm "
        "implemented by phred and by Biopython's abi-trim).",
        "Needleman SB, Wunsch CD (1970) A general method applicable to the search for similarities in the "
        "amino acid sequence of two proteins. J Mol Biol 48(3):443-453.",
        "Gotoh O (1982) An improved algorithm for matching biological sequences. J Mol Biol 162(3):705-708.",
        "Biopython 1.85 Bio.SeqIO ('abi', 'abi-trim'), Bio.Align.PairwiseAligner and Bio.Seq: test-time "
        "oracles only; never imported at run time.",
    ]
    validation = {"oracle": "base calls and per-base qualities equal to Biopython 1.85 Bio.SeqIO 'abi' on two "
                            "real instrument traces; alignment score equal to Bio.Align.PairwiseAligner with "
                            "the same gap model; trim start equal to Biopython 'abi-trim' with one extra 3' "
                            "base kept (abi-trim drops its own argmax base)",
                  "golden": "references/golden/native/sanger_biopython.json",
                  "test": "tests/test_native_sanger.py"}
    spec = ToolSpec(
        id="native.sanger", name="sanger", version="1.0.0", suite="LocalBench native",
        purpose="Read a Sanger .ab1 trace, find its trustworthy window and compare it with the expected "
                "sequence, reporting every difference with the quality and peak evidence behind it",
        backend="python:localbench.native.sanger",
        params=[
            Param("trace", "trace", label="Sanger izi (.ab1)", required=True, level="parameter",
                  formats=["ab1"],
                  help=f"Cihazdan gelen .ab1 dosyası (base64 olarak gönderilir, en çok "
                       f"{MAX_TRACE_BYTES // 1000} kB). Dosya salt okunur açılır, hiç değiştirilmez"),
            Param("reference", "sequence", label="Beklenen dizi (FASTA, isteğe bağlı)", required=False,
                  level="parameter", seq_type="nucleotide", formats=["fasta"],
                  help=f"Verilirse okuma bu diziyle hizalanır ve farklar listelenir; boş bırakılırsa yalnız "
                       f"kalite raporu üretilir ({MIN_REFERENCE_NT}-{MAX_REFERENCE_NT} nt)"),
            Param("orientation", "choice", label="Okuma yönü", default="auto", level="parameter",
                  choices=[["auto", "Otomatik (iki yönü de dene, iyi puanlıyı seç)"],
                           ["forward", "İleri (okuma referansla aynı iplikte)"],
                           ["reverse", "Geri (okumanın ters tümleyeni hizalanır)"]]),
            Param("trim_cutoff", "float", label="Kalite kesme olasılığı", default=0.05, minimum=0.0001,
                  maximum=0.5, level="standard",
                  help="Mott kırpmasında bazın puanı 'kesme − hata olasılığı'. 0,05 ≈ Q13 eşiği (phred ve "
                       "Biopython abi-trim varsayılanı); küçültmek kırpmayı sertleştirir"),
            Param("trim_min_len", "integer", label="En kısa güvenilir pencere (nt)", default=20, minimum=1,
                  maximum=5000, level="standard",
                  help="Bu uzunluğun altındaki en iyi pencere kabul edilmez; iz 'değerlendirilemez' sayılır"),
            Param("min_variant_qv", "integer", label="Fark için en düşük kalite (Q)", default=20, minimum=0,
                  maximum=93, level="standard",
                  help="Bu kalitenin altındaki farklar 'güvenilir değil' olarak işaretlenir; fark yine de "
                       "listelenir, gizlenmez"),
            Param("secondary_peak_ratio", "float", label="İkincil tepe oranı eşiği", default=0.25,
                  minimum=0.01, maximum=1.0, level="standard",
                  help="Çağrılan bazın tepesine göre ikinci en yüksek kanalın oranı bu değeri aşarsa baz "
                       "'karışık tepe' olarak işaretlenir (heterozigot ya da karışık koloni göstergesi)"),
            Param("match", "integer", label="Eşleşme puanı", default=5, minimum=1, maximum=100,
                  level="advanced", help="EDNAFULL benzeri varsayılan: +5"),
            Param("mismatch", "integer", label="Uyumsuzluk puanı", default=-4, minimum=-100, maximum=-1,
                  level="advanced", help="EDNAFULL benzeri varsayılan: −4"),
            Param("gap_open", "integer", label="Boşluk açma cezası", default=-10, minimum=-200, maximum=-1,
                  level="advanced", help="İlk boşluk konumunun bedeli (uzatma üstüne eklenmez)"),
            Param("gap_extend", "integer", label="Boşluk uzatma cezası", default=-1, minimum=-200, maximum=-1,
                  level="advanced"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "Trace metadata, quality statistics, trim window, alignment and differences"},
                 {"name": "read_trimmed.fasta", "format": "fasta",
                  "description": "The trustworthy window of the read, in the orientation that aligned"},
                 {"name": "alignment.txt", "format": "text",
                  "description": "Read against reference, with per-difference annotations"}],
        resources={"timeout_s": 120, "max_input_mb": 12, "cpu": "medium"},
        groups=["nucleotide"],
        status={"abif_parsing": "own standard-library reader; calls and qualities equal to Biopython 'abi'",
                "trimming": "Mott maximum-scoring segment; one base longer than Biopython 'abi-trim' by "
                            "construction (measured and reported)",
                "alignment": "affine-gap Gotoh; score equal to Bio.Align.PairwiseAligner",
                "base_calling": "not performed: the instrument's calls and qualities are used as given",
                "heterozygosity": "secondary-peak ratio is a flag, not an allele call"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        parse_params(params)
        data = decode_trace(inputs.get("trace", ""))
        try:
            trace = abif.read_trace(data)
        except abif.AbifError as e:
            raise ToolError("invalid_input", f".ab1 dosyası okunamadı: {e}", "trace") from None
        ref_text = inputs.get("reference", "") or ""
        notes = list(trace["warnings"])
        prepared = {"trace": base64.b64encode(data).decode("ascii")}
        if str(ref_text).strip():
            ref_name, ref_seq, ref_notes = parse_reference(ref_text)
            notes.extend(ref_notes)
            prepared["reference"] = f">{ref_name or 'referans'}\n{ref_seq}\n"
            cells = (len(trace["sequence"]) + 1) * (len(ref_seq) + 1)
            if cells > align.MAX_CELLS:
                raise ToolError("resource", f"hizalama matrisi çok büyük ({len(trace['sequence'])} x "
                                            f"{len(ref_seq)}); referansı kısaltın", "reference")
        else:
            notes.append("referans verilmedi: yalnız kalite raporu üretilecek, fark araması yapılmayacak")
        if not trace["qualities"]:
            notes.append("dosyada kalite değeri yok: kırpma yapılamaz, tüm okuma kullanılır")
        return prepared, notes

    def run(self, params: dict, inputs: dict) -> dict:
        return analyse(inputs.get("trace", ""), inputs.get("reference", ""), params)

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        read = result["read"]
        name = (read["name"] or "okuma").replace(" ", "_")
        fasta = (f">{name}_trimmed orientation={read['orientation']} "
                 f"window={result['trim']['start']}-{result['trim']['end']} "
                 f"length={read['length_nt']}\n")
        seq = read["sequence"]
        fasta += "".join(seq[i:i + 60] + "\n" for i in range(0, len(seq), 60))
        out = {"read_trimmed.fasta": fasta}

        t, q, tr = result["trace"], result["quality"], result["trim"]
        lines = [f"LocalBench native.sanger — {t['sample'] or 'örnek adı yok'} ({t['model'] or 'cihaz bilinmiyor'})",
                 f"ABIF sürümü {t['abif_version']}, {t['points']} nokta, {q['n_calls']} baz çağrısı, "
                 f"sha256 {t['sha256'][:16]}…", ""]
        lines.append(f"Kalite: ortalama Q{q['mean_qv']}, medyan Q{q['median_qv']}, "
                     f"Q20 %{q['q20_percent']:.1f}, Q30 %{q['q30_percent']:.1f}, "
                     f"en uzun Q20 dizisi {q['longest_q20_run_nt']} nt")
        lines.append(f"Kırpma (Mott, kesme {tr['cutoff']:g}): {tr['start']}–{tr['end']} "
                     f"({tr['length_nt']} nt; baştan {tr['trimmed_5p_nt']}, sondan {tr['trimmed_3p_nt']} baz atıldı)")
        aln = result.get("alignment")
        if aln:
            lines += ["", f"Hizalama ({aln['mode']}, {read['orientation']}): puan {aln['score']}, "
                          f"benzerlik %{aln['identity_percent']:.2f}, {aln['matches']} eşleşme, "
                          f"{aln['mismatches']} uyumsuzluk, {aln['gaps']} boşluk, CIGAR {aln['cigar']}",
                      f"Referans penceresi: {result['reference']['aligned_start']}–"
                      f"{result['reference']['aligned_end']} / {result['reference']['length_nt']} nt", ""]
            lines += aln["lines"]
        else:
            lines += ["", "Hizalama yapılmadı (referans dizi verilmedi)."]
        lines += ["", "## Farklar"]
        if result["variants"]:
            for v in result["variants"]:
                lines.append(f"- {v['label']} ({v['type']}), okuma konumu {v['read_position']}, "
                             f"kalite {'—' if v['quality'] is None else 'Q' + str(v['quality'])}, "
                             f"{'güvenilir' if v['confident'] else 'eşiğin altında'}"
                             + (f", ikincil tepe oranı {v['secondary_ratio']:.2f}"
                                if v.get("secondary_ratio") is not None else ""))
        else:
            lines.append("- yok" if aln else "- referans verilmediği için aranmadı")
        lines += ["", "## Uyarılar"]
        lines += [f"- {a}" for a in result["advisories"]] or ["- yok"]
        lines += ["", "Model: baz çağrısı ve kalite cihazdan geldiği gibi kullanılır; bu araç baz çağırmaz, "
                      "dosyayı değiştirmez ve tek bir okumadan genotip çıkarmaz."]
        out["alignment.txt"] = "\n".join(lines) + "\n"
        return out

    def evidence_results(self, result: dict) -> list:
        t, q, tr = result["trace"], result["quality"], result["trim"]
        subj = f"{t['sample'] or 'sample'} ({t['model'] or 'unknown model'}, sha256 {t['sha256'][:12]})"
        out = [{"name": "bases_called", "value": q["n_calls"], "unit": "nt", "subject": subj},
               {"name": "mean_quality", "value": q["mean_qv"], "unit": "Phred", "subject": subj},
               {"name": "q20_percent", "value": q["q20_percent"], "unit": "%", "subject": subj},
               {"name": "q30_percent", "value": q["q30_percent"], "unit": "%", "subject": subj},
               {"name": "trimmed_length", "value": tr["length_nt"], "unit": "nt",
                "subject": f"Mott window {tr['start']}-{tr['end']} at cutoff {tr['cutoff']:g}"}]
        aln = result.get("alignment")
        if aln:
            out += [{"name": "alignment_score", "value": aln["score"], "unit": None,
                     "subject": f"glocal, match {result['conditions']['match']}, mismatch "
                                f"{result['conditions']['mismatch']}, gap {result['conditions']['gap_open']}/"
                                f"{result['conditions']['gap_extend']}"},
                    {"name": "identity_percent", "value": aln["identity_percent"], "unit": "%",
                     "subject": f"{result['read']['orientation']} read vs {result['reference']['name'] or 'reference'}"},
                    {"name": "n_differences", "value": len(result["variants"]), "unit": None,
                     "subject": f"{sum(1 for v in result['variants'] if v['confident'])} at or above "
                                f"Q{result['conditions']['min_variant_qv']}"}]
        out.append({"name": "n_advisories", "value": result["n_advisories"], "unit": None,
                    "subject": "advisory thresholds, not a pass/fail verdict"})
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["kind", "label", "type", "reference_position", "read_position", "reference", "observed",
                "quality", "confident", "secondary_ratio", "reference_context", "read_context"]
        rows = []
        for v in result["variants"]:
            rows.append(["difference", v["label"], v["type"], v["reference_position"], v["read_position"],
                         v["reference"], v["observed"], v["quality"], v["confident"], v["secondary_ratio"],
                         v["reference_context"], v["read_context"]])
        for m in result["mixed_bases"]:
            rows.append(["mixed_peak", f"pos {m['read_position']} {m['base']}", "secondary_peak", "",
                         m["read_position"], "", m["base"], "", "", m["secondary_ratio"], "", ""])
        if not rows:
            rows.append(["summary", "no differences", "", "", "", "", "", "", "", "", "", ""])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        trace_mb = len(inputs.get("trace", "")) * 3 / 4 / 2**20
        ref = len(inputs.get("reference", ""))
        # the Gotoh traceback keeps three bytes per cell; the read is at most a few thousand bases
        cells = ref * 2000 * 3 / 2**20
        return 40.0 + trace_mb * 12 + cells


TOOL = SangerTool()
