"""Project frozen 3-bit state runs into Rekordbox cue changes without altering analysis."""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.memory_cue_projection import project_state_runs


SOURCE = ROOT / "output" / "three_bit_timeline_v1"
OUT = ROOT / "output" / "memory_cue_projection_v1"
TRACK_IDS = ("rezident", "lane8", "mos", "yashar", "dixieland")
COLORS = {"GREEN": "#31b65b", "AQUAMARINE": "#25cdb4", "BLUE": "#3777dd", "PINK": "#e86eae", "RED": "#e64b4b", "PURPLE": "#9b59c8", "YELLOW": "#e2bc2d", "ORANGE": "#e88635"}


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def project(runs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Project with Vocal boundaries protected from A→B→A compression."""
    return project_state_runs(runs, protect_vocal_transitions=True)


def make_index(tracks: list[dict]) -> None:
    cards = "".join(f"<section><h2>{html.escape(t['track'])}</h2><p>{t['state_runs']} internal runs → {t['raw_transition_cues']} raw transition cues → {t['final_memory_cues']} projected cues. Removed excursions: {t['temporary_excursions_removed']}. {'≤10 PASS' if t['fits_10'] else '>10 NEEDS FURTHER COMPRESSION'}.</p><div class='full' id='full-{t['id']}'></div><div class='projected' id='projected-{t['id']}'></div></section>" for t in tracks)
    payload = json.dumps(tracks, ensure_ascii=False, separators=(",", ":"))
    page = f'''<!doctype html><meta charset="utf-8"><title>Memory Cue Projection V1</title><style>body{{font:15px system-ui;margin:28px;max-width:1500px;background:#10131a;color:#eef3fa}}section{{margin:30px 0}}h1{{margin-bottom:6px}}p{{color:#bac8d8}}.full,.projected{{position:relative;height:52px;border:1px solid #44536a;margin:8px 0;background:#192330}}.projected{{height:42px}}.segment{{position:absolute;top:0;bottom:0;border-right:1px solid #10131a}}.segment span{{position:absolute;left:4px;bottom:4px;font-size:11px;font-weight:700;color:#07111b}}.cue{{position:absolute;top:0;bottom:0;width:3px;background:#fff;box-shadow:0 0 4px #fff}}.cue b{{position:absolute;top:2px;left:4px;white-space:nowrap;font-size:10px}}.label{{font-size:12px;color:#9fb2c6}}</style><h1>Memory Cue Projection V1</h1><p>FULL INTERNAL TIMELINE remains source of truth. The line below each timeline shows only projected Rekordbox state-change cues; the initial state has no cue. Temporary one-quadrature A→B→A omissions do not alter the internal timeline.</p>{cards}<script>const T={payload},C={json.dumps(COLORS)};for(const t of T){{let end=t.internal_runs.at(-1).end_seconds,full=document.querySelector('#full-'+t.id),proj=document.querySelector('#projected-'+t.id);t.internal_runs.forEach(r=>{{let e=document.createElement('i');e.className='segment';e.style.left=(100*r.start_seconds/end)+'%';e.style.width=(100*(r.end_seconds-r.start_seconds)/end)+'%';e.style.background=C[r.color];e.innerHTML='<span>'+r.state_bits+'</span>';full.append(e)}});t.projected_cues.forEach(c=>{{let e=document.createElement('i');e.className='cue';e.style.left=(100*c.start_seconds/end)+'%';e.innerHTML='<b>Q'+String(c.quadrature).padStart(2,'0')+' '+c.state_bits+'</b>';proj.append(e)}})}};</script>'''
    (OUT / "index.html").write_text(page, encoding="utf-8")


def main() -> None:
    tracks = []
    for track_id in TRACK_IDS:
        timeline = json.loads((SOURCE / track_id / "timeline.json").read_text(encoding="utf-8"))
        removed, cues = project(timeline["state_runs"])
        raw = len(timeline["state_runs"]) - 1
        tracks.append({"id": track_id, "track": timeline["track"], "state_runs": len(timeline["state_runs"]), "raw_transition_cues": raw, "temporary_excursions_removed": len(removed), "final_memory_cues": len(cues), "fits_10": len(cues) <= 10, "internal_runs": timeline["state_runs"], "omitted_excursions": removed, "projected_cues": cues})
    summary = {"status": "MEMORY_CUE_PROJECTION_SIMULATION_ONLY", "source_of_truth": "output/three_bit_timeline_v1/*/timeline.json unchanged", "rules": {"initial_state": "implicit; no cue for first run", "raw_cues": "one cue per subsequent state run", "temporary_excursion": "chronologically omit one-quadrature A->B->A only when raw transitions exceed 10 and neither boundary changes Vocal", "vocal_transitions_protected": True, "no_other_compression": True}, "tracks": tracks, "rekordbox_db_written": False}
    dump(OUT / "summary.json", summary)
    make_index(tracks)
    print(json.dumps([{k: t[k] for k in ("id", "state_runs", "raw_transition_cues", "temporary_excursions_removed", "final_memory_cues", "fits_10")} for t in tracks], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
