"""Select the minimal relevant EMBOSS sources for one application (never the whole repository).

bundle = application .c + its .acd + bodies of the nucleus (emb*) functions it calls, transitively
up to `depth`, + the default data files it reads (if small). AJAX library calls are listed by name
only (they are generic I/O/string utilities), which keeps prompts small.
"""
from __future__ import annotations

import pathlib
import re

from ..fsutil import ROOT

EMBOSS = ROOT / "sources" / "emboss" / "EMBOSS-6.6.0"
_CALL = re.compile(r"\b(emb[A-Z]\w+)\s*\(")
_AJCALL = re.compile(r"\b(aj[A-Z]\w+)\s*\(")


def _function_index() -> dict[str, tuple[pathlib.Path, str]]:
    idx = {}
    for f in (EMBOSS / "nucleus").glob("*.c"):
        txt = f.read_text(encoding="latin-1")
        for m in re.finditer(r"^(?:static\s+)?[\w\s\*]+?\b(emb[A-Z]\w+)\s*\([^;{]*\)\s*\{", txt, re.M):
            start = txt.rfind("\n/* @func", 0, m.start())
            start = start if start != -1 and m.start() - start < 6000 else m.start()
            depth, i = 0, txt.index("{", m.end() - 1)
            for j in range(i, len(txt)):
                if txt[j] == "{":
                    depth += 1
                elif txt[j] == "}":
                    depth -= 1
                    if depth == 0:
                        idx[m.group(1)] = (f, txt[start:j + 1])
                        break
    return idx


def build_bundle(tool: str, depth: int = 2, max_data_bytes: int = 20000) -> dict:
    app = (EMBOSS / "emboss" / f"{tool}.c").read_text(encoding="latin-1")
    acd = (EMBOSS / "emboss" / "acd" / f"{tool}.acd").read_text(encoding="latin-1")
    idx = _function_index()
    wanted, frontier = {}, set(_CALL.findall(app))
    for _ in range(depth):
        nxt = set()
        for name in sorted(frontier):
            if name in idx and name not in wanted:
                wanted[name] = idx[name]
                nxt |= set(_CALL.findall(idx[name][1]))
        frontier = nxt
    data = {}
    defaults = re.findall(r'default:\s*"(E[\w.]+)"', acd)
    if "matrixf:" in acd:
        defaults.append("EBLOSUM62")  # ACD built-in default for protein comparisons
    for d in defaults:
        p = EMBOSS / "emboss" / "data" / d
        if p.exists() and p.stat().st_size <= max_data_bytes:
            data[d] = p.read_text(encoding="latin-1")
    aj = sorted(set(_AJCALL.findall(app)))
    parts = [f"=== emboss/{tool}.c ===\n{app}", f"=== emboss/acd/{tool}.acd ===\n{acd}"]
    for name, (f, body) in wanted.items():
        parts.append(f"=== {f.relative_to(EMBOSS).as_posix()} :: {name} ===\n{body}")
    for name, txt in data.items():
        parts.append(f"=== emboss/data/{name} ===\n{txt}")
    parts.append("=== AJAX library functions called (not included) ===\n" + ", ".join(aj))
    text = "\n\n".join(parts)
    return {"tool": tool, "text": text, "chars": len(text), "nucleus_functions": sorted(wanted),
            "data_files": sorted(data), "ajax_calls": aj}


SYSTEM_PROMPT = (
    "You are a scientific software engineer. Reconstruct the algorithm of the EMBOSS application from the "
    "provided C source, ACD definition and data files, and write an independent, dependency-free Python 3 "
    "implementation that reproduces EMBOSS numerical results and output format exactly for protein input. "
    "State every assumption; list any behaviour you could not determine from the given sources."
)


def user_prompt(bundle: dict) -> str:
    return ("Task: implement `{tool}` as a single Python module with a function run(sequences, **params) -> str "
            "returning the exact text EMBOSS writes to -outfile, plus a CLI. Include unit tests.\n\n"
            "Sources:\n\n{text}").format(tool=bundle["tool"], text=bundle["text"])
