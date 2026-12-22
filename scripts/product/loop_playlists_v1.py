"""loop_playlists_v1 (2026-12-22): the rule of "playlists de loops por color" - PURE and READ-ONLY.

A loop is a quadrature of colour X that mate repeats live. There is one playlist per arc (6) plus "Sin armonía". This
module only answers WHICH tracks belong in each and in WHAT ORDER; it reads nothing and writes nothing (the writer
comes later and goes through playlist_edit_v1). Input per quadrature is loop_inputs_v1's record. Rule (mate's design):

  Family of loop X = X and its two neighbours on the circle of fifths (ring_dist <= 1). Whole track, the quadrature
  sequence UNCOMPRESSED, quadratures counted - never cues, never percentages, never time thresholds.
  a) every colour stretch must be in the family: ONE stretch at ring_dist >= 2 and the track is out.
  b) a green with no real harmony is compatible.
  c) a doubtful stretch (a green WITH harmony: tie / low confidence) is judged by its possible colours against the
     FAMILY of the loop (corrected 2026-12-22, Opus): all inside -> a colour of the family (counts as "seguro");
     some in, some out -> "con duda"; all outside -> the track is out.
  d) voice is judged by the arc under it like a colour; an arc that is not reliable is treated as (c); voice with no
     possible colour at all -> "con duda".
  e) a track with no colour stretch is not in the colour playlists. (A "colour stretch" is a colour quadrature; voice
     alone is not one.)
  "Sin armonía": every quadrature is a green with no real harmony.
  Only tracks with complete sections (4 transitions answered, none to re-mark) are listed, unless the caller says the
  sections are not required (a preview that is labelled as such, never a write).

Groups (transparent, never a hidden score; levels 1 and 2 merged 2026-12-22, Opus): "seguros" = every stretch is inside the
family (colour, neighbour, green without harmony, or a doubt whose possible colours are all inside); "con duda" = some
stretch is in doubt between inside and outside the family, or voice with no possible colour. Within a group: the larger
SHARE of the track's quadratures that is the loop colour first (exact fractions, never floats); then a total
tie-break: newest added date, then numeric ID. Manual pins/exclusions always win; a pinned track that does not meet
the rule goes LAST with the reason.
"""
from __future__ import annotations

from fractions import Fraction
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop_halves_v1 as lh  # noqa: E402

RULE_FAMILIA, RULE_MITADES = "familia", "mitades"  # mitades = Opus's proposal, prepared and NOT applied (loop_halves_v1)
SEGURO, CON_DUDA = "seguros", "con_duda"
GROUP_ORDER = {SEGURO: 0, CON_DUDA: 1}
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
    """One quadrature against loop X -> ('own'|'neighbor'|'free'|'context'|'out', detail).

    A doubtful stretch (a green WITH harmony, or voice whose arc underneath is not reliable) is judged by its possible
    colours (the tied arcs / the most probable one) against the FAMILY of the loop - "far" is never a property of the tie
    itself, it depends on which loop is being built (a Rojo/Amarillo tie is entirely inside the family of Naranja):
      all inside the family  -> it counts as a colour of the family (own if every possible colour is the loop's, else neighbor)
      some in, some out      -> context ("con duda")
      all outside            -> out
      no possible colour     -> voice: context ("con duda"); a green without harmony stays free (rule b)."""
    kind = q["kind"]
    where = {"quadrature": q["quadrature"], "start_seconds": q["start_seconds"]}
    if kind == "color" or (kind == "voice" and q.get("reliable")):
        arc = q["arc"] if kind == "color" else q["under_arc"]
        d = ring_dist(loop, arc)
        if d == 0:
            return "own", None
        return ("neighbor", None) if d == 1 else ("out", {**where, "arc": arc, "under_voice": kind == "voice"})
    doubt = q.get("doubt_arcs") or []
    if not doubt:
        return ("context", {**where, "how": "voice_no_arc", "arcs": []}) if kind == "voice" else ("free", None)
    if rule == RULE_MITADES and q.get("half_scores"):
        th = q["thresholds"]
        c = lh.classify(q["arc_scores"], q["half_scores"], loop, th["tie_fraction"], th["confidence"])
        info = {**where, "how": "halves_" + c["why"], "arcs": list(doubt), "family_arc": c["family_arc"],
                "half_start_seconds": q.get("half_start_seconds")}
        if c["verdict"] == lh.COMPATIBLE:
            return ("own", None) if c["family_arc"] == loop else ("neighbor", None)
        if c["verdict"] == lh.INCOMPATIBLE:
            return "out", {**info, "doubt": True}
        return "context", info
    inside = [a for a in doubt if in_family(loop, a)]
    if len(inside) == len(doubt):
        return ("own", None) if all(a == loop for a in doubt) else ("neighbor", None)
    if inside:
        how = "voice_doubt" if kind == "voice" else ("tie" if q.get("cause") == "empate" else "low_confidence")
        return "context", {**where, "how": how, "arcs": list(doubt)}
    return "out", {**where, "arcs": list(doubt), "doubt": True}


def evaluate(quads: list[dict], loop: int, rule: str = RULE_FAMILIA) -> dict:
    """Does the track belong in colour playlist `loop` (arc 0..5)? Returns fits, group, counts, the context-resolved
    stretches and, when it does not fit, the first stretch that rules it out."""
    own = neighbor = 0
    context: list[dict] = []
    first_out = None
    has_colour = False
    for q in sorted(quads, key=lambda x: x["quadrature"]):
        has_colour = has_colour or q["kind"] == "color"
        verdict, detail = _judge(q, loop, rule)
        if verdict == "own":
            own += 1
        elif verdict == "neighbor":
            neighbor += 1
        elif verdict == "context":
            context.append(detail)
        elif verdict == "out" and first_out is None:
            first_out = detail
    base = {"own": own, "neighbor": neighbor, "context": context, "out_at": first_out}
    if not has_colour:
        return {**base, "fits": False, "group": None, "reason": "sin_color"}
    if first_out is not None:
        return {**base, "fits": False, "group": None, "reason": "color_lejano"}
    return {**base, "fits": True, "group": CON_DUDA if context else SEGURO, "reason": None}


def evaluate_sin_armonia(quads: list[dict]) -> dict:
    ok = bool(quads) and all(q["kind"] == "green" and q.get("cause") == "sin_armonia" for q in quads)
    return {"own": len(quads) if ok else 0, "neighbor": 0, "context": [], "out_at": None, "fits": ok,
            "group": SEGURO if ok else None, "reason": None if ok else "no_es_sin_armonia"}


def _date_key(added: str | None) -> int:
    return -int(added.replace("-", "")) if added else 1  # newest first; no date last


def _id_key(content_id: str) -> tuple:
    return (0, int(content_id)) if content_id.isdigit() else (1, content_id)


def _sort_key(entry: dict) -> tuple:
    return (GROUP_ORDER[entry["group"]], Fraction(-entry["own"], max(entry["total"], 1)), _date_key(entry["added"]),
            _id_key(entry["content_id"]))


def build_playlists(tracks: dict[str, dict], manual: dict | None = None, require_sections: bool = True,
                    rule: str = RULE_FAMILIA) -> dict:
    """tracks: {content_id: {"quads": [...], "sections_complete": bool, "added": 'YYYY-MM-DD'|None}}.
    manual: {loop_key: {"pin": [ids], "exclude": [ids]}} (a person's decision: it always wins).
    Returns {loop_key: [entry, ...]} for all 7 loops, in playlist order. Entry: content_id, group, own, total, added,
    composition, context (the stretches resolved by context), pinned, warning (reason + stretch) or None."""
    manual = manual or {}
    result: dict = {}
    for loop in LOOP_KEYS:
        pins = set((manual.get(loop) or {}).get("pin") or [])
        excluded = set((manual.get(loop) or {}).get("exclude") or [])
        natural, forced = [], []
        for cid in sorted(tracks, key=_id_key):
            t = tracks[cid]
            if cid in excluded:
                continue
            ev = evaluate_sin_armonia(t["quads"]) if loop == SIN_ARMONIA_KEY else evaluate(t["quads"], loop, rule)
            sections_ok = t.get("sections_complete", False) or not require_sections
            entry = {"content_id": cid, "added": t.get("added"), "own": ev["own"], "total": len(t["quads"]), "group": ev["group"],
                     "composition": composition(t["quads"]), "context": ev["context"], "pinned": cid in pins, "warning": None}
            if ev["fits"] and sections_ok:
                natural.append(entry)
            elif cid in pins:
                reason = ev["reason"] if not ev["fits"] else "sin_secciones"
                entry["warning"] = {"reason": reason, "at": ev["out_at"]}
                forced.append(entry)
        natural.sort(key=_sort_key)
        forced.sort(key=lambda e: (_date_key(e["added"]), _id_key(e["content_id"])))
        result[loop] = natural + forced
    return result


def mmss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def arc_label(arc: int) -> str:
    from texts_v1 import TXT
    return getattr(TXT.loop_playlists_v1, f"arco_{arc}")


def loop_label(loop) -> str:
    from texts_v1 import TXT
    return TXT.loop_playlists_v1.sin_armonia if loop == SIN_ARMONIA_KEY else arc_label(loop)


def describe_context(ctx: dict) -> str:
    """How one stretch was resolved by context ("con duda"), in the words the screen shows."""
    from texts_v1 import TXT
    t, when = TXT.loop_playlists_v1, mmss(ctx["start_seconds"])
    arcs = " / ".join(arc_label(a) for a in ctx["arcs"])
    how = ctx["how"]
    if how == "tie":
        return t.contexto_empate(when, arcs)
    if how == "low_confidence":
        return t.contexto_confianza_baja(when, arcs)
    if how == "halves_mitad":
        return t.contexto_mitad(when, arcs)
    if how == "halves_pobre":
        return t.contexto_pobre(when, arcs)
    if how == "voice_no_arc":
        return t.contexto_voz_sin_arco(when)
    return t.contexto_voz_dudosa(when, arcs)


def describe_warning(warning: dict) -> str:
    """Why a pinned track does not meet the rule (shown next to it, never hides it)."""
    from texts_v1 import TXT
    t, reason, at = TXT.loop_playlists_v1, warning["reason"], warning.get("at")
    if reason == "color_lejano" and at:
        arc = at["arc"] if "arc" in at else at["arcs"][0]
        return t.color_lejano(arc_label(arc).split(" · ")[0], mmss(at["start_seconds"]))
    return {"sin_secciones": t.sin_secciones, "sin_color": t.sin_color}.get(reason, t.no_es_sin_armonia)


def playlists_to_create(result: dict) -> list:
    """The loop playlists worth creating in Rekordbox: the six colour ones, and "Sin armonía" only while it is not empty
    (an empty one is never created). A colour playlist keeps existing when emptied so it can be refreshed."""
    return [loop for loop in LOOP_KEYS if loop != SIN_ARMONIA_KEY or result.get(SIN_ARMONIA_KEY)]
