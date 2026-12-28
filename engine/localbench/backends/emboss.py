"""EMBOSS reference backend: run a locally built EMBOSS 6.6.0 program from a ToolSpec + parameters.

The binaries live in references/emboss-6.6.0/bin (built from the official source by
tools/build_emboss.sh inside a project-local MSYS2). They are POSIX (msys-2.0.dll) programs, so
every path handed to them is relative to the job directory or in /d/... form.
"""
from __future__ import annotations

import os
import pathlib
from typing import Any

from ..fsutil import ROOT
from ..registry.schema import ToolSpec, coerce

# Windows: the project-local MSYS2 build. Linux (deployment/Dockerfile): the same EMBOSS 6.6.0 built from the
# official tarball into REA_EMBOSS_PREFIX (e.g. /opt/emboss). Layout is identical: <prefix>/bin, <prefix>/share/EMBOSS.
PREFIX = pathlib.Path(os.environ.get("REA_EMBOSS_PREFIX") or ROOT / "references" / "emboss-6.6.0")
EXE = ".exe" if os.name == "nt" else ""


def posix(p: pathlib.Path) -> str:
    """Path for the msys runtime when launched from Windows: mixed form D:/... (no mount table needed)."""
    return pathlib.Path(p).resolve().as_posix()


def available(program: str) -> bool:
    return (PREFIX / "bin" / f"{program}{EXE}").exists()


def environment(job_dir: pathlib.Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH")}
    env.update({
        "EMBOSS_DATA": posix(PREFIX / "share" / "EMBOSS" / "data"),
        "EMBOSS_ACDROOT": posix(PREFIX / "share" / "EMBOSS" / "acd"),
        "HOME": posix(job_dir),           # isolate from any user ~/.embossrc
        "EMBOSSRC": posix(job_dir),
        "EMBOSS_FILTER": "N",
        "EPLPLOT_LIB": posix(PREFIX / "share" / "EMBOSS"),   # plplot font files for graph output
        "PATH": str(PREFIX / "bin") + os.pathsep + env.get("PATH", ""),
    })
    return env


def build_command(spec: ToolSpec, params: dict[str, Any], inputs: dict[str, str]) -> tuple[list[str], dict]:
    """Return (argv, outputs) where outputs maps output-param name -> relative file name.

    `inputs` maps sequence-param name -> file name inside the job directory.
    Every value is validated against the spec; unknown parameters are rejected.
    """
    known = {p.name for p in spec.params}
    unknown = set(params) - known
    if unknown:
        raise ValueError(f"unknown parameter(s): {', '.join(sorted(unknown))}")
    argv = [str(PREFIX / "bin" / f"{spec.command['program']}{EXE}")]
    outputs = {}
    for p in spec.params:
        if p.type == "sequence":
            if p.name not in inputs:
                raise ValueError(f"missing input sequence '{p.name}'")
            argv += [f"-{p.name}", inputs[p.name]]
        elif p.type == "output":
            name = f"{p.name}.{spec.name}"
            outputs[p.name] = name
            argv += [f"-{p.name}", name]
        elif p.type == "graph":
            # Graph outputs are written as plain data files (no display device on this build).
            argv += [f"-{p.name}", "data", f"-goutfile", f"{p.name}"]
            outputs[p.name] = f"{p.name}*.dat"
        elif p.name in params:
            v = coerce(p, params[p.name])
            if p.type == "boolean":
                argv.append(f"-{p.name}" if v else f"-no{p.name}")
            elif p.type == "file":
                if not str(v).replace("_", "").replace(".", "").replace("-", "").isalnum():
                    raise ValueError(f"{p.name}: only EMBOSS data file names are allowed")
                argv += [f"-{p.name}", str(v)]
            else:
                argv += [f"-{p.name}", str(v)]
    argv.append("-auto")
    return argv, outputs
