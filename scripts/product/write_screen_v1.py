"""What "Listos para escribir" shows about one track, worked out from the SAME write plan the writer executes
(harm_write_v1._plan_real_write): how its cues are today, how they will be after the write, and only what changes.

Pure: no database, no files. ``track_view`` never decides anything about the write."""
from __future__ import annotations

from section_hotcues_v1 import PAD_KIND, PAD_SECTION

# A cue that is not at the same time counts as "the same one, moved" only within one quadrature (16 beats, about 8 s at
# 124 BPM) each way; further than that it is one cue removed and another added.
MOVED_WITHIN_MS = 16_000
_SECTION_OF_KIND = {PAD_KIND[pad]: name for pad, name in PAD_SECTION.items()}


def after_memory(today: list[dict], write_plan: dict) -> list[dict]:
    """The track's memory cues once ``write_plan`` is applied: what it deletes leaves, what it inserts enters."""
    gone = {str(c.get("id")) for c in write_plan.get("delete", [])}
    stays = [c for c in today if str(c.get("id")) not in gone]
    return sorted([*stays, *write_plan.get("insert", [])], key=lambda c: c["in_ms"])


def after_hot(today: list[dict], write_plan: dict) -> list[dict]:
    hot = write_plan.get("hot") or {}
    gone = {str(c.get("id")) for c in hot.get("delete", [])}
    stays = [c for c in today if str(c.get("id")) not in gone]
    return sorted([*stays, *hot.get("insert", [])], key=lambda c: c["in_ms"])


def memory_changes(today: list[dict], after: list[dict], colour_name) -> list[dict]:
    """Only what differs, in time order: {"kind": "moved"|"colour"|"added"|"removed"|"comment", "ms", ...}."""
    old = sorted(today, key=lambda c: c["in_ms"])
    new = sorted(after, key=lambda c: c["in_ms"])
    out: list[dict] = []
    pairs: list[tuple[dict, dict]] = []
    for c in list(old):
        same_time = [n for n in new if n["in_ms"] == c["in_ms"]]
        if same_time:
            match = next((n for n in same_time if n["color"] == c["color"]), same_time[0])
            pairs.append((c, match))
            old.remove(c)
            new.remove(match)
    # the closest leftovers first, preferring the same colour
    candidates = sorted(((n["color"] != o["color"], abs(n["in_ms"] - o["in_ms"]), o["in_ms"], n["in_ms"], i, j)
                         for i, o in enumerate(old) for j, n in enumerate(new)
                         if abs(n["in_ms"] - o["in_ms"]) <= MOVED_WITHIN_MS))
    used_old: set[int] = set()
    used_new: set[int] = set()
    for _colour, _far, _a, _b, i, j in candidates:
        if i not in used_old and j not in used_new:
            used_old.add(i)
            used_new.add(j)
            pairs.append((old[i], new[j]))
    for o, n in pairs:
        if o["in_ms"] != n["in_ms"]:
            out.append({"kind": "moved", "ms": o["in_ms"], "toMs": n["in_ms"]})
        if o["color"] != n["color"]:
            out.append({"kind": "colour", "ms": n["in_ms"], "from": colour_name(o["color"]), "to": colour_name(n["color"])})
        if (o.get("comment") or "") != (n.get("comment") or ""):
            out.append({"kind": "comment", "ms": n["in_ms"], "from": o.get("comment") or "", "to": n.get("comment") or ""})
    out += [{"kind": "removed", "ms": o["in_ms"]} for i, o in enumerate(old) if i not in used_old]
    out += [{"kind": "added", "ms": n["in_ms"]} for j, n in enumerate(new) if j not in used_new]
    return sorted(out, key=lambda c: (c["ms"], c["kind"]))


def section_changes(today: list[dict], after: list[dict]) -> list[dict]:
    """The section hot cues (pads A-E) that move, appear, disappear or are repainted. A pad holds one hot cue."""
    old = {c["kind"]: c for c in today if c["kind"] in _SECTION_OF_KIND}
    new = {c["kind"]: c for c in after if c["kind"] in _SECTION_OF_KIND}
    out = []
    for kind, name in _SECTION_OF_KIND.items():
        o, n = old.get(kind), new.get(kind)
        if o is None and n is None:
            continue
        if o is None:
            out.append({"kind": "added", "section": name, "ms": n["in_ms"]})
        elif n is None:
            out.append({"kind": "removed", "section": name, "ms": o["in_ms"]})
        else:
            if o["in_ms"] != n["in_ms"]:
                out.append({"kind": "moved", "section": name, "ms": o["in_ms"], "toMs": n["in_ms"]})
            if o.get("color_table_index") != n.get("color_table_index"):
                out.append({"kind": "colour", "section": name, "ms": n["in_ms"]})
    return out


def strip(memory: list[dict], colour_name) -> list[dict]:
    """[{"ms", "color"}] in time order: each cue paints until the next one."""
    return [{"ms": c["in_ms"], "color": colour_name(c["color"])} for c in sorted(memory, key=lambda c: c["in_ms"])]


def sections(hot: list[dict]) -> list[dict]:
    return [{"name": _SECTION_OF_KIND[c["kind"]], "ms": c["in_ms"]}
            for c in sorted(hot, key=lambda c: c["in_ms"]) if c["kind"] in _SECTION_OF_KIND]


def track_view(today_memory: list[dict], today_hot: list[dict], write_plan: dict, written_before: bool,
               colour_name, owned_hot: list[dict] = ()) -> dict:
    """``written_before``: PHA already has something of its own on the track. "new" = it has nothing.
    ``owned_hot``: the hot cues PHA's last write left (by row id): only those, and the ones this write adds, are
    sections - a person's own hot cue on a pad is not one."""
    mine = {str(c.get("id")) for c in owned_hot}
    today_hot = [c for c in today_hot if str(c.get("id")) in mine]
    memory = after_memory(today_memory, write_plan)
    hot = after_hot(today_hot, write_plan)
    return {
        "kind": "change" if written_before else "new",
        "today": {"strip": strip(today_memory, colour_name), "sections": sections(today_hot)},
        "after": {"strip": strip(memory, colour_name), "sections": sections(hot)},
        "changes": memory_changes(today_memory, memory, colour_name),
        "sectionChanges": section_changes(today_hot, hot),
        "cueCount": len(write_plan.get("insert", [])),
        "sectionCount": len(sections((write_plan.get("hot") or {}).get("insert", []))),
    }
