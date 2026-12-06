"""Application Engine: one execution path for every interface mode.

* Bounded concurrency (ThreadPoolExecutor, default 2 workers on this 4-core i7).
* Per-job timeout, cancellation (process kill), isolated job directory.
* Runtime and peak memory (Windows: GetProcessMemoryInfo on the child handle).
* `config_hash` covers only scientific inputs (tool, version, normalised params, input sha256), never
  the interface mode, so Guided and Expert runs of the same configuration are byte-identical and
  share the same reproducible job configuration.
"""
from __future__ import annotations

import ctypes
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from . import seqio
from .backends import emboss as emboss_backend
from .fsutil import ROOT, atomic_write_json, atomic_write_text, now_iso, rel, sha256_bytes
from .native import registry as native
from .native.base import ToolError
from .registry.catalog import Catalog
from .registry.schema import INPUT_TYPES, coerce
from .scheduler import ResourceExhausted, ResourceGate
from .state import State

JOBS_DIR = ROOT / "applications" / "jobs"


def _peak_mem_mb(proc: subprocess.Popen) -> Optional[float]:
    if sys.platform != "win32":
        return None
    try:
        class PMC(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        c = PMC()
        c.cb = ctypes.sizeof(PMC)
        if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(proc._handle)), ctypes.byref(c), c.cb):
            return round(c.PeakWorkingSetSize / 2**20, 2)
    except Exception:  # noqa: BLE001
        return None
    return None


def normalise_params(spec, params: dict) -> dict:
    """Validate and fill defaults so identical configurations hash identically."""
    known = {p.name: p for p in spec.params}
    unknown = set(params) - set(known)
    if unknown:
        raise ValueError(f"unknown parameter(s): {', '.join(sorted(unknown))}")
    out = {}
    for name, p in known.items():
        if p.type in INPUT_TYPES + ("output", "graph"):
            continue
        if name in params and params[name] not in (None, ""):
            v = coerce(p, params[name])
            if p.type == "file":
                # only files shipped in the EMBOSS data directory; never arbitrary paths
                data = emboss_backend.PREFIX / "share" / "EMBOSS" / "data"
                if "/" in v or "\\" in v or ".." in v or not (data / v).is_file():
                    raise ValueError(f"{name}: unknown EMBOSS data file '{v}'")
            out[name] = v
    return dict(sorted(out.items()))


INPUT_EXT = {"alignment": "fasta", "sequence": "fasta"}


def _input_filename(param_type: str, name: str, text: str) -> str:
    if param_type == "structure":
        return f"{name}.cif" if "_atom_site." in text else f"{name}.pdb"
    return f"{name}.{INPUT_EXT.get(param_type, 'txt')}"


class JobManager:
    def __init__(self, workers: int = 2, state: Optional[State] = None, catalog: Optional[Catalog] = None,
                 gate: Optional[ResourceGate] = None):
        self.state = state or State()
        self.catalog = catalog or Catalog()
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="rea-job")
        self.gate = gate or ResourceGate(cpu_slots=workers)
        self.procs: dict[str, subprocess.Popen] = {}
        self.cancelled: set[str] = set()
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ configuration
    def _configure_native(self, spec, params: dict, inputs: dict[str, str]) -> dict:
        tool = native.get(spec.id)
        norm = {p.name: p.default for p in spec.params if p.type not in INPUT_TYPES + ("output", "graph")}
        try:
            norm.update(normalise_params(spec, params))
        except ToolError:
            raise
        except ValueError as e:     # same check as EMBOSS tools, reported as a typed error naming the field
            name = str(e).split(":", 1)[0]
            raise ToolError("invalid_parameter", str(e), name if name in norm else None) from None
        unknown = set(inputs) - {p.name for p in spec.params if p.type in INPUT_TYPES}
        if unknown:
            raise ToolError("invalid_input", f"unknown input(s): {', '.join(sorted(unknown))}")
        prepared, warnings = tool.prepare(norm, inputs)
        config = {"tool": spec.id, "version": spec.version, "backend": spec.backend, "params": dict(sorted(norm.items())),
                  "inputs_sha256": {k: sha256_bytes(v.encode()) for k, v in sorted(prepared.items())}}
        config["config_hash"] = sha256_bytes(json.dumps(config, sort_keys=True).encode())[:16]
        files = {p.name: _input_filename(p.type, p.name, prepared[p.name]) for p in spec.params if p.name in prepared}
        return {"config": config, "inputs": prepared, "warnings": warnings, "input_files": files}

    def configure(self, tool_id: str, params: dict, inputs: dict[str, str]) -> dict:
        spec = self.catalog.get(tool_id)
        if spec.backend.startswith("python:"):
            return self._configure_native(spec, params, inputs)
        norm = normalise_params(spec, params)
        seq_inputs, warnings, parsed = {}, [], {}
        for p in spec.params:
            if p.type != "sequence":
                continue
            if p.name not in inputs or not str(inputs[p.name]).strip():
                raise ValueError(f"input '{p.label or p.name}' is required")
            recs = seqio.parse_fasta(inputs[p.name], max_records=1000 if p.multiple else 1,
                                     max_residues=spec.resources.get("max_residues", 2_000_000))
            warnings += seqio.check_alphabet(recs, p.seq_type)
            seq_inputs[p.name] = seqio.to_fasta(recs)
            parsed[p.name] = recs
        # pepinfo.acd: hwindow maximum is $(sequence.length). EMBOSS does not stop a larger window and then writes
        # past its result array (pepinfo.c), so the limit is enforced here.
        hw = next((p for p in spec.params if p.name == "hwindow"), None)
        if hw is not None and "sequence" in parsed:
            # Eaa_hydropathy.dat lists only the 20 standard residues; pepinfo stops on any other letter.
            for n, s in parsed["sequence"]:
                odd = sorted(set(s.rstrip("*")) - set("ACDEFGHIKLMNPQRSTVWY"))
                if odd:
                    raise ValueError(f"hydropathy tables cover only the 20 standard amino acids; sequence '{n}' "
                                     f"contains {''.join(odd)}")
            w = int(norm.get("hwindow", hw.default))
            short = [(n, len(s)) for n, s in parsed["sequence"] if len(s) < w]
            if short:
                raise ValueError(f"hydropathy window ({w}) is longer than sequence '{short[0][0]}' "
                                 f"({short[0][1]} residues); use a window <= sequence length")
        if {"asequence", "bsequence"} <= set(parsed):
            kinds = {n: {seqio.looks_nucleotide(s) for _, s in parsed[n]} for n in ("asequence", "bsequence")}
            allk = kinds["asequence"] | kinds["bsequence"]
            if allk == {True, False}:
                raise ValueError("cannot align a nucleotide sequence with a protein sequence; "
                                 "translate the DNA first or use two sequences of the same type")
            if allk == {True}:   # EMBOSS needle/water accept nucleotides and switch to EDNAFULL themselves
                warnings = [x for x in warnings if "looks like DNA/RNA" not in x]
                if "datafile" in norm:
                    warnings.append(f"nucleotide alignment with the explicitly chosen matrix {norm['datafile']}; "
                                    "check that it is a nucleotide matrix (EMBOSS default for DNA: EDNAFULL)")
                else:
                    warnings.append("nucleotide alignment: EMBOSS uses the EDNAFULL matrix (the protein default "
                                    "EBLOSUM62 is not applied)")
        limit = spec.resources.get("max_pair_cells")
        if limit and {"asequence", "bsequence"} <= set(seq_inputs):
            la = sum(len(s) for _, s in seqio.parse_fasta(seq_inputs["asequence"]))
            cells = sum(la * len(s) for _, s in seqio.parse_fasta(seq_inputs["bsequence"], max_records=1000))
            if max(la * len(s) for _, s in seqio.parse_fasta(seq_inputs["bsequence"], max_records=1000)) > limit:
                raise ValueError(f"alignment too large for this machine: {la} x longest b-sequence exceeds "
                                 f"{limit:,} matrix cells (~{limit * 15 // 10**6} MB)")
            warnings += [f"{cells:,} dynamic-programming cells"] if cells > limit // 4 else []
        config = {"tool": spec.id, "version": spec.version, "backend": spec.backend, "params": norm,
                  "inputs_sha256": {k: sha256_bytes(v.encode()) for k, v in sorted(seq_inputs.items())}}
        config["config_hash"] = sha256_bytes(json.dumps(config, sort_keys=True).encode())[:16]
        return {"config": config, "inputs": seq_inputs, "warnings": warnings}

    # ------------------------------------------------------------------ execution
    def submit(self, tool_id: str, params: dict, inputs: dict[str, str], mode: str = "expert") -> dict:
        prep = self.configure(tool_id, params, inputs)
        job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        d = JOBS_DIR / job_id
        d.mkdir(parents=True)
        files = prep.get("input_files") or {name: f"{name}.fasta" for name in prep["inputs"]}
        for name, text in prep["inputs"].items():
            atomic_write_text(d / files[name], text)
        job = {"id": job_id, "tool": tool_id, "mode": mode, "backend": prep["config"]["backend"],
               "params": prep["config"]["params"], "status": "queued", "created": now_iso(),
               "input_bytes": sum(len(v) for v in prep["inputs"].values()), "out_dir": rel(d),
               "config": prep["config"], "warnings": prep["warnings"]}
        if "input_files" in prep:
            job["input_files"] = files
        atomic_write_json(d / "job.json", job)
        self.state.save_job(job)
        self.pool.submit(self._run, job)
        return job

    def _run(self, job: dict) -> None:
        d = ROOT / job["out_dir"]
        spec = self.catalog.get(job["tool"])
        if job["id"] in self.cancelled:
            return self._finish(job, "cancelled")
        if spec.backend.startswith("python:"):
            return self._run_native(job, spec, d)
        mem = float(spec.resources.get("mem_mb", 64))
        try:
            self.gate.acquire(mem, cancelled=lambda: job["id"] in self.cancelled)
        except ResourceExhausted as e:
            job["error"] = str(e)
            return self._finish(job, "cancelled" if job["id"] in self.cancelled else "failed")
        try:
            self._run_emboss(job, spec, d)
        finally:
            self.gate.release(mem)

    def _run_native(self, job: dict, spec, d: pathlib.Path) -> None:
        """In-process tool run. Cancellation is honoured before start; tools are bounded by input limits."""
        tool = native.get(spec.id)
        t0 = time.perf_counter()
        inputs = {name: (d / fn).read_text(encoding="utf-8") for name, fn in job["input_files"].items()}
        mem = tool.estimate_mem_mb(inputs)
        job["estimated_mem_mb"] = round(mem, 1)
        try:
            self.gate.acquire(mem, cancelled=lambda: job["id"] in self.cancelled)
        except ResourceExhausted as e:
            job["error"] = str(e)
            job["error_detail"] = {"code": "resource", "message": str(e), "field": None}
            return self._finish(job, "cancelled" if job["id"] in self.cancelled else "failed")
        try:
            if job["id"] in self.cancelled:
                return self._finish(job, "cancelled")
            job.update(status="running", started=now_iso())
            self.state.save_job(job)
            result = tool.run(job["params"], inputs)
            extra = tool.files(job["params"], inputs, result) if hasattr(tool, "files") else {}
            # prepare() and run() both parse the input, so the same warning can come from each: keep the first
            warnings = list(dict.fromkeys(list(job.get("warnings", [])) + list(result.pop("warnings", []))))
            atomic_write_text(d / "result.json", json.dumps(tool.envelope(job["params"], result, warnings),
                                                            indent=1, sort_keys=True, ensure_ascii=False) + "\n")
            for name, text in extra.items():
                atomic_write_text(d / name, text)
            job["outputs"] = ["result.json"] + sorted(extra)
            job["warnings"] = warnings
            job["runtime_s"] = round(time.perf_counter() - t0, 3)
            self._finish(job, "done")
        except ToolError as e:
            job.update(error=e.message, error_detail=e.to_dict(), runtime_s=round(time.perf_counter() - t0, 3))
            self._finish(job, "failed")
        except Exception as e:  # noqa: BLE001
            job.update(error=f"internal error: {e}", error_detail={"code": "internal", "message": str(e), "field": None},
                       runtime_s=round(time.perf_counter() - t0, 3))
            self._finish(job, "failed")
        finally:
            self.gate.release(mem)

    def _run_emboss(self, job: dict, spec, d: pathlib.Path) -> None:
        job.update(status="running", started=now_iso())
        self.state.save_job(job)
        t0 = time.perf_counter()
        try:
            if spec.backend != "emboss":
                raise RuntimeError(f"backend {spec.backend} not available")
            argv, outputs = emboss_backend.build_command(
                spec, job["params"], {p.name: f"{p.name}.fasta" for p in spec.params if p.type == "sequence"})
            job["argv"] = [pathlib.Path(argv[0]).name] + argv[1:]
            proc = subprocess.Popen(argv, cwd=d, env=emboss_backend.environment(d), stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            with self.lock:
                self.procs[job["id"]] = proc
            try:
                out, err = proc.communicate(timeout=spec.resources.get("timeout_s", 300))
            except subprocess.TimeoutExpired:
                proc.kill()
                out, err = proc.communicate()
                job["error"] = f"timeout after {spec.resources.get('timeout_s', 300)} s"
            job["peak_mem_mb"] = _peak_mem_mb(proc)
            job["exit_code"] = proc.returncode
            atomic_write_text(d / "stdout.txt", out or "")
            atomic_write_text(d / "stderr.txt", err or "")
            job["runtime_s"] = round(time.perf_counter() - t0, 3)
            if job["id"] in self.cancelled:
                return self._finish(job, "cancelled")
            if job.get("error"):
                return self._finish(job, "failed")
            if proc.returncode != 0:
                job["error"] = (err or "").strip()[-2000:] or f"exit code {proc.returncode}"
                return self._finish(job, "failed")
            # EMBOSS can stop through embExit() after "Error: ..." with exit code 0 (e.g. pepinfo on a residue
            # missing from its hydropathy table); outputs are then incomplete, so this is a failure.
            fatal = [l.strip() for l in (err or "").splitlines() if l.startswith("Error:")]
            if fatal:
                job["error"] = "EMBOSS " + "; ".join(fatal)[:2000]
                return self._finish(job, "failed")
            files = sorted(p.name for p in d.iterdir() if p.name not in ("job.json", "stdout.txt", "stderr.txt")
                           and not p.name.endswith(".fasta"))
            job["outputs"] = files
            job["diagnostics"] = [l for l in (err or "").splitlines() if l.strip()]
            self._finish(job, "done")
        except Exception as e:  # noqa: BLE001
            job["runtime_s"] = round(time.perf_counter() - t0, 3)
            job["error"] = str(e)
            self._finish(job, "failed")
        finally:
            with self.lock:
                self.procs.pop(job["id"], None)

    def _finish(self, job: dict, status: str) -> None:
        job.update(status=status, finished=now_iso())
        atomic_write_json(ROOT / job["out_dir"] / "job.json", job)
        self.state.save_job(job)

    def cancel(self, job_id: str) -> bool:
        self.cancelled.add(job_id)
        with self.lock:
            proc = self.procs.get(job_id)
        if proc and proc.poll() is None:
            proc.kill()
            return True
        return proc is None

    def get(self, job_id: str) -> dict:
        p = JOBS_DIR / job_id / "job.json"
        if not p.exists() or not job_id.replace("-", "").isalnum():
            raise KeyError(job_id)
        for attempt in range(50):       # the writer may be replacing the file right now (Windows sharing)
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (PermissionError, json.JSONDecodeError):
                if attempt == 49:
                    raise
                time.sleep(0.02)

    def wait(self, job_id: str, timeout: float = 600) -> dict:
        t = time.time()
        while time.time() - t < timeout:
            j = self.get(job_id)
            if j["status"] in ("done", "failed", "cancelled"):
                return j
            time.sleep(0.1)
        raise TimeoutError(job_id)

    def output_path(self, job_id: str, name: str) -> pathlib.Path:
        job = self.get(job_id)
        if name not in job.get("outputs", []):
            raise KeyError(name)
        return ROOT / job["out_dir"] / name

    def purge(self, older_than_days: int = 30) -> int:
        n = 0
        cutoff = time.time() - older_than_days * 86400
        for d in JOBS_DIR.glob("*"):
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        return n
