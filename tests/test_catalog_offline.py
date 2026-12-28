"""Regression (2026-12-09): the catalogue must survive a clone without the EMBOSS sources.

`sources/emboss/` is git-ignored, so a fresh clone, a second machine or the portable build has only the
committed spec cache in `library/registry/`. Before the fix `Catalog._build` hashed the missing .acd file,
so `Catalog.all()` raised FileNotFoundError, `GET /api/tools` answered 500 and the whole UI — including the
file preview, which needs no EMBOSS at all — refused to start with "LocalBench sunucusuna ulaşılamadı".
"""
from __future__ import annotations

import json
import threading
import urllib.request

import pytest

from localbench.registry import catalog as C


@pytest.fixture
def no_acd_sources(tmp_path, monkeypatch):
    """Point ACD_DIR at an empty directory: the cache in library/registry stays the only source."""
    empty = tmp_path / "no-emboss-sources"
    empty.mkdir()
    monkeypatch.setattr(C, "ACD_DIR", empty)
    return empty


def test_catalog_serves_cached_specs_without_acd_sources(no_acd_sources):
    specs = C.Catalog().all()
    assert [s.id for s in specs] == [f"emboss.{t}" for t in C.EMBOSS_TOOLS]
    assert all(s.params for s in specs), "cached specs must keep their parameters"
    pepstats = C.Catalog().get("emboss.pepstats")
    assert pepstats.guided, "guided overlay from config/guided.json is still applied"


def test_missing_cache_reports_the_rebuild_command(no_acd_sources, tmp_path, monkeypatch):
    monkeypatch.setattr(C, "REG_DIR", tmp_path / "no-cache")
    with pytest.raises(FileNotFoundError) as e:
        C.Catalog().get("emboss.pepstats")
    assert "build_emboss.sh" in str(e.value)


def test_tools_route_answers_without_acd_sources(no_acd_sources, monkeypatch):
    import server

    monkeypatch.setattr(server, "CATALOG", C.Catalog())
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/api/tools"
        with urllib.request.urlopen(url) as r:
            assert r.status == 200
            tools = json.loads(r.read())
    finally:
        srv.shutdown()
    assert [t["id"] for t in tools] == [f"emboss.{t}" for t in C.EMBOSS_TOOLS]
    # binaries are a separate matter: without them every tool is honestly reported as unavailable
    assert all(t["status"]["reference"] in ("verified", "unavailable") for t in tools)
