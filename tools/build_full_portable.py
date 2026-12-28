"""Build the full portable Windows package: every installed component, nothing to install on the target machine.

    .venv\\Scripts\\python.exe tools\\build_full_portable.py [OUT_DIR]        (default: exports\\)

Writes OUT_DIR/LocalBench/ (the unpacked package) and OUT_DIR/LocalBench_tasinabilir_tam.zip. Everything comes from what is
already installed and tested on this machine (nothing is downloaded here):
  python\\      CPython 3.11 (copied from the .venv's base install) + the .venv packages (Biopython, pydna, primer3-py,
                DNA Chisel, DNA Features Viewer, bcbio-gff, pytest ...)
  python313\\   CPython 3.13 (base of .venv-oc) + the .venv-oc packages: OpenCloning backend, edlib (local build)
  toolchains\\plannotate\\  pLannotate site-packages incl. the openly licensed databases (Swiss-Prot CC BY 4.0, Rfam
                CC0), BLAST+, DIAMOND, ripgrep, Infernal (+ msys-2.0.dll), pLannotate source (GPL-3.0, with the two
                unlicensed data tables removed and the removal written next to it) and licence files; the venv
                itself is not copied (it is not relocatable). The SnapGene and FPbase feature compilations state no
                licence, so they are left out (see DB_SKIP / KEEP_DBS / audit_package below).
  references\\emboss-6.6.0  EMBOSS binaries + data (without the TAXONOMY/OBO databases the five tools never read)
  applications\\web\\static\\vendor  Mol*, SeqViz, Open Vector Editor
  + every file tracked by git (working tree) except SKIP_TRACKED, launchers and BENI OKU.txt.
The lighter tools/build_portable.py (embeddable Python, EMBOSS only) is unchanged.
"""
from __future__ import annotations

import io
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

SRC = pathlib.Path(__file__).resolve().parents[1]
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else SRC / "exports"
PKG = OUT / "LocalBench"
ZIP = OUT / "LocalBench_tasinabilir_tam.zip"
PYC = shutil.ignore_patterns("__pycache__", "*.pyc")
STDLIB_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages", "test", "idlelib", "tkinter",
                                     "turtledemo", "ensurepip", "lib2to3")
SITE_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "pip", "pip-*.dist-info")

# pLannotate ships four search databases. Swiss-Prot is CC BY 4.0 and Rfam is CC0, so they may be packaged; the
# SnapGene common-features and FPbase compilations state no licence at all, and THIRD_PARTY_NOTICES.md already
# records that they must not go into a distributed package. Both the BLAST/DIAMOND index files (snapgene.n*,
# fpbase.dmnd) and the annotation tables (data/snapgene.csv, data/fpbase.csv) are therefore skipped here, and the
# copied databases.yml is trimmed to the databases that are actually present, so pLannotate does not look for
# missing files.
KEEP_DBS = ("Rfam", "swissprot")
DB_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "pip", "pip-*.dist-info", "snapgene.*", "fpbase.*")


def _top_level_key(line: str) -> str | None:
    """The database name a line opens, or None if the line is not a top-level key.

    A top-level key starts in column 0 and its name is followed by ':'. The name may be quoted and the line may
    carry a trailing comment or an inline value, so neither "ends with ':'" nor "the first word" is enough:
    `snapgene:  # unlicensed` and `"snapgene": {...}` both open the snapgene block.
    """
    if not line[:1].strip() or line.lstrip().startswith("#"):
        return None
    head = line.split(":", 1)
    if len(head) < 2:
        return None
    name = head[0].strip().strip("\"'")
    return name if name and not name[0].isspace() else None


def trim_databases_yml(text: str, keep: tuple[str, ...] = KEEP_DBS) -> str:
    """Keep only the named top-level blocks of pLannotate's databases.yml.

    The file is a flat mapping of database name -> settings. The packaging venv has no YAML parser, so the blocks
    are cut by hand -- and the result is verified: if the kept keys are not exactly `keep`, the build stops
    instead of shipping a file that silently lost a database or silently kept an unlicensed one.
    """
    out, keeping, kept = [], True, []
    for line in text.splitlines(keepends=True):
        name = _top_level_key(line)
        if name is not None:
            keeping = name in keep
            if keeping:
                kept.append(name)
        if keeping:
            out.append(line)
    if sorted(kept) != sorted(keep):
        raise ValueError(f"databases.yml trimming kept {kept}, expected {list(keep)}: the file's layout changed, "
                         "check it by hand before packaging")
    return "".join(out)


# A distributed package must not carry the SnapGene / FPbase compilations in any shape -- not as a BLAST index, not
# as an annotation table, and not inside the pLannotate source archive either. DB_SKIP only filters file names
# while copying, so the archive slipped through until 23 Dec 2026; audit_package() is the check that reads inside
# archives, and it runs after the package is written.
FORBIDDEN_DATA = ("snapgene.", "fpbase.")
FORBIDDEN_PREFIXES = ("snapgene_", "snapgene-", "fpbase_", "fpbase-")
FORBIDDEN_DIRS = frozenset({"snapgene", "fpbase"})
DATA_EXTS = (
    ".csv", ".tsv", ".json", ".yaml", ".yml", ".fasta", ".fa", ".fna", ".faa", ".gb", ".gbk",
    ".dmnd", ".nin", ".nhr", ".nsq", ".ndb", ".not", ".ntf", ".nto", ".pin", ".phr", ".psq",
    ".gz", ".bz2", ".xz",
)
ZIP_SUFFIXES = (".zip", ".whl", ".egg", ".jar")
TAR_SUFFIXES = (".tar.gz", ".tgz", ".tar", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")
ARCHIVE_SUFFIXES = TAR_SUFFIXES + ZIP_SUFFIXES
# Exact path allowlist for MIT OpenCloning's SnapGene plasmid URL dictionary (names -> public web URLs, NOT
# pLannotate's unlicensed feature/sequence compilation; required by opencloning.catalogs on import).
ALLOWED_PATHS = frozenset({
    "python313/Lib/site-packages/opencloning/catalogs/snapgene.yaml",
})


def forbidden_name(name: str) -> bool:
    """True for a SnapGene/FPbase data file. Biopython's SnapGeneIO.py and plain code/notes are not flagged."""
    p = pathlib.PurePosixPath(name.replace("\\", "/"))
    base = p.name.lower()
    if base.startswith(FORBIDDEN_DATA):
        return True
    if any(base.endswith(ext) for ext in DATA_EXTS):
        if base.startswith(FORBIDDEN_PREFIXES):
            return True
        if any(seg.lower() in FORBIDDEN_DIRS for seg in p.parts[:-1]):
            return True
    return False


def _scan_archive_bytes(prefix: str, low_name: str, raw: bytes, depth: int = 0, max_depth: int = 3) -> list[str]:
    """Recursively inspect zip/tar/whl/egg/jar archives (and nested archives up to max_depth) for forbidden files."""
    hits: list[str] = []
    try:
        if low_name.endswith(ZIP_SUFFIXES):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    mname = info.filename
                    if forbidden_name(mname):
                        hits.append(f"{prefix}!{mname}")
                    elif depth < max_depth and mname.lower().endswith(ARCHIVE_SUFFIXES):
                        hits.extend(_scan_archive_bytes(f"{prefix}!{mname}", mname.lower(), z.read(mname), depth + 1, max_depth))
        else:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as t:
                for m in t.getmembers():
                    if not m.isfile():
                        continue
                    mname = m.name
                    if forbidden_name(mname):
                        hits.append(f"{prefix}!{mname}")
                    elif depth < max_depth and mname.lower().endswith(ARCHIVE_SUFFIXES):
                        fh = t.extractfile(m)
                        if fh is not None:
                            hits.extend(_scan_archive_bytes(f"{prefix}!{mname}", mname.lower(), fh.read(), depth + 1, max_depth))
    except (tarfile.TarError, zipfile.BadZipFile, OSError, EOFError) as e:
        hits.append(f"{prefix}!<okunamadi: {e}>")
    return hits


def archive_members(path: pathlib.Path) -> list[str]:
    low = path.name.lower()
    if low.endswith(ZIP_SUFFIXES):
        with zipfile.ZipFile(path) as z:
            return z.namelist()
    with tarfile.open(path, mode="r:*") as t:
        return t.getnames()


def strip_source_archive(src: pathlib.Path, dst: pathlib.Path) -> list[str]:
    """Copy a .tar.gz leaving out the unlicensed data tables. Returns the member names that were dropped."""
    dropped = []
    with tarfile.open(src) as old, tarfile.open(dst, "w:gz") as new:
        for m in old.getmembers():
            if forbidden_name(m.name):
                dropped.append(m.name)
                continue
            new.addfile(m, old.extractfile(m) if m.isfile() else None)
    return dropped


def _testdata_has_forbidden_db(path: pathlib.Path) -> bool:
    """Detect SnapGene/FPbase annotation records inside testdata JSON/CSV expectation files."""
    import csv as _csv
    import json as _json

    low = path.name.lower()
    if low.endswith(".json"):
        data = _json.loads(path.read_text(encoding="utf-8"))
        examples = data.get("examples", {}) if isinstance(data, dict) else {}
        if isinstance(examples, dict):
            for ex in examples.values():
                if isinstance(ex, dict):
                    for ann in ex.get("annotations", ()):
                        if isinstance(ann, dict) and str(ann.get("database", "")).lower() in ("snapgene", "fpbase"):
                            return True
        return False
    if low.endswith(".csv"):
        with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            for row in _csv.DictReader(fh):
                db = str(row.get("db") or row.get("database") or "").strip().lower()
                if db in ("snapgene", "fpbase"):
                    return True
    return False


def audit_package(root: pathlib.Path) -> list[str]:
    """Every SnapGene/FPbase data file in the package, loose, inside (nested) archives, or in testdata records."""
    hits = []
    for f in root.rglob("*"):
        if not f.is_file():
            continue
        rel_path = f.relative_to(root).as_posix()
        if rel_path in ALLOWED_PATHS:
            continue
        if forbidden_name(rel_path):
            hits.append(rel_path)
        elif f.name.lower().endswith(ARCHIVE_SUFFIXES):
            hits.extend(_scan_archive_bytes(rel_path, f.name.lower(), f.read_bytes()))
        elif "testdata" in [seg.lower() for seg in pathlib.PurePosixPath(rel_path).parts[:-1]] and f.suffix.lower() in (".json", ".csv"):
            try:
                if _testdata_has_forbidden_db(f):
                    hits.append(f"{rel_path}!<icerik: snapgene/fpbase kaydi>")
            except Exception as e:
                hits.append(f"{rel_path}!<okunamadi: {e}>")
    return sorted(hits)


SOURCE_NOTE = """pLannotate kaynak arsivi - bu paketteki durum
============================================

Arsiv: {name}
Ust kaynak: pLannotate commit fa77888f929db3a240ebf49c4266318953601029 (GPL-3.0)
  https://github.com/barricklab/pLannotate/archive/fa77888f929db3a240ebf49c4266318953601029.tar.gz

Bu arsiv ust kaynaktaki arsivin aynisidir, SU IKI VERI DOSYASI CIKARILMISTIR:
{dropped}

Neden: bu iki derlemenin (SnapGene ortak ozellikler, FPbase) lisansi kaynaginda belirtilmemistir; lisans
netlesene dek dagitilan pakete konmaz (bkz. THIRD_PARTY_NOTICES.md ve VERI-TABANLARI.txt). Cikarilan dosyalar
pLannotate'in kendi kodu degil, veri tablolaridir; kodun tamami bu arsivde durur.

Dokunulmamis arsivi yukaridaki adresten indirebilirsiniz.
"""

# EMBOSS is GPL-2 and this package ships its binaries, which triggers two duties: the licence text must
# travel with them, and the corresponding source must be offered. The text is copied in full (COPYING and
# LICENSE from the exact tree the binaries were built from). For the source, GPL-2 section 3(b) allows a
# written offer instead of 113 MB of tarball; the offer below names the upstream archive and pins the
# sha256 that tools/build_emboss.sh verified, so anyone can fetch the identical bytes.
EMBOSS_SOURCE_NOTE = """EMBOSS 6.6.0 - kaynak kod ve lisans
===================================

Bu paketteki references\\emboss-6.6.0\\bin icindeki calistirilabilir dosyalar (pepstats, iep, pepinfo,
needle, water) EMBOSS 6.6.0'dan derlenmistir. EMBOSS, GNU General Public License surum 2 ile lisanslidir.
Lisans metninin tamami: licenses\\EMBOSS_COPYING.txt ve licenses\\EMBOSS_LICENSE.txt

Karsilik gelen kaynak kod (GPL-2 madde 3)
-----------------------------------------
Bu ikililer su arsivden, degistirilmeden derlenmistir:

  Arsiv : EMBOSS-6.6.0.tar.gz
  Adres : ftp://emboss.open-bio.org/pub/EMBOSS/EMBOSS-6.6.0.tar.gz
          (ayna: http://emboss.open-bio.org/pub/EMBOSS/EMBOSS-6.6.0.tar.gz)
  sha256: {sha256}

YAZILI TEKLIF: Bu paketi dagitan taraf, bu paketi aldiginiz tarihten itibaren en az UC YIL boyunca,
yukarida sha256'si verilen tam karsilik gelen kaynak kodu, yalnizca cogaltma ve gonderim maliyeti
karsiliginda makine tarafindan okunabilir bicimde size vermeyi taahhut eder. Talebinizi bu paketin
geldigi kanaldan iletin.

Derleme tarifi ve uygulanan resmi yamalar bu depodadir: tools/build_emboss.sh, tools/msys.ps1 ve
sources/emboss/official-fixes (yamalar EMBOSS'un kendi resmi duzeltmeleridir; baska degisiklik yoktur).

Kaynak arsivi pakete konmadi: 113 MB'tir ve yukaridaki adresten dogrulanabilir sha256 ile indirilebilir.
Tam arsivin pakete konmasini istiyorsaniz tools/build_full_portable.py icindeki EMBOSS_SHIP_SOURCE
secenegini acin.
"""

# Set to True to place the 113 MB EMBOSS source archive in the package instead of relying on the written
# offer above. Both satisfy GPL-2 section 3; this is a size/convenience choice, not a licence choice.
EMBOSS_SHIP_SOURCE = False

MAIN_BAT = r"""@echo off
rem LocalBench - tasinabilir surum. Kurulum gerekmez.
title LocalBench
cd /d "%~dp0"
set PYTHONHOME=
set "PYTHONPATH=%~dp0engine"
set PYTHONNOUSERSITE=1
set PYTHONDONTWRITEBYTECODE=1
echo LocalBench baslatiliyor... Tarayici kendiliginden acilacak.
echo Kapatmak icin bu pencereyi kapatin.
echo.
"%~dp0python\python.exe" -s applications\web\server.py %*
if errorlevel 1 echo. & echo Bir hata olustu. Bu pencerenin ekran goruntusunu gonderebilirsiniz.
pause
"""

CHECK_BAT = r"""@echo off
rem Kurulu her bileseni calistirip bagimsiz bir beklentiyle karsilastirir (2-5 dakika). Internete cikmaz.
title LocalBench bilesen kontrolu
cd /d "%~dp0"
set PYTHONHOME=
set PYTHONPATH=
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
"%~dp0python\python.exe" -s tools\portable_check.py %*
pause
"""

PLANNOTATE_BAT = r"""@echo off
rem pLannotate: plazmit dosyasini (FASTA veya GenBank) bu dosyanin uzerine surukleyip birakin.
rem Dosya verilmezse ornek plazmit (pXampl3) kullanilir. Sonuc: ciktilar\pLannotate\ klasoru.
title pLannotate
cd /d "%~dp0"
set PYTHONHOME=
set PYTHONPATH=
set "IN=%~1"
if "%IN%"=="" set "IN=%~dp0toolchains\plannotate\testdata\pXampl3.fa"
echo Girdi: %IN%
echo Calisiyor (bir plazmit icin genellikle 15-60 saniye)...
"%~dp0python\python.exe" -I -S tools\plannotate_win.py "%IN%" "%~dp0ciktilar\pLannotate"
if errorlevel 1 (echo. & echo Bir hata olustu.) else (echo. & echo Bitti: %~dp0ciktilar\pLannotate)
pause
"""

OPENCLONING_BAT = r"""@echo off
rem OpenCloning backend (API sunucusu) - yalnizca bu bilgisayarda: http://127.0.0.1:8790
rem Not: /docs sayfasi Swagger arayuzunu internetten (CDN) yukler; API'nin kendisi yereldir.
title OpenCloning backend
cd /d "%~dp0"
set PYTHONHOME=
set PYTHONPATH=
echo OpenCloning backend: http://127.0.0.1:8790/version   (kapatmak icin pencereyi kapatin)
"%~dp0python313\python.exe" -I -X utf8 -m uvicorn opencloning.main:app --host 127.0.0.1 --port 8790
pause
"""

README = """LocalBench - tam tasinabilir surum ({DATE} tarihinde paketlendi)
=============================================================

Kurulum gerekmez. Windows 10 / 11 (64 bit) icindir. Icindeki her bilesen kurulu ve test edilmistir.

CALISTIRMA
1. Zip dosyasina sag tiklayin -> "Tumunu ayikla..." (zip'in icinden dogrudan calistirmayin).
   En guvenlisi kisa bir yol: ornegin C:\\LocalBench  (bosluk veya Turkce karakter olsa da calisir; pLannotate bu
   durumda Windows'un kisa yol adlarini kullanir).
2. "LocalBench-Baslat.bat" -> uygulama. Tarayici http://127.0.0.1:8770 adresinde acilir.
3. "Bilesen-Kontrol.bat" -> butun bilesenleri gercekten calistirip sonuclari beklenenlerle karsilastirir
   (2-5 dakika). Sonunda "SONUC: 8/8 bilesen calisiyor" yazmalidir.
4. "pLannotate.bat" -> otomatik plazmit anotasyonu. Bir FASTA/GenBank dosyasini bu dosyanin uzerine surukleyin;
   sonuc (GenBank + CSV) ciktilar\\pLannotate klasorune yazilir.
   DIKKAT: bu pakette pLannotate'in dort veri tabanindan yalnizca ikisi var (Swiss-Prot, Rfam); lisansi
   belirtilmemis SnapGene ve FPbase derlemeleri konmadi. Bu yuzden ori, direnc genleri ve floresan protein gibi
   yaygin omurga ozelliklerinin bir kismi BULUNAMAZ. Bilesen kontrolu bunu ayrica yazar, pLannotate.bat da her
   calismada hangi veri tabanlarinin kurulu oldugunu bildirir. Ayrinti: toolchains\\plannotate\\VERI-TABANLARI.txt
5. "OpenCloning-Sunucu.bat" -> OpenCloning klonlama sunucusu (API), yalnizca 127.0.0.1:8790.

Windows "Bilgisayariniz korundu" uyarisi gosterirse: "Ek bilgi" -> "Yine de calistir".

GIZLILIK
Program yalnizca bu bilgisayarda calisir ve yalnizca 127.0.0.1 (yerel) adresini dinler. Istisnalar:
- OpenCloning'in "veri tabanindan getir" uc noktalari (NCBI, Addgene, iGEM...) tasarimi geregi internete gider;
  kesim, PCR, Gibson, Sanger hizalama gibi islemler yereldir.
- OpenCloning'in /docs sayfasi Swagger arayuzunu internetten yukler.
pLannotate calismalari internete cikmaz (BLAST+ kullanim raporu kapali).

ICERIK
- python\\               Python 3.11 + Biopython, pydna, primer3-py, DNA Chisel, DNA Features Viewer, bcbio-gff
- python313\\            Python 3.13 + OpenCloning backend 3.0.0 (edlib bu bilgisayarda derlendi)
- toolchains\\plannotate\\ pLannotate 1.2.5 + Swiss-Prot ve Rfam veri tabanlari, BLAST+ 2.17, DIAMOND 2.2.9,
                        Infernal 1.1.5, ripgrep 16; kaynak kod ve lisanslar: toolchains\\plannotate\\source,
                        toolchains\\plannotate\\licenses. SnapGene ve FPbase derlemeleri pakete konmadi:
                        toolchains\\plannotate\\VERI-TABANLARI.txt
- references\\emboss-6.6.0 EMBOSS 6.6.0 (resmi kaynaktan derlendi); lisans metni ve kaynak kod teklifi:
                        references\\emboss-6.6.0\\licenses
- engine\\, applications\\ LocalBench kaynak kodu;  tests\\ otomatik testler;  THIRD_PARTY_NOTICES.md lisans kayitlari

LISANS NOTU
LocalBench'in kendi kodu MIT ile lisanslidir (LICENSE). Bu pakette ayrica copyleft bilesenler vardir ve onlar
kendi lisanslarinda kalir: EMBOSS ve primer3-py (GPL-2.0+), pLannotate ve DIAMOND (GPL-3.0). Her birinin
lisans metni ve kaynak kodu/kaynak teklifi pakettedir:
- EMBOSS      references\\emboss-6.6.0\\licenses (COPYING, LICENSE, KAYNAK-NOTU.txt)
- primer3-py  python\\Lib\\site-packages\\primer3\\src\\libprimer3 (gpl-2.0.txt + tam C kaynagi)
- pLannotate  toolchains\\plannotate\\licenses + toolchains\\plannotate\\source (kaynak arsivi)
- DIAMOND     toolchains\\plannotate\\licenses\\DIAMOND_GPL-3.0.txt
Lisansi belirtilmemis SnapGene ve FPbase veri derlemeleri bu pakete konmadi. Ayrinti: THIRD_PARTY_NOTICES.md
"""


DB_NOTE = """pLannotate veri tabanlari - bu paketteki durum
==============================================

Pakette bulunanlar:
- Swiss-Prot (Release 2021_03)  - UniProt, CC BY 4.0
- Rfam 14.5                     - CC0 (kamu malina birakilmis)

Pakette BULUNMAYANLAR:
- SnapGene ortak ozellik derlemesi (snapgene.*)
- FPbase derlemesi (fpbase.*)
- Bu iki derleme pLannotate kaynak arsivinden de cikarilmistir (source\\KAYNAK-NOTU.txt).
  Paket yazildiktan sonra arsivlerin ici dahil denetlenir; bulunursa zip uretilmez.

Neden: bu iki derlemenin lisansi kaynaginda belirtilmemistir; lisans netlesene dek dagitilan pakete konmaz
(bkz. THIRD_PARTY_NOTICES.md). pLannotate'in kendisi (GPL-3.0) ve arama araclari pakette; anotasyon yalnizca
yukaridaki iki veri tabaniyla calisir, yani yaygin plazmit omurgasi ozelliklerinin bir kismi bulunamaz.

Tam veri tabani kumesini kendi bilgisayarinizda kurmak isterseniz: pLannotate'in kendi dagitimindaki
BLAST_dbs.tar.gz dosyasini indirip toolchains\\plannotate\\...\\plannotate\\data\\ altina acin
(LocalBench deposunda tools\\setup_plannotate.py bunu yapar).
"""


# The repository's own launcher expects a developer's .venv and a system Python; in the package it sits next to
# LocalBench-Baslat.bat and is the one a first-time user is as likely to double-click, so it is left out.
# research/state.db is this machine's own research log (job history, findings, API-call accounting). It is not
# needed to run anything -- localbench.state recreates an empty database on first use -- and a package handed to someone
# else should not carry one researcher's working records, so it never goes in.
SKIP_TRACKED = {"LocalBench.bat", "research/state.db"}


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "-C", str(SRC), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [f for f in out.decode("utf-8").split("\0") if f and f not in SKIP_TRACKED]


def copy_python(base: pathlib.Path, dst: pathlib.Path, site: pathlib.Path) -> None:
    dst.mkdir(parents=True)
    for f in base.iterdir():
        if f.is_file() and (f.suffix.lower() == ".dll" or f.name in ("python.exe", "pythonw.exe", "LICENSE.txt")):
            shutil.copy2(f, dst / f.name)
    shutil.copytree(base / "DLLs", dst / "DLLs", ignore=PYC)
    shutil.copytree(base / "Lib", dst / "Lib", ignore=STDLIB_SKIP)
    shutil.copytree(site, dst / "Lib" / "site-packages", ignore=SITE_SKIP)


def _force_remove(func, path, _exc) -> None:
    """Retry a removal after clearing the read-only bit.

    Some files copied into the package come from EMBOSS golden outputs and archive extractions that carry the
    read-only attribute; on Windows os.unlink then fails with WinError 5 and rebuilding the package stops before it
    starts. Clearing the bit and retrying is the documented shutil.rmtree recovery, and it only ever touches files
    under exports/LocalBench, which this build is about to recreate anyway.
    """
    os.chmod(path, 0o700)
    func(path)


def main() -> int:
    if PKG.exists():
        shutil.rmtree(PKG, onerror=_force_remove)
    PKG.mkdir(parents=True)
    oc_base = subprocess.run([str(SRC / ".venv-oc" / "Scripts" / "python.exe"), "-I", "-c",
                              "import sys; print(sys.base_prefix)"], capture_output=True, text=True,
                             check=True).stdout.strip()
    print("python 3.11 ...", flush=True)
    copy_python(pathlib.Path(sys.base_prefix), PKG / "python", SRC / ".venv" / "Lib" / "site-packages")
    print("python 3.13 + OpenCloning ...", flush=True)
    copy_python(pathlib.Path(oc_base), PKG / "python313", SRC / ".venv-oc" / "Lib" / "site-packages")

    print("pLannotate ...", flush=True)
    T, D = SRC / "toolchains" / "plannotate", PKG / "toolchains" / "plannotate"
    shutil.copytree(T / "venv" / "Lib" / "site-packages", D / "site-packages", ignore=DB_SKIP)
    dbs = D / "site-packages" / "plannotate" / "data" / "data" / "databases.yml"
    dbs.write_text(trim_databases_yml(dbs.read_text(encoding="utf-8")), encoding="utf-8")
    (D / "VERI-TABANLARI.txt").write_text(DB_NOTE, encoding="utf-8-sig", newline="\r\n")
    shutil.copytree(T / "bin", D / "bin")
    shutil.copytree(T / "infernal" / "bin", D / "infernal" / "bin")
    shutil.copy2(SRC / "toolchains" / "msys64" / "usr" / "bin" / "msys-2.0.dll", D / "infernal" / "bin")
    td = D / "testdata"
    td.mkdir()
    for fa in ("pXampl3.fa", "random_dna.fa"):
        if (T / "testdata" / fa).is_file():
            shutil.copy2(T / "testdata" / fa, td / fa)
    shutil.copy2(SRC / "tools" / "testdata" / "plannotate_open2db_annotations.json",
                 td / "example_fasta_annotations_open2db.json")
    (D / "source").mkdir()
    stripped = D / "source" / "pLannotate-fa77888-veri-cikarildi.tar.gz"
    dropped = strip_source_archive(T / "pLannotate-fa77888.tar.gz", stripped)
    (D / "source" / "KAYNAK-NOTU.txt").write_text(
        SOURCE_NOTE.format(name=stripped.name, dropped="\n".join("- " + d for d in dropped) or "- (yok)"),
        encoding="utf-8-sig", newline="\r\n")
    lic = D / "licenses"
    lic.mkdir()
    shutil.copy2(T / "bin" / "LICENSE.blast.txt", lic / "BLAST+_public_domain.txt")
    shutil.copy2(T / "build" / "infernal-1.1.5" / "LICENSE", lic / "Infernal_BSD.txt")
    rg = T / "downloads" / "rg" / "ripgrep-16.0.0-x86_64-pc-windows-msvc"
    for n in ("COPYING", "LICENSE-MIT", "UNLICENSE"):
        if (rg / n).is_file():
            shutil.copy2(rg / n, lic / f"ripgrep_{n}.txt")
    # pLannotate's own GPL-3 text: the source archive carries it, but it belongs next to the other licences
    # too, so a reader does not have to unpack a 27 MB tarball to find out what covers the toolchain.
    with tarfile.open(T / "pLannotate-fa77888.tar.gz") as tf:
        member = next((m for m in tf.getmembers()
                       if pathlib.PurePosixPath(m.name).name == "LICENSE" and m.isfile()), None)
        if member is not None:
            data = tf.extractfile(member).read()
            (lic / "pLannotate_GPL-3.0.txt").write_bytes(data)
        else:                                      # upstream renamed it: say so rather than ship nothing
            (lic / "pLannotate_GPL-3.0.txt").write_text(
                "pLannotate 1.2.5 (commit fa77888f) is licensed under the GNU General Public License v3.0.\n"
                "Full licence text: https://www.gnu.org/licenses/gpl-3.0.txt\n"
                "Corresponding source: ..\\source\\pLannotate-fa77888-veri-cikarildi.tar.gz\n", encoding="utf-8")
    (lic / "DIAMOND_GPL-3.0.txt").write_text(
        "DIAMOND 2.2.9 (https://github.com/bbuchfink/diamond) is licensed under the GNU General Public License v3.0.\n"
        "Source code: https://github.com/bbuchfink/diamond/archive/refs/tags/v2.2.9.tar.gz\n"
        "Full licence text: https://www.gnu.org/licenses/gpl-3.0.txt\n", encoding="utf-8")

    print("EMBOSS, viewers, tracked files ...", flush=True)
    shutil.copytree(SRC / "references" / "emboss-6.6.0", PKG / "references" / "emboss-6.6.0",
                    ignore=shutil.ignore_patterns("TAXONOMY", "OBO", "__pycache__"))
    for tl in ("pepstats", "iep", "pepinfo", "needle", "water"):
        rel = pathlib.Path("sources/emboss/EMBOSS-6.6.0/emboss/acd") / f"{tl}.acd"
        (PKG / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / rel, PKG / rel)

    # GPL-2: the licence text travels with the binaries, and the corresponding source is offered.
    emb = PKG / "references" / "emboss-6.6.0"
    emb_lic = emb / "licenses"
    emb_lic.mkdir(parents=True, exist_ok=True)
    emb_src = SRC / "sources" / "emboss" / "EMBOSS-6.6.0"
    shutil.copy2(emb_src / "COPYING", emb_lic / "EMBOSS_COPYING.txt")
    shutil.copy2(emb_src / "LICENSE", emb_lic / "EMBOSS_LICENSE.txt")
    tgz = SRC / "sources" / "emboss" / "EMBOSS-6.6.0.tar.gz"
    sha = (SRC / "sources" / "emboss" / "EMBOSS-6.6.0.tar.gz.sha256").read_text(encoding="utf-8").split()[0]
    (emb_lic / "KAYNAK-NOTU.txt").write_text(EMBOSS_SOURCE_NOTE.format(sha256=sha),
                                             encoding="utf-8-sig", newline="\r\n")
    if EMBOSS_SHIP_SOURCE:
        (emb / "source").mkdir(parents=True, exist_ok=True)
        shutil.copy2(tgz, emb / "source" / tgz.name)
    shutil.copytree(SRC / "applications" / "web" / "static" / "vendor",
                    PKG / "applications" / "web" / "static" / "vendor", dirs_exist_ok=True)
    for rel in tracked_files():
        (PKG / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / rel, PKG / rel)

    for name, text in (("LocalBench-Baslat.bat", MAIN_BAT), ("Bilesen-Kontrol.bat", CHECK_BAT),
                       ("pLannotate.bat", PLANNOTATE_BAT), ("OpenCloning-Sunucu.bat", OPENCLONING_BAT)):
        (PKG / name).write_text(text, encoding="ascii", newline="\r\n")
    (PKG / "BENI OKU.txt").write_text(README.replace("{DATE}", time.strftime("%d.%m.%Y")),
                                      encoding="utf-8-sig", newline="\r\n")

    print("denetim (SnapGene/FPbase) ...", flush=True)
    hits = audit_package(PKG)
    if hits:
        print("PAKET DENETIMI BASARISIZ - lisansi belirsiz veri dosyalari pakete girmis:", file=sys.stderr)
        for h in hits:
            print("  " + h, file=sys.stderr)
        print("Zip uretilmedi. BENI OKU.txt ve VERI-TABANLARI.txt bu dosyalarin pakette olmadigini soyluyor, "
              "yani alici yanlis beyan alirdi.", file=sys.stderr)
        return 2

    print("zip ...", flush=True)
    tmp = ZIP.with_suffix(".tmp")
    n = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for p in sorted(PKG.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(OUT).as_posix())
                n += 1
    os.replace(tmp, ZIP)
    print(f"{ZIP}: {n} files, {ZIP.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
