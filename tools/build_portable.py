"""Build exports/LocalBench_portable.zip: a Windows copy that needs nothing installed (bundled embeddable CPython 3.11.9).

Run: .venv/Scripts/python.exe -I tools/build_portable.py
Contents: engine, web app, EMBOSS 6.6.0 binaries/data (without the TAXONOMY/OBO databases the five tools never
read), the five ACD files, golden data, examples, reports and the academic documents. No job history, no
state DB, no sources/toolchains. Zip entries use forward slashes.
"""
import hashlib
import os
import pathlib
import shutil
import stat
import sys
import tempfile
import zipfile

SRC = pathlib.Path(__file__).resolve().parents[1]
OUT = SRC / "exports" / "LocalBench_portable.zip"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "snapshots")

# Official Windows embeddable CPython (python.org), bundled so the target machine needs no installation.
# Verified 2026-11-29 against python.org API release_file record: md5 6d9aa08531d48fcc261ba667e2df17c4, 11249023 bytes.
EMBED = SRC / "vendor" / "python-3.11.9-embed-amd64.zip"
EMBED_SHA256 = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"

BAT = r"""@echo off
rem LocalBench - tasinabilir surum. Gomulu Python (python\) kullanilir; yoksa sistemdeki Python 3.11+ aranir.
cd /d "%~dp0"
set "PY="
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
if defined PY goto run
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.11+ kurun
  echo ^(kurulumda "Add python.exe to PATH" kutusunu isaretleyin^) ve tekrar calistirin.
  pause
  exit /b 1
)
:run
set "PYTHONPATH=%~dp0engine"
echo LocalBench baslatiliyor: http://127.0.0.1:8770
%PY% applications\web\server.py %*
pause
"""

README = """LocalBench - tasinabilir surum
===========================

1. Windows 10/11 (64-bit) yeterlidir. Hicbir sey kurmaniz gerekmez: Python 3.11.9 (python.org'un resmi
   "embeddable" paketi) python\ klasorunde hazir gelir ve yalnizca bu klasorde calisir; sisteme kurulmaz.
2. Zip'i bir klasore ACIN (zip icinden calistirmayin). Yolda bosluk / Turkce karakter olmamasi en guvenlisidir,
   ornegin C:\\LocalBench
3. LocalBench.bat dosyasina cift tiklayin. Tarayici kendiliginden acilir; acilmazsa http://127.0.0.1:8770
4. Kapatmak icin siyah pencereyi kapatin.

- Ornek veriler: examples\\README.md (protein, DNA ve hata senaryolari, beklenen sonuclarla)
- Belgeler: PROJECT_OVERVIEW.md, SCIENTIFIC_GUIDE.md, VALIDATION_REPORT.md
- Her sey yerel calisir; internete veri gonderilmez, ucretli API cagrisi kapalidir.
- Klasik arayuz: http://127.0.0.1:8770/classic
"""


def _force(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        dst = pathlib.Path(t) / "LocalBench"

        def tree(rel, ignore=SKIP):
            shutil.copytree(SRC / rel, dst / rel, ignore=ignore)

        def file(rel):
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SRC / rel, dst / rel)

        for d in ["engine", "applications/web", "config", "checkpoints", "library", "validation/emboss/inputs",
                  "references/golden", "examples", "reports", "deployment"]:
            tree(d)
        tree("references/emboss-6.6.0", ignore=shutil.ignore_patterns("TAXONOMY", "OBO"))
        (dst / "applications/jobs").mkdir(parents=True)
        for tl in ["pepstats", "iep", "pepinfo", "needle", "water"]:
            file(f"sources/emboss/EMBOSS-6.6.0/emboss/acd/{tl}.acd")
        for f in ["research/abliteration_models.json", "research/abliteration_openapi.json", "README.md", "PROJECT_OVERVIEW.md", "SCIENTIFIC_GUIDE.md",
                  "VALIDATION_REPORT.md", "FINAL_REPORT.md", "PROJECT_STATUS.md", "UI_DESIGN_REPORT.md",
                  "UI_REFINEMENT_REPORT.md", "PROJECT_MANIFEST.json"]:
            file(f)
        if hashlib.sha256(EMBED.read_bytes()).hexdigest() != EMBED_SHA256:
            sys.exit(f"{EMBED} does not match the verified checksum; refusing to bundle it")
        with zipfile.ZipFile(EMBED) as z:
            z.extractall(dst / "python")
        (dst / "LocalBench.bat").write_text(BAT, encoding="ascii", newline="\r\n")
        (dst / "BENI_OKU.txt").write_text(README, encoding="utf-8")

        OUT.parent.mkdir(exist_ok=True)
        tmp = OUT.with_suffix(".tmp")
        n = 0
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in sorted(dst.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(dst.parent).as_posix())
                    n += 1
        os.replace(tmp, OUT)
        for p in dst.rglob("*"):
            if p.is_file():
                os.chmod(p, stat.S_IWRITE)
    print(f"{OUT} : {n} files, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
