"""Compare native.restriction against Bio.Restriction (development helper, not part of the test suite).

Run:  .venv\\Scripts\\python.exe tools\\check_restriction_oracle.py
"""
from __future__ import annotations

import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "engine"))

from Bio.Restriction import RestrictionBatch  # noqa: E402
from Bio.Seq import Seq  # noqa: E402

from localbench.native import restriction as R  # noqa: E402


def mine(seq: str, name: str, circular: bool) -> list[int]:
    return sorted(h["cut_top"] + 1 for h in R.find_sites(seq, name, circular) if h["cuts"])


def theirs(seq: str, name: str, circular: bool) -> list[int]:
    enz = RestrictionBatch([name]).get(name)
    return sorted(enz.search(Seq(seq), linear=not circular))


def random_seq(n: int, rng: random.Random) -> str:
    return "".join(rng.choice("ACGT") for _ in range(n))


def main() -> int:
    rng = random.Random(20261222)
    names = sorted(R.ENZYMES)
    bad: list[str] = []
    for name in names:
        enz = RestrictionBatch([name]).get(name)
        site = R.ENZYMES[name]["site"]
        if str(enz.site).upper() != site:
            bad.append(f"{name}: site {site} != Biopython {enz.site}")
        if enz.is_palindromic() != R.is_palindromic(R.ENZYMES[name]):
            bad.append(f"{name}: palindromic {R.is_palindromic(R.ENZYMES[name])} != Biopython "
                       f"{enz.is_palindromic()}")
        for circular in (False, True):
            for trial in range(6):
                n = rng.choice([200, 600, 3000])
                seq = random_seq(n, rng)
                # plant the site a few times so short-site enzymes are not the only ones with hits
                for _ in range(3):
                    p = rng.randrange(0, n - len(site))
                    concrete = "".join(rng.choice(sorted(R.IUPAC[c])) for c in site)
                    seq = seq[:p] + concrete + seq[p + len(site):]
                a, b = mine(seq, name, circular), theirs(seq, name, circular)
                if a != b:
                    bad.append(f"{name} circular={circular} trial={trial}: mine={a} oracle={b}")
                    break
    # 2) sites deliberately placed across the origin of a circular molecule and at the ends of a linear one
    for name in names:
        site = R.ENZYMES[name]["site"]
        L = len(site)
        concrete = "".join(rng.choice(sorted(R.IUPAC[c])) for c in site)
        for shift in range(1, L):
            n = 120
            body = random_seq(n, rng)
            head, tail = concrete[L - shift:], concrete[:L - shift]
            seq = head + body[len(head): n - len(tail)] + tail
            for circular in (False, True):
                a, b = mine(seq, name, circular), theirs(seq, name, circular)
                if a != b:
                    bad.append(f"{name} origin shift={shift} circular={circular}: mine={a} oracle={b}")
    # 3) ambiguous bases in the subject sequence.
    #    Documented semantic difference: we match when the subject symbol's base set is a subset of the site
    #    code's set (so M in the subject matches an M in the site), Biopython matches character-wise and only
    #    treats N in the *site* as a wildcard. Where the site code is itself ambiguous (not N) our result may
    #    therefore be a superset; everywhere else the two must be identical.
    extra = 0
    for name in names:
        site = R.ENZYMES[name]["site"]
        concrete = "".join(rng.choice(sorted(R.IUPAC[c])) for c in site)
        for amb in "NRYWSKM":
            for i in range(len(site)):
                seq = random_seq(60, rng) + concrete[:i] + amb + concrete[i + 1:] + random_seq(60, rng)
                for circular in (False, True):
                    a, b = mine(seq, name, circular), theirs(seq, name, circular)
                    if a == b:
                        continue
                    lenient = site[i] not in "ACGTN" and set(b) <= set(a)
                    if lenient:
                        extra += 1
                    else:
                        bad.append(f"{name} ambiguous {amb}@{i} circular={circular}: mine={a} oracle={b}")
    print(f"enzymes checked: {len(names)}")
    print(f"documented semantic difference (ambiguous site code + ambiguous subject base): {extra} case(s)")
    if bad:
        print(f"MISMATCHES: {len(bad)}")
        for line in bad:
            print("  " + line)
        return 1
    print("all cut positions identical to Bio.Restriction")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
