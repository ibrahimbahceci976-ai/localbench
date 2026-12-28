"""Parse EMBOSS text outputs into structured results (shared by UI, exports and validation)."""
from __future__ import annotations

import re

VOLATILE = re.compile(r"^# Rundate: .*$", re.M)


def normalise(text: str) -> str:
    """Remove the only run-dependent line EMBOSS writes (alignment header Rundate)."""
    return VOLATILE.sub("# Rundate: <normalised>", text)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pepstats(text: str) -> list[dict]:
    out = []
    for block in re.split(r"(?=^PEPSTATS of )", text, flags=re.M):
        if not block.startswith("PEPSTATS of"):
            continue
        m = re.match(r"PEPSTATS of (\S+) from (\d+) to (\d+)", block)
        r = {"sequence": m.group(1), "from": int(m.group(2)), "to": int(m.group(3))}
        pats = {
            "molecular_weight": r"Molecular weight\s*=\s*([\d.]+)", "residues": r"Residues\s*=\s*(\d+)",
            "average_residue_weight": r"Average Residue Weight\s*=\s*([\d.]+)", "charge": r"Charge\s*=\s*([-\d.]+)",
            "isoelectric_point": r"Isoelectric Point\s*=\s*([\d.]+|None)",
            "a280_reduced": r"A280 Molar Extinction Coefficients\s*=\s*(\d+) \(reduced\)",
            "a280_cystine": r"A280 Molar Extinction Coefficients\s*=\s*\d+ \(reduced\)\s+(\d+) \(cystine bridges\)",
            "a280_1mgml_reduced": r"A280 Extinction Coefficients 1mg/ml\s*=\s*([\d.]+) \(reduced\)",
            "a280_1mgml_cystine": r"A280 Extinction Coefficients 1mg/ml\s*=\s*[\d.]+ \(reduced\)\s+([\d.]+)",
            "inclusion_body_improbability": r"Improbability of expression in inclusion bodies\s*=\s*([\d.]+)",
        }
        for k, p in pats.items():
            mm = re.search(p, block)
            r[k] = _f(mm.group(1)) if mm else None
        r["composition"] = [{"code": a, "name": n, "number": int(c), "mole_pct": float(mp), "dayhoff": float(d)}
                            for a, n, c, mp, d in re.findall(
                                r"^([A-Z])\s*=\s*(\S+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)", block, re.M)]
        r["properties"] = [{"property": p, "residues": res, "number": int(n), "mole_pct": float(mp)}
                           for p, res, n, mp in re.findall(r"^([\w-]+)\s+(\([A-Z+]+\))\s+(\d+)\s+([\d.]+)",
                                                           block, re.M)]
        out.append(r)
    return out


def iep(text: str) -> list[dict]:
    out = []
    for block in re.split(r"(?=^IEP of )", text, flags=re.M):
        if not block.startswith("IEP of"):
            continue
        m = re.match(r"IEP of (\S+) from (\d+) to (\d+)", block)
        pi = re.search(r"Isoelectric Point\s*=\s*([\d.]+|None)", block)
        rows = [{"ph": float(a), "bound": float(b), "charge": float(c)} for a, b, c in
                re.findall(r"^\s*([\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*$", block, re.M)]
        out.append({"sequence": m.group(1), "from": int(m.group(2)), "to": int(m.group(3)),
                    "isoelectric_point": _f(pi.group(1)) if pi else None, "curve": rows})
    return out


def alignment(text: str) -> list[dict]:
    out = []
    for block in re.split(r"(?=^#=+\n#\n# Aligned_sequences)", text, flags=re.M):
        if "# Aligned_sequences" not in block:
            continue
        g = lambda p: (re.search(p, block, re.M) or [None, None])[1]  # noqa: E731
        ident = re.search(r"# Identity:\s+(\d+)/(\d+) \(\s*([\d.]+)%\)", block)
        sim = re.search(r"# Similarity:\s+(\d+)/(\d+) \(\s*([\d.]+)%\)", block)
        gaps = re.search(r"# Gaps:\s+(\d+)/(\d+) \(\s*([\d.]+)%\)", block)
        names = re.findall(r"^# \d: (\S+)", block, re.M)
        body = block.split("#=======================================", 2)[-1]
        out.append({"seq_a": names[0] if names else None, "seq_b": names[1] if len(names) > 1 else None,
                    "matrix": g(r"^# Matrix: (\S+)"), "gap_penalty": _f(g(r"^# Gap_penalty: (\S+)")),
                    "extend_penalty": _f(g(r"^# Extend_penalty: (\S+)")), "length": int(g(r"^# Length: (\d+)") or 0),
                    "identity": int(ident.group(1)) if ident else None, "identity_pct": _f(ident.group(3)) if ident else None,
                    "similarity": int(sim.group(1)) if sim else None, "similarity_pct": _f(sim.group(3)) if sim else None,
                    "gaps": int(gaps.group(1)) if gaps else None, "gaps_pct": _f(gaps.group(3)) if gaps else None,
                    "score": _f(g(r"^# Score: (\S+)")), "alignment_text": body.strip("\n")})
    return out


def pepinfo(text: str) -> dict:
    sections = []
    for block in re.split(r"(?=^Printing out )", text, flags=re.M):
        m = re.match(r"Printing out (.+?) in (\S+) from position (\d+) to (\d+)", block)
        if not m:
            continue
        rows = [(int(p), r, _f(v)) for p, r, v in re.findall(r"^\s*(\d+)\s+([A-Z*])\s+([-\d.]+)\s*$", block, re.M)]
        sections.append({"title": m.group(1), "sequence": m.group(2), "values": rows})
    return {"sections": sections}


def graph_dat(text: str) -> dict:
    meta, pts = {}, []
    for line in text.splitlines():
        if line.startswith("##"):
            k, _, v = line[2:].partition(" ")
            meta.setdefault(k, v.strip())
        elif line.strip() and not line.startswith("#"):
            parts = line.split()
            if len(parts) >= 2:
                pts.append((float(parts[0]), float(parts[1])))
    return {"title": meta.get("Maintitle", ""), "xtitle": meta.get("Xtitle", ""), "ytitle": meta.get("Ytitle", ""),
            "points": pts}


PARSERS = {"pepstats": pepstats, "iep": iep, "needle": alignment, "water": alignment, "pepinfo": pepinfo}
