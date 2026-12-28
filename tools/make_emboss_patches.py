"""Produce patched copies of EMBOSS sources needed to run on Windows x64 (MSYS2), without touching
the pristine source tree. Each patch is written as a unified diff in references/emboss-patches/.

    python -I tools/make_emboss_patches.py
"""
import difflib
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "sources" / "emboss" / "EMBOSS-6.6.0"
OUT = ROOT / "references" / "emboss-patches"
OUT.mkdir(parents=True, exist_ok=True)

PATCHES = [
    {
        "id": "0001-ajfmt-va_list-windows-x64",
        "file": "ajax/core/ajfmt.c",
        "why": ("ajfmt.c assumes the System V x86_64 ABI, where va_list is an array type and passing it to a "
                "helper advances the caller's list. On Windows x64 (MSYS2/Cygwin/MinGW) va_list is a plain "
                "pointer copied by value, so argument walking is corrupted and every program segfaults in "
                "ajFmtPuts during embInit. Fix: use the va_list* branch on Windows."),
        "pattern": re.compile(r"#if defined\(__x86_64__\) \|\| defined\(__amd64__\) \|\| defined\(__EM64T__\) \|\|"
                              r"[ \t]*\\\r?\n[ \t]*defined\(__PPC__\) && defined\(_CALL_SYSV\)"),
        "replacement": (
            "/* LocalBench patch 0001: Windows x64 passes va_list by value (plain pointer); use va_list* there. */\n"
            "#if ((defined(__x86_64__) || defined(__amd64__) || defined(__EM64T__)) && \\\n"
            "     !defined(__CYGWIN__) && !defined(_WIN32)) ||  \\\n"
            "    defined(__PPC__) && defined(_CALL_SYSV)"),
    },
]

for p in PATCHES:
    src = SRC / p["file"]
    text = src.read_bytes().decode("latin-1")
    if len(p["pattern"].findall(text)) != 1:
        raise SystemExit(f"{p['id']}: anchor not found exactly once")
    new = p["pattern"].sub(lambda m: p["replacement"], text)
    (OUT / pathlib.Path(p["file"]).name).write_bytes(new.encode("latin-1"))
    diff = difflib.unified_diff(text.splitlines(True), new.splitlines(True),
                                f"a/{p['file']}", f"b/{p['file']}")
    (OUT / f"{p['id']}.patch").write_text(f"# {p['why']}\n" + "".join(diff), encoding="latin-1")
    print("wrote", p["id"])
