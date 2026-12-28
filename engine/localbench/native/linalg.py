"""Small dense linear algebra for the native tools (standard library only, deterministic).

Only what the superposition code needs: a cyclic Jacobi eigen-solver for small symmetric matrices.
Jacobi is chosen over power iteration because it returns the full spectrum (needed to detect
degenerate point sets and tied eigenvalues) and is unconditionally stable for symmetric input.
"""
from __future__ import annotations

import math


def jacobi_eigh(a: list[list[float]], tol: float = 1e-15, max_sweeps: int = 100) -> tuple[list[float], list[list[float]]]:
    """Eigen-decomposition of a real symmetric n x n matrix.

    Returns (values, vectors) with values sorted descending and vectors[k] the unit eigenvector
    of values[k]. The input is not modified. Ties keep a deterministic order (stable sort).
    """
    n = len(a)
    m = [list(map(float, row)) for row in a]
    for i in range(n):
        for j in range(n):
            if not math.isfinite(m[i][j]):
                raise ValueError("matrix contains a non-finite value")
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    scale = max((abs(x) for row in m for x in row), default=0.0) or 1.0
    for _ in range(max_sweeps):
        off = math.sqrt(sum(m[i][j] ** 2 for i in range(n) for j in range(n) if i != j))
        if off <= tol * scale:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = m[p][q]
                if abs(apq) <= tol * scale * 1e-3:
                    continue
                theta = (m[q][q] - m[p][p]) / (2.0 * apq)
                t = math.copysign(1.0, theta) / (abs(theta) + math.sqrt(theta * theta + 1.0))
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c
                for k in range(n):            # rotate columns p, q
                    mkp, mkq = m[k][p], m[k][q]
                    m[k][p] = c * mkp - s * mkq
                    m[k][q] = s * mkp + c * mkq
                for k in range(n):            # rotate rows p, q
                    mpk, mqk = m[p][k], m[q][k]
                    m[p][k] = c * mpk - s * mqk
                    m[q][k] = s * mpk + c * mqk
                for k in range(n):
                    vkp, vkq = v[k][p], v[k][q]
                    v[k][p] = c * vkp - s * vkq
                    v[k][q] = s * vkp + c * vkq
    order = sorted(range(n), key=lambda k: -m[k][k])
    values = [m[k][k] for k in order]
    vectors = [[v[i][k] for i in range(n)] for k in order]
    return values, vectors
