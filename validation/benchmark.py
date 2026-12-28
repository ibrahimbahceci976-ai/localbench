"""Benchmark the reference backend on this machine -> reports/BENCHMARK.{json,md}.

Runtime = wall clock of the EMBOSS process (median of 3), peak memory = PeakWorkingSetSize of the
child, CPU = user+kernel time of the child (GetProcessTimes) / wall time.
"""
import ctypes
import json
import os
import pathlib
import platform
import random
import statistics
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.backends import emboss as E  # noqa: E402
from localbench.fsutil import atomic_write_json, atomic_write_text  # noqa: E402
from localbench.jobs import _peak_mem_mb  # noqa: E402
from localbench.registry.catalog import Catalog  # noqa: E402

rng = random.Random(1)
AA = "ACDEFGHIKLMNPQRSTVWY"
W = ROOT / "validation" / "bench_work"
W.mkdir(parents=True, exist_ok=True)
cat = Catalog()


def prot(n):
    return "".join(rng.choice(AA) for _ in range(n))


def cpu_seconds(proc):
    FT = ctypes.c_ulonglong
    c, e, k, u = FT(), FT(), FT(), FT()
    h = ctypes.c_void_p(int(proc._handle))
    if ctypes.windll.kernel32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
        return (k.value + u.value) / 1e7
    return None


def run(tool, files, params=None):
    spec = cat.get(f"emboss.{tool}")
    argv, _ = E.build_command(spec, params or {}, files)
    t = time.perf_counter()
    p = subprocess.Popen(argv, cwd=W, env=E.environment(W), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p.communicate(timeout=900)
    wall = time.perf_counter() - t
    return wall, _peak_mem_mb(p), cpu_seconds(p), p.returncode


def dir_size(p):
    return sum(f.stat().st_size for f in pathlib.Path(p).rglob("*") if f.is_file())


rows = []
for n in (100, 1000, 10000, 100000):
    (W / "s.fasta").write_text(f">s\n{prot(n)}\n")
    for tool in ("pepstats", "iep", "pepinfo"):
        r = [run(tool, {"sequence": "s.fasta"}) for _ in range(3)]
        rows.append({"tool": tool, "input": f"1 x {n} aa", "residues": n, "runtime_s": round(statistics.median(x[0] for x in r), 4),
                     "peak_mem_mb": max(x[1] for x in r), "cpu_s": round(statistics.median(x[2] for x in r), 4),
                     "exit": r[0][3]})
for n in (100, 1000, 3000, 6000):
    (W / "a.fasta").write_text(f">a\n{prot(n)}\n")
    (W / "b.fasta").write_text(f">b\n{prot(n)}\n")
    for tool in ("needle", "water"):
        r = [run(tool, {"asequence": "a.fasta", "bsequence": "b.fasta"}) for _ in range(3 if n <= 3000 else 1)]
        rows.append({"tool": tool, "input": f"{n} x {n} aa", "residues": 2 * n, "runtime_s": round(statistics.median(x[0] for x in r), 4),
                     "peak_mem_mb": max(x[1] for x in r), "cpu_s": round(statistics.median(x[2] for x in r), 4),
                     "exit": r[0][3]})
(W / "m.fasta").write_text("".join(f">s{i}\n{prot(300)}\n" for i in range(1000)))
r = run("pepstats", {"sequence": "m.fasta"})
rows.append({"tool": "pepstats", "input": "1000 x 300 aa (seqall)", "residues": 300000, "runtime_s": round(r[0], 4),
             "peak_mem_mb": r[1], "cpu_s": round(r[2], 4), "exit": r[3]})

import shutil  # noqa: E402
shutil.rmtree(W, ignore_errors=True)   # scratch inputs/outputs are not kept
disk = {k: round(dir_size(ROOT / k) / 2**20, 1) for k in
        ("sources", "references", "toolchains", "applications", "baselines", "research", "library", "validation", "engine")}
info = {"machine": platform.processor(), "cpu_count": os.cpu_count(), "python": platform.python_version(),
        "os": platform.platform(), "disk_mb": disk, "disk_total_mb": round(sum(disk.values()), 1)}
atomic_write_json(ROOT / "reports" / "BENCHMARK.json", {"info": info, "rows": rows})
md = ["# Benchmark — EMBOSS 6.6.0 reference backend on this machine", "",
      f"{info['machine']} · {info['cpu_count']} logical CPUs · {info['os']} · Python {info['python']}", "",
      "| Tool | Input | Runtime (s, median) | CPU (s) | Peak memory (MB) | Exit |", "|---|---|---|---|---|---|"]
md += [f"| {r['tool']} | {r['input']} | {r['runtime_s']} | {r['cpu_s']} | {r['peak_mem_mb']} | {r['exit']} |" for r in rows]
md += ["", "## Disk usage (MB)", "", "| Folder | MB |", "|---|---|"] + [f"| {k} | {v} |" for k, v in disk.items()] + \
      [f"| **total** | **{info['disk_total_mb']}** |", ""]
atomic_write_text(ROOT / "reports" / "BENCHMARK.md", "\n".join(md))
print("\n".join(md))
