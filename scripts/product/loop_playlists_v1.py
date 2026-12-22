"""loop_playlists_v1 (2026-12-22): the rule of "playlists de loops por color" - PURE and READ-ONLY.

A loop is a quadrature of colour X that mate repeats live. There is one playlist per arc (6) plus "Sin armonía". This
module only answers WHICH tracks belong in each and in WHAT ORDER; it reads nothing and writes nothing (the writer
comes later and goes through playlist_edit_v1). Input per quadrature is loop_inputs_v1's record.

BINARY (mate's decision, confirmed by Opus 2026-12-22): a track is compatible with loop X and goes in, or it does not and
stays out. No "con duda" state, no levels. Rule (the family rule; the halves rule stays calculable but was NOT adopted:
against the neighbouring confident quadratures it was contradicted in 57 % of the cases, the criterion was < 10 %):

  Family of loop X = X and its two neighbours on the circle of fifths (ring_dist <= 1). Whole track, the quadrature
  sequence UNCOMPRESSED, quadratures counted - never cues, never percentages, never time thresholds.
  a) every colour stretch must be in the family: ONE stretch at ring_dist >= 2 and the track stays out.
  b) a green with no real harmony is compatible.
  c) a doubtful stretch (a green WITH harmony: tie / low confidence) is judged by its possible colours against the
     FAMILY of the loop: all inside -> compatible; ANY possible colour outside -> the track stays out.
  d) voice is judged by the arc under it like a colour; an arc that is not reliable is treated as (c); voice with no
     possible colour at all cannot be judged -> out.
  e) a track with no colour stretch is not in the colour playlists. (A "colour stretch" is a colour quadrature; voice
     alone is not one.)
  "Sin armonía": every quadrature is a green with no real harmony.
  Only tracks with complete sections (4 transitions answered, none to re-mark) are listed, unless the caller says the
  sections are not required (a preview that is labelled as such, never a write).

Order (transparent, never a hidden score): the larger SHARE of the track's quadratures that is the loop colour first
(exact fractions, never floats); then a total tie-break: newest added date, then numeric ID. Manual pins/exclusions
always win; a pinned track that does not meet the rule goes LAST with the reason, shown in PHA only. For each playlist
the tracks left out are listed with their reason (time + cause).
"""
from __future__ import annotations

from fractions import Fraction
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop_halves_v1 as lh  # noqa: E402

RULE_FAMILIA, RULE_MITADES = "familia", "mitades"  # mitades = Opus's proposal, prepared and NOT applied (loop_halves_v1)
SIN_ARMONIA_KEY = "sin_armonia"
LOOP_KEYS = (0, 1, 2, 3, 4, 5, SIN_ARMONIA_KEY)


def ring_dist(a: int, b: int) -> int:
    d = abs(a - b) % 6
    return min(d, 6 - d)


def in_family(loop: int, arc: int) -> bool:
    return ring_dist(loop, arc) <= 1


def composition(quads: list[dict]) -> dict:
    """What the track is made of, by quadrature count: colour per arc, voice, and the two kinds of green."""
    arcs = {a: 0 for a in range(6)}
    out = {"arcs": arcs, "voice": 0, "green_sin_armonia": 0, "green_con_armonia": 0, "total": len(quads)}
    for q in quads:
        if q["kind"] == "color":
            arcs[q["arc"]] += 1
        elif q["kind"] == "voice":
            out["voice"] += 1
        elif q.get("cause") == "sin_armonia":
            out["green_sin_armonia"] += 1
        else:
            out["green_con_armonia"] += 1
    return out


def _judge(q: dict, loop: int, rule: str = RULE_FAMILIA) -> tuple[str, dict | None]:
    """One quadrature against loop X -> ('own'|'neighbor'|'free'|'out', detail). Binary: a stretch is compatible or it is
    out. `detail` (out only) says where and why: {"quadrature", "start_seconds", "how", "arcs"}.
      colour / voice with a reliable arc: its arc must be inside the family (own = the loop's, neighbor = a neighbour)
      doubtful stretch: every possible colour inside the family; ANY outside -> out
      voice with no possible colour: out; a green without harmony: free (compatible)."""
    kind = q["kind"]
    where = {"quadrature": q["quadrature"], "start_seconds": q["start_seconds"]}
    if kind == "color" or (kind == "voice" and q.get("reliable")):
        arc = q["arc"] if kind == "color" else q["under_arc"]
        d = ring_dist(loop, arc)
        if d == 0:
            return "own", None
        return ("neighbor", None) if d == 1 else ("out", {**where, "how": "voice_arc" if kind == "voice" else "color", "arcs": [arc]})
    doubt = q.get("doubt_arcs") or []
    if not doubt:
        return ("out", {**where, "how": "voice_no_arc", "arcs": []}) if kind == "voice" else ("free", None)
    if rule == RULE_MITADES and q.get("half_scores"):
        th = q["thresholds"]
        c = lh.classify(q["arc_scores"], q["half_scores"], loop, th["tie_fraction"], th["confidence"])
        if c["verdict"] == lh.COMPATIBLE:
            return ("own", None) if c["family_arc"] == loop else ("neighbor", None)
        return "out", {**where, "how": "halves_" + c["why"], "arcs": list(doubt), "half_start_seconds": q.get("half_start_seconds")}
    if all(in_family(loop, a) for a in doubt):
        return ("own", None) if all(a == loop for a in doubt) else ("neighbor", None)
    how = "voice_doubt" if kind == "voice" else ("tie" if q.get("cause") == "empate" else "low_confidence")
    return "out", {**where, "how": how, "arcs": list(doubt)}


def evaluate(quads: list[dict], loop: int, rule: str = RULE_FAMILIA) -> dict:
    """Does the track belong in colour playlist `loop` (arc 0..5)? Returns fits, the counts of stretches that are the
    loop's colour / a neighbour's, and, when it does not fit, the first stretch that rules it out (`out_at`)."""
    own = neighbor = 0
    first_out = None
    has_colour = False
    for q in sorted(quads, key=lambda x: x["quadrature"]):
        has_colour = has_colour or q["kind"] == "color"
        verdict, detail = _judge(q, loop, rule)
        if verdict == "own":
            own += 1
        elif verdict == "neighbor":
            neighbor += 1
        elif verdict == "out" and first_out is None:
            first_out = detail
    base = {"own": own, "neighbor": neighbor, "out_at": first_out}
    if not has_colour:
        return {**base, "fits": False, "reason": "sin_color"}
    if first_out is not None:
        return {**base, "fits": False, "reason": "afuera"}
    return {**base, "fits": True, "reason": None}


def evaluate_sin_armonia(quads: list[dict]) -> dict:
    ok = bool(quads) and all(q["kind"] == "green" and q.get("cause") == "sin_armonia" for q in quads)
    return {"own": len(quads) if ok else 0, "neighbor": 0, "out_at": None, "fits": ok,
            "reason": None if ok else "no_es_sin_armonia"}


def _date_key(added: str | None) -> int:
    return -int(added.replace("-", "")) if added else 1  # newest first; no date last


def _id_key(content_id: str) -> tuple:
    return (0, int(content_id)) if content_id.isdigit() else (1, content_id)


def _sort_key(entry: dict) -> tuple:
    return (Fraction(-entry["own"], max(entry["total"], 1)), _date_key(entry["added"]), _id_key(entry["content_id"]))


def build_playlists_detail(tracks: dict[str, dict], manual: dict | None = None, require_sections: bool = True,
                           rule: str = RULE_FAMILIA) -> dict:
    """tracks: {content_id: {"quads": [...], "sections_complete": bool, "added": 'YYYY-MM-DD'|None}}.
    manual: {loop_key: {"pin": [ids], "exclude": [ids]}} (a person's decision: it always wins).
    Returns {loop_key: {"entries": [...], "excluded": [...], "pending_sections": n}} for all 7 loops.
      entry: content_id, own, total, added, composition, pinned, warning (reason + stretch, only for a pinned track that
             does not meet the rule; shown in PHA only) or None.
      excluded: the tracks with complete sections that stay out, each {content_id, reason, at} where `at` is the stretch
             (time + arcs + how) that rules it out; a manual exclusion has reason "manual".
      pending_sections: tracks not judged yet because their sections are not complete."""
    manual = manual or {}
    result: dict = {}
    for loop in LOOP_KEYS:
        pins = set((manual.get(loop) or {}).get("pin") or [])
        removed = set((manual.get(loop) or {}).get("exclude") or [])
        natural, forced, left_out, pending = [], [], [], 0
        for cid in sorted(tracks, key=_id_key):
            t = tracks[cid]
            if cid in removed:
                left_out.append({"content_id": cid, "reason": "manual", "at": None})
                continue
            ev = evaluate_sin_armonia(t["quads"]) if loop == SIN_ARMONIA_KEY else evaluate(t["quads"], loop, rule)
            sections_ok = t.get("sections_complete", False) or not require_sections
            entry = {"content_id": cid, "added": t.get("added"), "own": ev["own"], "total": len(t["quads"]),
                     "composition": composition(t["quads"]), "pinned": cid in pins, "warning": None}
            if ev["fits"] and sections_ok:
                natural.append(entry)
            elif cid in pins:
                entry["warning"] = {"reason": ev["reason"] if not ev["fits"] else "sin_secciones", "at": ev["out_at"]}
                forced.append(entry)
            elif not sections_ok:
                pending += 1
            else:
                left_out.append({"content_id": cid, "reason": ev["reason"], "at": ev["out_at"]})
        natural.sort(key=_sort_key)
        forced.sort(key=lambda e: (_date_key(e["added"]), _id_key(e["content_id"])))
        result[loop] = {"entries": natural + forced, "excluded": left_out, "pending_sections": pending}
    return result


def build_playlists(tracks: dict[str, dict], manual: dict | None = None, require_sections: bool = True,
                    rule: str = RULE_FAMILIA) -> dict:
    """{loop_key: [entry, ...]}: the playlists themselves, in order (see build_playlists_detail for the excluded)."""
    return {k: v["entries"] for k, v in build_playlists_detail(tracks, manual, require_sections, rule).items()}


def mmss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def arc_label(arc: int) -> str:
    from texts_v1 import TXT
    return getattr(TXT.loop_playlists_v1, f"arco_{arc}")


def loop_label(loop) -> str:
    from texts_v1 import TXT
    return TXT.loop_playlists_v1.sin_armonia if loop == SIN_ARMONIA_KEY else arc_label(loop)


def describe_exclusion(reason: str, at: dict | None) -> str:
    """Why a track is out of a playlist (or why a pinned one carries a warning), with the time and the cause."""
    from texts_v1 import TXT
    t = TXT.loop_playlists_v1
    if reason == "afuera" and at:
        when = mmss(at["start_seconds"])
        arcs = " / ".join(arc_label(a) for a in at["arcs"])
        how = at["how"]
        if how in ("color", "voice_arc"):
            return t.color_lejano(arc_label(at["arcs"][0]).split(" · ")[0], when)
        return {"tie": t.excluido_empate, "low_confidence": t.excluido_confianza_baja, "voice_doubt": t.excluido_voz_dudosa,
                "halves_mitad": t.excluido_mitad, "halves_pobre": t.excluido_pobre, "halves_fuera": t.excluido_fuera,
                }.get(how, lambda w, a: t.excluido_voz_sin_arco(w))(when, arcs)
    return {"sin_secciones": t.sin_secciones, "sin_color": t.sin_color, "manual": t.excluido_manual}.get(reason, t.no_es_sin_armonia)


def playlists_to_create(result: dict) -> list:
    """The loop playlists worth creating in Rekordbox: the six colour ones, and "Sin armonía" only while it is not empty
    (an empty one is never created). A colour playlist keeps existing when emptied so it can be refreshed."""
    return [loop for loop in LOOP_KEYS if loop != SIN_ARMONIA_KEY or result.get(SIN_ARMONIA_KEY)]
