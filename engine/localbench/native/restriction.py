"""Restriction digest and virtual agarose gel (independent implementation, standard library only).

Method
------
Sites are matched with an explicit IUPAC table (``data/restriction_enzymes.json``); no regular expression
engine and no external package is involved. Offsets are counted from the 5' end of the recognition site
on the top strand: ``fcut`` bases lie before the top-strand cut, ``rcut`` bases before the bottom-strand
cut (both in top-strand coordinates). A site is palindromic when its IUPAC reverse complement equals the
site itself; such an enzyme is scanned once, every other enzyme (Type IIS and non-palindromic Type II) is
scanned on both strands. For a match of the reverse complement at top-strand position ``p`` the cuts are
mirrored: ``cut_top = p + L - rcut`` and ``cut_bottom = p + L - fcut``.

* ``cut_top`` is a 0-based position *between* bases: the cut lies before ``sequence[cut_top]``.
* ``rcut - fcut`` is the overhang: positive = 5' overhang, negative = 3' overhang, zero = blunt.
* Circular sequences are scanned across the origin (sites and cuts wrap); on a linear sequence a site
  whose cut would fall outside the molecule is reported but does not cut (Type IIS near an end).

Fragments are the intervals between consecutive top-strand cuts: ``k`` cuts give ``k`` fragments on a
circular molecule and ``k + 1`` on a linear one; the fragment lengths always sum to the sequence length.

Virtual gel
-----------
The gel is a **log-linear migration model**, not a calibrated simulation: within a ladder the relative
migration of a fragment is interpolated as ``Rf = (log10(Lmax) - log10(L)) / (log10(Lmax) - log10(Lmin))``
over the ladder range, so a band's position is the position its size would have on a gel whose ladder
spans that range. Real agarose migration depends on gel percentage, buffer, voltage, run time and
conformation; supercoiled or nicked circular DNA does not migrate like a linear fragment of the same
length, and an uncut circular molecule is therefore reported as a band with an explicit warning.
Fragments closer than ``CO_MIGRATION_RF`` in Rf are reported as one band (co-migrating), because a real
gel cannot resolve them either. Band intensity is proportional to the mass of DNA in the band
(sum of fragment lengths x copies), as ethidium-type staining is mass-proportional.

Ambiguous bases
---------------
A position matches when the base set of the subject symbol is a *subset* of the set the site code allows,
so an M (A or C) in the sequence matches an M in the site, while an N in the sequence matches only an N in
the site. An ambiguous base can therefore never create a site that may not be there. ``Bio.Restriction``
matches character-wise and treats only N *in the site* as a wildcard, so where the site code is itself
ambiguous (AccI GT**MK**AC, HincII GT**YR**AC, AflIII A**CRY**GT) our result can contain a site Biopython
does not report. This difference is deliberate, is checked in ``tests/test_native_restriction.py`` and never goes
the other way: our hits are always a superset of Biopython's.

Validation: every enzyme entry and the cut positions are checked against ``Bio.Restriction`` (Biopython
1.85) in ``tests/test_native_restriction.py``. Biopython is a test-time oracle only; it is not imported here.
"""
from __future__ import annotations

import json
import math
import pathlib
import re

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError

DATA = pathlib.Path(__file__).with_name("data") / "restriction_enzymes.json"
_RAW = json.loads(DATA.read_text(encoding="utf-8"))
IUPAC: dict[str, str] = {k: frozenset(v) for k, v in _RAW["iupac"].items()}
ENZYMES: dict[str, dict] = {e["name"]: e for e in _RAW["enzymes"]}
BASES = frozenset("ACGT")
ALPHABET = frozenset(IUPAC) | {"U"}
MAX_SEQUENCE = 2_000_000
MAX_ENZYMES = 20
CO_MIGRATION_RF = 0.01
LADDERS = {
    "1kb": [10000, 8000, 6000, 5000, 4000, 3000, 2000, 1500, 1000, 500],
    "100bp": [1517, 1200, 1000, 900, 800, 700, 600, 500, 400, 300, 200, 100],
    "none": [],
}
COMPLEMENT = {"A": "T", "C": "G", "G": "C", "T": "A", "R": "Y", "Y": "R", "S": "S", "W": "W",
              "K": "M", "M": "K", "B": "V", "V": "B", "D": "H", "H": "D", "N": "N"}


def revcomp(site: str) -> str:
    return "".join(COMPLEMENT[c] for c in reversed(site))


def is_palindromic(enz: dict) -> bool:
    site = enz["site"]
    return revcomp(site) == site and enz["fcut"] + enz["rcut"] == len(site)


def _match_at(seq: str, pos: int, site: str) -> bool:
    """A position matches only when the subject base is *certainly* allowed by the site code, i.e. the set of
    bases the subject symbol stands for is a subset of the set the site code allows (N in the subject matches
    only an N in the site). This is the conservative reading: an ambiguous base never creates a site."""
    for i, code in enumerate(site):
        if not IUPAC[seq[pos + i]] <= IUPAC[code]:
            return False
    return True


def find_sites(seq: str, name: str, circular: bool) -> list[dict]:
    """All hits of one enzyme, sorted by site start. ``cuts`` is False when the cut falls off a linear end."""
    enz = ENZYMES[name]
    site, L = enz["site"], len(enz["site"])
    fcut, rcut = enz["fcut"], enz["rcut"]
    n = len(seq)
    if n < L:
        return []
    strands: list[tuple[int, str]] = [(1, site)]
    if not is_palindromic(enz):
        strands.append((-1, revcomp(site)))
    hits: list[dict] = []
    reach = max(L, fcut, rcut)
    scan = seq + seq[: reach - 1] if circular else seq
    last = n - 1 if circular else n - L
    for strand, pattern in strands:
        for p in range(0, last + 1):
            if not _match_at(scan, p, pattern):
                continue
            if strand == 1:
                top, bottom = p + fcut, p + rcut
            else:
                top, bottom = p + L - rcut, p + L - fcut
            cuts = True
            if circular:
                top, bottom = top % n, bottom % n
            elif not (0 < top < n and 0 < bottom < n):
                cuts = False
            hits.append({"enzyme": name, "strand": strand, "start": p + 1, "end": p + L,
                         "cut_top": top, "cut_bottom": bottom, "cuts": cuts,
                         "overhang": rcut - fcut, "palindromic": len(strands) == 1,
                         "site": seq[p: p + L] if p + L <= n else (seq[p:] + seq[: (p + L) % n])})
    hits.sort(key=lambda h: (h["start"], h["strand"], h["cut_top"]))
    return hits


def fragments(seq: str, cuts: list[int], circular: bool) -> list[dict]:
    """Intervals between consecutive top-strand cuts; lengths always sum to len(seq)."""
    n = len(seq)
    pos = sorted(set(cuts))
    if not pos:
        return [{"start": 1, "end": n, "length": n, "form": "circular" if circular else "linear"}]
    out = []
    if circular:
        for i, a in enumerate(pos):
            b = pos[(i + 1) % len(pos)]
            length = (b - a) % n or n
            out.append({"start": a + 1, "end": ((a + length - 1) % n) + 1, "length": length, "form": "linear"})
    else:
        bounds = [0] + pos + [n]
        for a, b in zip(bounds, bounds[1:]):
            out.append({"start": a + 1, "end": b, "length": b - a, "form": "linear"})
    return out


def gel_lanes(frags: list[dict], ladder: str = "1kb", min_visible: int = 20) -> dict:
    """Band positions for the virtual gel (log-linear model, see module docstring)."""
    rungs = LADDERS.get(ladder, [])
    sizes = [f["length"] for f in frags]
    span = [s for s in sizes if s > 0] + rungs
    hi = max(span) if span else 1
    lo = min(span) if span else 1
    if hi == lo:
        hi, lo = hi * 2, max(1, lo // 2)
    span_log = math.log10(hi) - math.log10(lo)

    def rf(size: int) -> float:
        if size <= 0:
            return 1.0
        return round(min(1.0, max(0.0, (math.log10(hi) - math.log10(size)) / span_log)), 6)

    bands: list[dict] = []
    for f in sorted(frags, key=lambda x: -x["length"]):
        if f["length"] < min_visible:
            continue
        r = rf(f["length"])
        if bands and abs(bands[-1]["rf"] - r) < CO_MIGRATION_RF:
            bands[-1]["sizes"].append(f["length"])
            bands[-1]["mass"] += f["length"]
            bands[-1]["co_migrating"] = True
            continue
        bands.append({"rf": r, "sizes": [f["length"]], "mass": f["length"], "co_migrating": False,
                      "form": f.get("form", "linear")})
    mass_max = max((b["mass"] for b in bands), default=1)
    for b in bands:
        b["intensity"] = round(b["mass"] / mass_max, 6)
        b["label"] = " + ".join(str(s) for s in b["sizes"])
    return {"model": "log-linear interpolation over the ladder range (not a calibrated agarose simulation)",
            "ladder": ladder, "ladder_sizes": rungs,
            "ladder_bands": [{"size": s, "rf": rf(s)} for s in rungs],
            "range_bp": [lo, hi], "min_visible_bp": min_visible,
            "hidden_fragments": sorted(s for s in sizes if s < min_visible),
            "bands": bands}


def parse_sequence(text: str) -> tuple[str, str, list[str]]:
    """FASTA (first record) or bare DNA; returns (name, sequence, warnings)."""
    text = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ToolError("invalid_input", "sequence is empty", "sequence")
    name, lines, started = "sequence", [], False
    records = 0
    for line in text.split("\n"):
        if line.startswith(">"):
            records += 1
            if records == 1:
                name = line[1:].strip() or "sequence"
                started = True
                continue
            break
        if not started and line.startswith(";"):
            continue
        lines.append(re.sub(r"[\s\d]", "", line))
    seq = "".join(lines).upper()
    warnings = []
    if records > 1:
        warnings.append("more than one record found; only the first one is digested")
    if not seq:
        raise ToolError("invalid_input", f"sequence '{name}' is empty", "sequence")
    if len(seq) > MAX_SEQUENCE:
        raise ToolError("resource", f"sequence longer than {MAX_SEQUENCE:,} bp", "sequence")
    bad = sorted(set(seq) - ALPHABET)
    if bad:
        raise ToolError("invalid_input", f"sequence '{name}' contains invalid characters: {''.join(bad)}", "sequence")
    if "U" in seq:
        seq = seq.replace("U", "T")
        warnings.append("U read as T (RNA input treated as the corresponding DNA)")
    amb = sum(1 for c in seq if c not in BASES)
    if amb:
        warnings.append(f"{amb} ambiguous base(s): a site only matches when every base is allowed by the "
                        "IUPAC code, so ambiguous positions can hide real sites")
    return name, seq, warnings


def parse_enzymes(raw) -> list[str]:
    if isinstance(raw, (list, tuple)):
        items = [str(x) for x in raw]
    else:
        items = [x for x in re.split(r"[,\s;]+", str(raw or "")) if x]
    if not items:
        raise ToolError("invalid_parameter", "no enzyme selected", "enzymes")
    lower = {k.lower(): k for k in ENZYMES}
    out, seen = [], set()
    for it in items:
        key = lower.get(it.lower())
        if key is None:
            raise ToolError("invalid_parameter", f"unknown enzyme '{it}'; {len(ENZYMES)} enzymes are available",
                            "enzymes")
        if key not in seen:
            seen.add(key)
            out.append(key)
    if len(out) > MAX_ENZYMES:
        raise ToolError("invalid_parameter", f"at most {MAX_ENZYMES} enzymes per digest", "enzymes")
    return out


def overhang_seq(seq: str, hit: dict) -> str:
    """The single-stranded overhang left by one cut, read 5'->3' on the strand that carries it ('' = blunt)."""
    n = len(seq)
    a, b = hit["cut_top"], hit["cut_bottom"]
    if a == b:
        return ""
    lo, hi = (a, b) if hit["overhang"] > 0 else (b, a)
    span = seq[lo:hi] if lo <= hi else seq[lo:] + seq[:hi]
    return span if len(span) <= n else span[:n]


def _end(kind: str, hit: dict | None, seq: str) -> dict:
    """End description of a fragment: which enzyme made it and what overhang it carries."""
    if hit is None:
        return {"kind": kind, "enzyme": None, "overhang": 0, "overhang_seq": "", "end": "molecule end"}
    ov = hit["overhang"]
    return {"kind": kind, "enzyme": hit["enzyme"], "overhang": ov, "overhang_seq": overhang_seq(seq, hit),
            "end": "5' overhang" if ov > 0 else "3' overhang" if ov < 0 else "blunt"}


def digest(seq: str, names: list[str], circular: bool) -> dict:
    hits: list[dict] = []
    for name in names:
        hits.extend(find_sites(seq, name, circular))
    hits.sort(key=lambda h: (h["cut_top"], h["start"], h["enzyme"]))
    cutting = [h for h in hits if h["cuts"]]
    by_cut: dict[int, dict] = {}
    for h in cutting:
        by_cut.setdefault(h["cut_top"], h)
    frags = fragments(seq, [h["cut_top"] for h in cutting], circular)
    pos = sorted(by_cut)
    if pos:
        for f in frags:
            left = (f["start"] - 1) % len(seq)
            right = f["end"] % len(seq)
            f["left_end"] = _end("left", by_cut.get(left), seq)
            f["right_end"] = _end("right", by_cut.get(right), seq)
    per_enzyme = []
    for name in names:
        own = [h for h in hits if h["enzyme"] == name]
        enz = ENZYMES[name]
        per_enzyme.append({"enzyme": name, "site": enz["site"], "type": enz["type"],
                           "fcut": enz["fcut"], "rcut": enz["rcut"],
                           "overhang": enz["rcut"] - enz["fcut"],
                           "end": ("5' overhang" if enz["rcut"] > enz["fcut"] else
                                   "3' overhang" if enz["rcut"] < enz["fcut"] else "blunt"),
                           "palindromic": is_palindromic(enz),
                           "sites": len(own), "cuts": sum(1 for h in own if h["cuts"]),
                           "positions": [h["cut_top"] + 1 for h in own if h["cuts"]]})
    return {"hits": hits, "cuts": [h["cut_top"] + 1 for h in cutting], "fragments": frags,
            "per_enzyme": per_enzyme, "n_cuts": len(cutting), "n_fragments": len(frags),
            "length": len(seq), "circular": circular}


class RestrictionTool(NativeTool):
    method = ("Restriction site search with an explicit IUPAC table + fragment list + log-linear virtual gel "
              "(independent implementation, standard library only)")
    references = [
        "Roberts RJ, Vincze T, Posfai J, Macelis D (2010) REBASE - a database for DNA restriction and "
        "modification. Nucleic Acids Res 38:D234-D236. (Recognition sites are catalogue facts; no REBASE "
        "file is redistributed.)",
        "Helling RB, Goodman HM, Boyer HW (1974) Analysis of endonuclease R-EcoRI fragments of DNA from "
        "lambdoid bacteriophages by agarose gel electrophoresis. J Virol 14(5):1235-1244.",
        "Biopython 1.85 Bio.Restriction: test-time oracle for every enzyme entry; no code included.",
    ]
    validation = {"oracle": "Bio.Restriction (Biopython 1.85) executed on random and designed sequences",
                  "golden": "references/golden/native/restriction_biopython.json",
                  "test": "tests/test_native_restriction.py"}
    spec = ToolSpec(
        id="native.restriction", name="restriction", version="1.0.0", suite="LocalBench native",
        purpose="Find restriction sites, list the resulting fragments and lay them out on a virtual gel",
        backend="python:localbench.native.restriction",
        params=[
            Param("sequence", "sequence", label="DNA sequence (FASTA or plain)", required=True,
                  level="parameter", seq_type="nucleotide", formats=["fasta"]),
            Param("enzymes", "string", label="Enzymes (comma separated)", required=True, level="parameter",
                  default="EcoRI,HindIII", help=f"{len(ENZYMES)} enzymes available; at most {MAX_ENZYMES} per digest"),
            Param("circular", "boolean", label="Circular molecule (plasmid)", default=False, level="standard",
                  help="Sites and fragments wrap across the origin"),
            Param("ladder", "choice", label="Size marker", default="1kb", level="standard",
                  choices=[["1kb", "1 kb ladder"], ["100bp", "100 bp ladder"], ["none", "no marker"]]),
            Param("min_visible", "integer", label="Smallest visible fragment (bp)", default=20, minimum=1,
                  maximum=10000, level="additional", help="Shorter fragments are listed but not drawn"),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "sites, fragments and gel bands"}],
        resources={"timeout_s": 120, "max_input_mb": 10, "cpu": "low"},
        groups=["nucleotide"],
        status={"cut_positions": "validated against Bio.Restriction (Biopython 1.85)",
                "gel": "log-linear model, not a calibrated agarose simulation"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        text = inputs.get("sequence")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "input 'sequence' (DNA) is required", "sequence")
        name, seq, warnings = parse_sequence(text)
        names = parse_enzymes(params.get("enzymes"))
        short = [n for n in names if len(ENZYMES[n]["site"]) > len(seq)]
        if short:
            warnings.append(f"sequence is shorter than the recognition site of {', '.join(short)}")
        return {"sequence": f">{name}\n{seq}\n"}, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        name, seq, warnings = parse_sequence(inputs["sequence"])
        names = parse_enzymes(params.get("enzymes"))
        circular = bool(params.get("circular", False))
        res = digest(seq, names, circular)
        off_end = [h for h in res["hits"] if not h["cuts"]]
        if off_end:
            warnings.append(f"{len(off_end)} site(s) found whose cut falls outside the linear molecule; "
                            "they are listed but do not cut")
        if circular and res["n_cuts"] == 0:
            warnings.append("no cut: an uncut circular molecule does not migrate like a linear fragment of the "
                            "same length (supercoiled/nicked forms run differently); the band is indicative only")
        gel = gel_lanes(res["fragments"], str(params.get("ladder", "1kb")), int(params.get("min_visible", 20)))
        if any(b["co_migrating"] for b in gel["bands"]):
            warnings.append("some fragments co-migrate (shown as one band)")
        res.update(name=name, gel=gel, warnings=warnings,
                   fragment_sizes=sorted((f["length"] for f in res["fragments"]), reverse=True))
        return res

    def evidence_results(self, result: dict) -> list:
        subject = f"{result['name']} ({result['length']} bp, {'circular' if result['circular'] else 'linear'})"
        return [{"name": "cut_positions", "value": ",".join(str(c) for c in result["cuts"]) or "none",
                 "unit": "bp", "subject": subject},
                {"name": "fragments", "value": result["n_fragments"], "unit": "fragments", "subject": subject},
                {"name": "fragment_sizes", "value": ",".join(str(s) for s in result["fragment_sizes"]),
                 "unit": "bp", "subject": subject}]

    def table(self, result: dict) -> tuple[list, list]:
        head = ["fragment", "start", "end", "length_bp", "form", "left_enzyme", "left_end", "left_overhang",
                "right_enzyme", "right_end", "right_overhang"]
        rows = []
        for i, f in enumerate(result["fragments"]):
            le, re_ = f.get("left_end", {}), f.get("right_end", {})
            rows.append([i + 1, f["start"], f["end"], f["length"], f["form"],
                         le.get("enzyme") or "", le.get("end", "molecule end"), le.get("overhang_seq", ""),
                         re_.get("enzyme") or "", re_.get("end", "molecule end"), re_.get("overhang_seq", "")])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 32.0 + len(inputs.get("sequence", "")) * 6 / 2**20


TOOL = RestrictionTool()
