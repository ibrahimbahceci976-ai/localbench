"""Living Laboratory UI: asset routes, classic UI kept, client-side transforms cross-checked with EMBOSS."""
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"


@pytest.fixture(scope="module")
def base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.headers.get("Content-Type"), r.read().decode("utf-8")


def test_ui_assets_and_classic_ui(base):
    s, ct, body = get(base + "/")
    assert s == 200 and "/static/app.js" in body and "/static/seqtools.js" in body
    for path, kind in (("/static/app.css", "text/css"), ("/static/app.js", "javascript"), ("/static/seqtools.js", "javascript")):
        s, ct, body = get(base + path)
        assert s == 200 and kind in ct and len(body) > 1000
    s, _, body = get(base + "/classic")
    assert s == 200 and "Rehberli" in body
    # assets are a fixed whitelist: nothing else under /static is served
    for bad in ("/static/../server.py", "/static/classic.html", "/static/index.html", "/static/x.js"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + bad)
        assert e.value.code == 404


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_seqtools_alignment_parser_and_detection():
    js = f"""
const T=require({json.dumps(str(STATIC / 'seqtools.js'))});
const txt=`LYSC_HUMAN        51 KWESGYNTRATNYNAGDRST     70
                     |:||.:||:|||.|. |.||
LYSC_CHICK        51 KFESNFNTQATNRNT-DGST     69`;
const a=T.parseAlignment(txt);
console.log(JSON.stringify({{n:a.cols.length,c15:a.cols[15],c16:a.cols[16],end:[a.a.end,a.b.end],
  dna:T.detectType('ACGTACGTNN'),prot:T.detectType('MKALIVLG'),fa:T.parseFasta('>x desc\\nAC GT\\n12 aa\\n>y\\nMM')}}));"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out["n"] == 20
    assert out["c15"] == {"a": "G", "b": "-", "m": " ", "ia": 66, "ib": None}
    assert out["c16"] == {"a": "D", "b": "D", "m": "|", "ia": 67, "ib": 66}
    assert out["end"] == [70, 69]
    assert out["dna"] == "dna" and out["prot"] == "protein"
    assert out["fa"] == [{"name": "x", "description": "desc", "seq": "ACGTAA"}, {"name": "y", "description": "", "seq": "MM"}]


@pytest.mark.emboss_bin
@pytest.mark.skipif(not (ROOT / "references/emboss-xcheck/bin/transeq.exe").exists() or shutil.which("node") is None,
                    reason="cross-check binaries (tools/build_xcheck.sh) or node not available")
def test_client_transforms_match_emboss_revseq_transeq():
    r = subprocess.run([sys.executable, "-I", str(ROOT / "validation" / "ui_transforms_xcheck.py")],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "131/131 cases agree" in r.stdout
