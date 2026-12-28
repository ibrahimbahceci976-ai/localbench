"""Build library/protocols/referans.json from examples/EXPECTED.json and examples/manifest.json.

The protocol pack is the sınama ("self-check") run the application offers in its Protokol tab. Every
expected value in it is copied from EXPECTED.json, which `tools/make_examples.py` produced by running
the files through the LocalBench engine; nothing is typed in by hand here either. The pack records the
sha256 of EXPECTED.json, so a stale pack is detectable (tests/test_protocol_pack.py checks it).

Run after tools/make_examples.py:
    .venv/Scripts/python.exe -I tools/make_protocol_pack.py
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench import examples as ex           # noqa: E402
from localbench.fsutil import sha256_file       # noqa: E402

EXPECTED = ROOT / "examples" / "EXPECTED.json"
OUT = ROOT / "library" / "protocols" / "referans.json"
# make_examples.py names a run "hata_…" when the input must be refused and "uyari_…" when it must be
# flagged; both are scenario steps: they only make sense with their own deliberately broken example.
SCENARIO_PREFIXES = ("hata_", "uyari_")
TITLE = "Referans doğrulama"


def description(total: int, scenario: int) -> str:
    """Counts come from the pack itself; no number in the pack is typed in by hand."""
    return (f"Motorun kendi ürettiği {total} koşu: {total - scenario} tanesi kayıtlı değerleri yeniden "
            f"üretir, {scenario} tanesi uygulamanın bozuk ya da uyumsuz girdiyi nasıl geri çevirdiğini "
            f"gösterir. Beklenen değerler examples/EXPECTED.json'dan alındı, elle yazılmadı.")


def main() -> None:
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    cat = ex.load()
    by_files = ex.by_files(cat)
    steps = []
    for rid, run in expected["runs"].items():
        key = tuple(sorted(run["inputs"].items()))
        if key not in by_files:
            raise SystemExit(f"{rid}: no example in examples/manifest.json has inputs {run['inputs']}; "
                             f"add a record for it")
        example_id = by_files[key]
        entry = cat[example_id]
        scenario = rid.startswith(SCENARIO_PREFIXES) or entry["scenario"]
        inputs = run["inputs"]
        substitute = None if scenario else ("sequence" if "sequence" in inputs else sorted(inputs)[0])
        expect = {"status": run["status"], "warnings": run.get("warnings") or []}
        if "result" in run:
            expect["result"] = run["result"]
        if run.get("error"):
            expect["error"] = run["error"]
        steps.append({"id": rid, "tool": run["tool"], "example": example_id,
                      "params": run.get("params") or {}, "kind": entry["kind"],
                      "scenario": scenario, "substitute": substitute, "expect": expect})
    pack = {"schema": "localbench.protocol", "schema_version": "1.0.0", "id": OUT.stem,
            "title": TITLE,
            "description": description(len(steps), sum(1 for s in steps if s["scenario"])),
            "engine": expected.get("engine", ""),
            "generated_by": "tools/make_protocol_pack.py",
            "source": "examples/EXPECTED.json", "source_sha256": sha256_file(EXPECTED),
            "tolerance": 1e-6, "steps": steps}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(pack, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(steps)} step(s), "
          f"{sum(1 for s in steps if s['scenario'])} scenario")


if __name__ == "__main__":
    main()
