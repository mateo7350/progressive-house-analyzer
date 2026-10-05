"""Projection-only compression rules for frozen H/V/R state runs."""
from __future__ import annotations


def vocal_transition(left: dict, right: dict) -> bool:
    """True only when the frozen Vocal bit changes at this run boundary."""
    return left["state_bits"][1] != right["state_bits"][1]


def project_state_runs(runs: list[dict], *, protect_vocal_transitions: bool = True) -> tuple[list[dict], list[dict]]:
    """Project state changes, omitting only eligible one-quadrature excursions.

    The full timeline is never modified. The FIRST run now emits a cue too (user decision 2026-10-05, "cue del
    inicio"): the track's own first section gets a real Memory Cue, same colour/comment rules as any other, marked
    ``is_first_section`` so callers that must not let it affect approvals (``review_decisions.fingerprint``) can
    exclude it. It can never be removed or recoloured by compression below: the one-quadrature-excursion search
    only ever considers ``range(1, len(active) - 1)``, so index 0 (and the last index) are structurally never the
    excursion being omitted - at most, index 0 absorbs a merge as ``before`` and keeps its own start/state exactly,
    only its end extends. If cue pressure exceeds ten (now counting every emitted cue, the first included), a
    temporary A→B→A run can be omitted only when neither boundary changes the Vocal bit. A run marked ``protected``
    (Melody V1 "Evidencia breve", 2026-10-01) is never omitted either.
    """
    active = [dict(run, source_runs=[run["run"]]) for run in runs]
    removed = []
    while len(active) > 10:
        index = next(
            (
                i for i in range(1, len(active) - 1)
                if active[i]["quadrature_count"] == 1
                and not active[i].get("protected")
                and active[i - 1]["state_bits"] == active[i + 1]["state_bits"]
                and (
                    not protect_vocal_transitions
                    or (
                        not vocal_transition(active[i - 1], active[i])
                        and not vocal_transition(active[i], active[i + 1])
                    )
                )
            ),
            None,
        )
        if index is None:
            break
        before, excursion, after = active[index - 1], active[index], active[index + 1]
        removed.append({
            "source_run": excursion["run"], "quadrature": excursion["start_quadrature"],
            "state_bits": excursion["state_bits"], "color": excursion["color"],
            "previous_state": before["state_bits"], "next_state": after["state_bits"],
            "reason": "one-quadrature A->B->A temporary excursion omitted in Rekordbox projection only",
        })
        merged = dict(before)
        merged["end_quadrature"] = after["end_quadrature"]
        merged["end_seconds"] = after["end_seconds"]
        merged["quadrature_count"] = before["quadrature_count"] + after["quadrature_count"]
        merged["source_runs"] = before["source_runs"] + after["source_runs"]
        active[index - 1:index + 2] = [merged]
    cues = [
        {
            "start_seconds": run["start_seconds"], "quadrature": run["start_quadrature"],
            "state_bits": run["state_bits"], "color": run["color"], "source_runs": run["source_runs"],
            **({"is_first_section": True} if i == 0 else {}),
        }
        for i, run in enumerate(active)
    ]
    return removed, cues
