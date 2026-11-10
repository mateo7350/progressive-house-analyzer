"""Groups repeated loop content WITHIN one track (a self-similarity matrix over quadrature-level midhigh chroma,
thresholded deterministically - union-find connected components, NEVER k-means) so a Type-B quadrature's tied
candidate set can be re-scored against the COMBINED evidence of its own repetitions before falling through to
scripts/product/hmm_resolve_v1.py's context resolver (2026-10-17).

Granularity note: the design brief said "autosimilitud por chroma de beat". True per-beat chroma would need the
real Rekordbox PQTZ beat grid per track (read-only, available via src/rekordbox_pqtz). This module instead groups
at QUADRATURE granularity - the unit every other part of this pipeline (Vocal, Melody, Rhythm, the color fit
itself) already operates on, and the exact vector harmonic_compat_color_v1.color_for_quadrature already builds
per quadrature (weighted_chroma_vector). A progressive-house loop/phrase repetition is many bars long, so a
quadrature (8 bars/32 pulses) is a reasonable, auditable proxy - but it is coarser than true beat-level, and is
flagged here as a design simplification, not something independently validated against beat-level ground truth.

tau_sim (the fixed similarity threshold) is NOT invented blind: _default_tau_sim() derives it from the real
separation between same-arc and different-arc CONFIDENT-quadrature cosine similarities (same method already used
to calibrate the score floor/ceiling and other thresholds in this project) - callers should treat the derived
value as a proposal to review, not a second frozen constant, until independently validated the same way everything
else in CLAUDE.md's "Do not reopen" list was.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

import harmonic_compat_color_v1 as hc

ARC_INDEX_BY_DIGIT = {"1": 5, "2": 0, "3": 1, "4": 2, "5": 3, "6": 4}  # digit '1'-'6' -> hc.ARC_POSITIONS index


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


class _UnionFind:
    """Deterministic connected components over a fixed similarity threshold - the stated alternative to k-means:
    no initialization, no randomness, no fixed cluster count; two quadratures end up in the same group iff a chain
    of pairwise similarities >= tau connects them, full stop."""

    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def group_by_similarity(vectors: list[np.ndarray], tau_sim: float) -> list[int]:
    """Group id per index (stable: the lowest original index in a group is its id). Only vectors with real energy
    (non-zero norm) can ever join a group; an all-zero vector gets its own singleton group."""
    n = len(vectors)
    uf = _UnionFind(n)
    for i in range(n):
        for j in range(i + 1, n):
            if cosine_similarity(vectors[i], vectors[j]) >= tau_sim:
                uf.union(i, j)
    return [uf.find(i) for i in range(n)]


def _default_tau_sim(confident_vectors: list[np.ndarray], confident_arcs: list[int]) -> dict:
    """Derives tau_sim from real same-track data: cosine similarity of CONFIDENT-quadrature pairs that share the
    SAME decided arc vs pairs with a DIFFERENT one. Returns the stats, not just a number, so a caller can see the
    separation (or lack of it) that justified the pick, same as every other threshold calibrated this session."""
    same, diff = [], []
    n = len(confident_vectors)
    for i in range(n):
        for j in range(i + 1, n):
            s = cosine_similarity(confident_vectors[i], confident_vectors[j])
            (same if confident_arcs[i] == confident_arcs[j] else diff).append(s)
    return {"same_arc": sorted(same), "different_arc": sorted(diff)}


@dataclass
class LoopResolution:
    quadrature: int
    resolved_arc: int | None
    group_id: int
    group_size: int
    n_confident_in_group: int
    combined_best_score: float | None
    combined_near_ties: int | None


def resolve_type_b_by_loop_evidence(
    quadratures: list[dict],         # [{quadrature, vector(list[12]), weight_sum, type: 'CONF'|'A'|'B'|'V', cands: set[int]|None, color_digit: str|None}]
    tau_sim: float,
) -> dict[int, LoopResolution]:
    """Step 1 (per the approved spec): groups quadratures of the SAME track by loop repetition, then for every
    Type-B quadrature combines its own vector with every CONFIDENT quadrature's vector in the same group (never
    with other Type-B's, to avoid compounding tied/noisy evidence against itself) and re-fits via the exact frozen
    _band_fit/_fit_arcs (same NEAR_TIE_FRACTION, same confidence floor - nothing re-tuned). A combined fit only
    "resolves" the tie if its winner is one of the quadrature's OWN original tied candidates (never a new arc the
    quadrature's own evidence never proposed) AND the combination is newly confident (no more near-ties).
    Quadratures with no repetition (group size 1, or no CONFIDENT groupmate) are left untouched, for the HMM
    resolver (step 2) to attempt instead."""
    vectors = [np.array(q["vector"]) for q in quadratures]
    group_ids = group_by_similarity(vectors, tau_sim)
    by_group: dict[int, list[int]] = {}
    for i, g in enumerate(group_ids):
        by_group.setdefault(g, []).append(i)

    out: dict[int, LoopResolution] = {}
    for i, q in enumerate(quadratures):
        if q["type"] != "B":
            continue
        group = by_group[group_ids[i]]
        confident_members = [j for j in group if j != i and quadratures[j]["type"] == "CONF"]
        if not confident_members:
            out[q["quadrature"]] = LoopResolution(q["quadrature"], None, group_ids[i], len(group), 0, None, None)
            continue
        total_weight = q["weight_sum"]
        combined = vectors[i] * q["weight_sum"]
        for j in confident_members:
            combined = combined + vectors[j] * quadratures[j]["weight_sum"]
            total_weight += quadratures[j]["weight_sum"]
        combined_mean = combined / total_weight if total_weight > 1e-9 else combined
        fit = hc._band_fit(combined_mean)  # noqa: SLF001 - same-package reuse of the frozen fit, not duplicated
        resolved = None
        if fit.confident and fit.best_arc in q["cands"]:
            resolved = fit.best_arc
        out[q["quadrature"]] = LoopResolution(q["quadrature"], resolved, group_ids[i], len(group),
                                               len(confident_members), fit.best_score, fit.near_ties)
    return out
