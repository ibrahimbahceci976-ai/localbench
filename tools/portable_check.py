"""Bileşen kontrolü: kurulu her parçayı gerçekten çalıştırır ve bağımsız bir beklentiyle karşılaştırır.

    python tools/portable_check.py [--tam]

Taşınabilir pakette "Bilesen-Kontrol.bat" bunu çalıştırır; geliştirme ortamında da çalışır (.venv, .venv-oc,
toolchains/plannotate). --tam: pLannotate'in 10 örnek plazmidinin hepsi (birkaç dakika). Hiçbir adım internete çıkmaz:
OpenCloning yalnızca 127.0.0.1'de, rastgele boş bir portta açılır ve kontrol bitince kapatılır.

Lisans sınırı (23 Aralık 2026 denetimi): bu betik primer3'ü (primer3-py, GPL-2.0-or-later) kendi sürecinde
`import` eder, yani GPL-2 kodla birleşik yapıt sayılmalıdır -- tools/plannotate_win.py gibi, `engine/` ve
`applications/` gibi değil (onlar primer3'ü hiç yüklemez). GPL modülü çağırması gereken kod tools/ altındaki
betiklerde kalır, motora girmez. Bkz. THIRD_PARTY_NOTICES.md ve tests/test_license_boundary.py.
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import random
import re
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
PORTABLE = (ROOT / "python" / "python.exe").is_file()
OC_PY = ROOT / "python313" / "python.exe" if PORTABLE else ROOT / ".venv-oc" / "Scripts" / "python.exe"
PL_CMD = ([str(ROOT / "python" / "python.exe"), "-I", "-S"] if PORTABLE
          else [str(ROOT / "toolchains" / "plannotate" / "venv" / "Scripts" / "python.exe"), "-I"])
PL_CMD.append(str(ROOT / "tools" / "plannotate_win.py"))
ABI = ROOT / "tests" / "data" / "abi" / "3730.ab1"
results: list[tuple[bool, str, str]] = []


def check(name):
    def wrap(fn):
        t = time.time()
        try:
            detail = fn()
            results.append((True, name, detail))
            print(f"[TAMAM] {name}: {detail}  ({time.time() - t:.0f} sn)", flush=True)
        except Exception as e:  # noqa: BLE001 - every failure is reported, the next check still runs
            results.append((False, name, f"{type(e).__name__}: {e}"))
            print(f"[HATA]  {name}: {type(e).__name__}: {e}", flush=True)
        return fn
    return wrap


def rs(n, seed):
    r = random.Random(seed)
    return "".join(r.choice("ACGT") for _ in range(n))


print(f"REA-Lab bileşen kontrolü ({'taşınabilir paket' if PORTABLE else 'geliştirme ortamı'}): {ROOT}\n", flush=True)


@check("Biopython + gerçek Sanger izi (.ab1)")
def _():
    import Bio
    from Bio import SeqIO
    rec = SeqIO.read(str(ABI), "abi")
    # Biopython's own test suite records this read: name and first bases (IUPAC codes K/Y are in the file)
    assert rec.id == "226032_C-ME-18_pCAGseqF" and str(rec.seq).startswith("GGGCGAGCKYYAYATTTTGGCAAGAATTGAGCTCTATGGCC")
    return f"Biopython {Bio.__version__}, ABI 3730 izi {len(rec.seq)} baz"


@check("pydna (Gibson birleştirme)")
def _():
    import pydna
    from pydna.assembly import Assembly
    from pydna.dseqrecord import Dseqrecord
    a, b, c = rs(300, 1), rs(300, 2), rs(300, 3)
    ov = 30
    frags = [Dseqrecord(a + b[:ov]), Dseqrecord(a[-ov:] + b + c[:ov]), Dseqrecord(b[-ov:] + c + a[:ov])]
    products = Assembly(frags, limit=ov).assemble_circular()
    seq = str(products[0].seq)
    target = a + b + c
    rc = str(products[0].seq.reverse_complement())
    assert len(seq) == 900 and (target in seq + seq or target in rc + rc)
    return f"pydna {pydna.__version__}: 3 parça -> {len(seq)} bp dairesel ürün"


@check("primer3-py (Tm, Biopython ile aynı koşul)")
def _():
    import primer3
    from Bio.SeqUtils import MeltingTemp as mt
    p = "AGCGGATAACAATTTCACACAGGA"
    a = primer3.calc_tm(p, mv_conc=50, dv_conc=0, dntp_conc=0, dna_conc=50)
    b = mt.Tm_NN(p, nn_table=mt.DNA_NN3, Na=50, dnac1=25, dnac2=25, saltcorr=5)     # SantaLucia 1998 in both
    assert abs(a - b) < 0.05, (a, b)
    return f"{a:.2f} °C / Biopython {b:.2f} °C"


@check("DNA Chisel (kodon eniyileme)")
def _():
    from dnachisel import AvoidPattern, CodonOptimize, DnaOptimizationProblem, EnforceTranslation
    from Bio.Seq import Seq
    seq = "ATG" + "AAAGAATTCGGTCTGAAA" * 6 + "TAA"
    pb = DnaOptimizationProblem(sequence=seq, constraints=[AvoidPattern("EcoRI_site"), EnforceTranslation()],
                                objectives=[CodonOptimize(species="e_coli")], logger=None)
    pb.resolve_constraints()
    pb.optimize()
    assert "GAATTC" not in pb.sequence and str(Seq(pb.sequence).translate()) == str(Seq(seq).translate())
    return "EcoRI bölgeleri kaldırıldı, protein dizisi aynı"


@check("DNA Features Viewer + bcbio-gff")
def _():
    import matplotlib
    matplotlib.use("Agg")
    from BCBio import GFF
    from dna_features_viewer import GraphicFeature, GraphicRecord
    ax, _ = GraphicRecord(sequence_length=1000, features=[GraphicFeature(start=50, end=400, strand=1, label="gen")]).plot()
    gff = "##gff-version 3\nchr\t.\tgene\t11\t40\t.\t+\t.\tID=g1\n"
    recs = list(GFF.parse(io.StringIO(gff), base_dict={"chr": __import__("Bio.SeqRecord").SeqRecord.SeqRecord(
        __import__("Bio.Seq").Seq.Seq("A" * 60), id="chr")}))
    f = recs[0].features[0]
    assert (int(f.location.start), int(f.location.end)) == (10, 40)
    return "harita çizildi; GFF3 koordinatları doğru"


@check("Tarayıcı görüntüleyicileri (Mol*, SeqViz, Open Vector Editor)")
def _():
    v = ROOT / "applications" / "web" / "static" / "vendor"
    need = ["molstar/molstar.js", "seqviz/seqviz.min.js", "ove/open-vector-editor.min.js", "ove/main.css"]
    missing = [n for n in need if not (v / n).is_file()]
    assert not missing, missing
    return ", ".join((v / d / "VERSION.txt").read_text(encoding="utf-8").split()[0] if (v / d / "VERSION.txt").is_file()
                     else d for d in ("molstar", "seqviz", "ove"))


def _oc_post(base, path, body, query=""):
    req = urllib.request.Request(base + path + query, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def _oc_seq(base, seq):
    out = _oc_post(base, "/manually_typed", {"source": {"id": 1, "type": "ManuallyTypedSource", "input": []},
                                            "sequence": {"id": 2, "type": "ManuallyTypedSequence", "sequence": seq,
                                                         "circular": False}})
    s = out["sequences"][0]
    s["id"] = 2
    return s


@check("OpenCloning sunucusu (EcoRI kesimi + gerçek Sanger hizalaması)")
def _():
    from Bio import SeqIO
    from Bio.Seq import Seq
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([str(OC_PY), "-I", "-X", "utf8", "-m", "uvicorn", "opencloning.main:app", "--host", "127.0.0.1",
                             "--port", str(port), "--log-level", "warning"], env=dict(os.environ, PYTHONUTF8="1"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            try:
                with urllib.request.urlopen(base + "/version", timeout=1) as r:
                    version = json.load(r)["backend_version"]
                break
            except Exception:  # noqa: BLE001 - still starting
                if proc.poll() is not None:
                    raise RuntimeError("OpenCloning başlamadı")
                time.sleep(0.5)
        else:
            raise RuntimeError("OpenCloning 2 dakikada yanıt vermedi")
        seq = rs(1500, 5).replace("GAATTC", "GAATTG")
        seq = seq[:300] + "GAATTC" + seq[306:900] + "GAATTC" + seq[906:]
        out = _oc_post(base, "/restriction", {"source": {"id": 3, "type": "RestrictionEnzymeDigestionSource",
                                                         "input": [{"type": "SourceInput", "sequence": 2}]},
                                              "sequences": [_oc_seq(base, seq)]}, "?restriction_enzymes=EcoRI")
        lens = [len(SeqIO.read(io.StringIO(s["file_content"]), "genbank").seq) for s in out["sequences"]]
        assert lens == [305, 604, 599], lens          # bağımsız tarama: siteler 300 ve 900, 4 nt AATT çıkıntısı
        trace = str(SeqIO.read(str(ABI), "abi").seq)
        ref = rs(400, 8) + trace[60:560] + rs(400, 9)
        a, b = _oc_post(base, "/align_sanger", {"sequence": _oc_seq(base, ref),
                                               "traces": [str(Seq(trace).reverse_complement())]})
        i = same = 0
        for x, y in zip(a, b):
            if x != "-":
                same += 400 <= i < 900 and x == y
                i += 1
        assert same == 500, same
        return f"sürüm {version}; parçalar {lens} bp; ters verilen iz 500/500 doğru yerde"
    finally:
        proc.terminate()
        proc.wait(timeout=30)


@check("pLannotate (kendi beklenen sonuçlarıyla birebir)")
def _():
    names = [] if "--tam" in sys.argv else ["pXampl3.fa", "pBTK562.fa"]
    r = subprocess.run(PL_CMD + ["--selftest", *names], capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-600:] or r.stdout.strip()[-600:])
    out = json.loads(r.stdout.strip().splitlines()[-1])
    plasmids, dbs = out["plasmids"], out["databases"]
    bad = {k: (v["missing"], v["extra"]) for k, v in plasmids.items() if not v["identical"]}
    assert not bad, bad
    # In a package the two unlicensed compilations are absent, so the comparison is against the expectations of the
    # installed databases. Say which they are and how many features that costs; a bare "identical" would mislead.
    note = ""
    if out["trimmed"]:
        full = sum(v["expected_full"] for v in plasmids.values())
        here = sum(v["expected"] for v in plasmids.values())
        note = (f"; veri tabanları: {', '.join(dbs)} (SnapGene/FPbase pakete konmadı, bu yüzden "
                f"{full - here} özellik beklenmiyor: {here}/{full})")
    return f"{len(plasmids)}/{len(plasmids)} plazmit birebir ({', '.join(plasmids)}){note}"


ok = sum(r[0] for r in results)
print(f"\nSONUÇ: {ok}/{len(results)} bileşen çalışıyor.", flush=True)
sys.exit(0 if ok == len(results) else 1)
