"""Projection-only compression rules for frozen H/V/R state runs."""
from __future__ import annotations


def vocal_transition(left: dict, right: dict) -> bool:
    """True only when the frozen Vocal bit changes at this run boundary."""
    return left["state_bits"][1] != right["state_bits"][1]


def project_state_runs(runs: list[dict], *, protect_vocal_transitions: bool = True) -> tuple[list[dict], list[dict]]:
    """Project state changes, omitting only eligible one-quadrature excursions.

    The full timeline is never modified. The first run is always implicit:
    in particular an initial ``000`` never emits a GREEN cue. A later
    non-``000`` → ``000`` state run remains an ordinary projected transition
    and therefore emits GREEN. If cue pressure exceeds ten, a
    temporary A→B→A run can be omitted only when neither boundary changes the
    Vocal bit. A run marked ``protected`` (Melody V1 "Evidencia breve", 2026-10-01)
    is never omitted either. The initial run stays implicit.
    """
    active = [dict(run, source_runs=[run["run"]]) for run in runs]
    removed = []
    while len(active) - 1 > 10:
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
        }
        for run in active[1:]
    ]
    return removed, cues
