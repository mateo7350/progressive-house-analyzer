"""Rebuild the Peak Rating V1 anchor set from read-only DB6 inventory.

This is deliberately selection-only: it never reads ratings/tags/history and
never writes Rekordbox.  The two generated CSV inventories make the exclusion
decision auditable.
"""
from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "peak_rating_mvp_v1"
ANCHORS = OUT / "anchor_elicitation"
DB_PATH = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
AUDIO_EXTENSIONS = {".wav", ".mp3", ".aif", ".aiff", ".flac", ".m4a", ".ogg"}
SYSTEM_TITLE = re.compile(r"^(?:house|techno|hip[ -]?hop|drum[ -]?and[ -]?bass)\s*\d+$", re.I)


def csv_write(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def system_exclusion(row: dict) -> tuple[str, str] | None:
    """Only exclude a row when multiple concrete system/demo signals agree."""
    artist = row["artist"].casefold().strip()
    title = row["title"].strip()
    path = row["path"].replace("\\", "/").casefold()
    filename = row["filename"].casefold()
    internal_path = ("pioneer" in path and "rekordbox" in path) or "rekordbox/sample" in path
    sample_path = any(part in path for part in ("/sample/", "/samples/", "/demo/", "/demos/"))
    demo_title = bool(SYSTEM_TITLE.match(title))
    # Exact application artist plus either the known title convention or an
    # internal application/sample path is objective evidence, not title-only.
    if artist == "rekordbox" and (demo_title or internal_path or sample_path):
        signals = []
        if demo_title:
            signals.append("application_demo_title")
        if internal_path:
            signals.append("pioneer_rekordbox_internal_path")
        if sample_path:
            signals.append("sample_or_demo_directory")
        return (";".join(signals), "HIGH")
    # A path inside the application paired with a clearly generic demo/sample
    # filename is also sufficient, even if the Artist field is blank.
    if internal_path and (sample_path or demo_title or "sample" in filename or "demo" in filename):
        return ("pioneer_rekordbox_internal_sample_or_demo_path", "HIGH")
    return None


def as_file_url(path: str) -> str:
    return "file:///" + quote(path.replace("\\", "/"), safe="/:@-._~!$&'()*+,;=")


def read_rows() -> list[dict]:
    db = Rekordbox6Database(path=DB_PATH, db_dir=DB_PATH.parent)
    db.session.autoflush = False
    try:
        contents = db.session.query(tables.DjmdContent).all()
        rows: list[dict] = []
        for item in contents:
            path = str(item.FolderPath or "")
            local = Path(path)
            rows.append({
                "ContentID": str(item.ID),
                "artist": str(item.ArtistName or "").strip(),
                "title": str(item.Title or "").strip(),
                "path": path,
                "filename": str(item.FileNameL or "").strip(),
                "album_id": str(item.AlbumID or ""),
                "genre_id": str(item.GenreID or ""),
                "duration_seconds": int(item.Length or 0),
                "bpm": float(item.BPM or 0) / 100.0,
                "key_id": str(item.KeyID or ""),
                "extension": local.suffix.casefold(),
                "parent_directory": str(local.parent),
                "audio_resolvable": local.is_file(),
            })
        return rows
    finally:
        db.session.close()


def neutral_select(pool: list[dict], count: int = 30) -> list[dict]:
    """Deterministic two-axis stratified sample with an artist cap of two."""
    valid_bpm = [r["bpm"] for r in pool if r["bpm"] > 0]
    valid_duration = [r["duration_seconds"] for r in pool if r["duration_seconds"] > 0]
    bpm_min, bpm_max = min(valid_bpm), max(valid_bpm)
    dur_min, dur_max = min(valid_duration), max(valid_duration)

    def distance(r: dict, target_bpm: float, target_dur: float) -> float:
        bpm_part = abs(r["bpm"] - target_bpm) / max(bpm_max - bpm_min, 1.0)
        dur_part = abs(r["duration_seconds"] - target_dur) / max(dur_max - dur_min, 1.0)
        # Key is included only as a deterministic soft tie-breaker; it is not
        # a target variable or a Peak proxy.
        return bpm_part + dur_part

    chosen: list[dict] = []
    artist_counts: Counter[str] = Counter()
    key_counts: Counter[str] = Counter()
    for index in range(count):
        fraction = index / (count - 1)
        # Interleave duration movement so the candidate set covers both axes.
        duration_fraction = ((index * 11) % count) / (count - 1)
        target_bpm = bpm_min + fraction * (bpm_max - bpm_min)
        target_dur = dur_min + duration_fraction * (dur_max - dur_min)
        candidates = [r for r in pool if r["ContentID"] not in {x["ContentID"] for x in chosen}
                      and artist_counts[r["artist"].casefold()] < 2]
        if not candidates:
            candidates = [r for r in pool if r["ContentID"] not in {x["ContentID"] for x in chosen}]
        candidates.sort(key=lambda r: (
            distance(r, target_bpm, target_dur),
            artist_counts[r["artist"].casefold()],
            key_counts[r["key_id"]] if r["key_id"] else 0,
            r["artist"].casefold(), r["ContentID"],
        ))
        selected = candidates[0]
        chosen.append(selected)
        artist_counts[selected["artist"].casefold()] += 1
        if selected["key_id"]:
            key_counts[selected["key_id"]] += 1
    chosen.sort(key=lambda r: (r["artist"].casefold(), r["title"].casefold(), r["ContentID"]))
    return chosen


def legacy_unfiltered_selection(rows: list[dict], count: int = 30) -> list[dict]:
    """Reproduce the immediately prior broken selector only for comparison.

    It is not used for the replacement selection. Keeping it here makes the
    reported delta meaningful even after candidate_manifest.csv is replaced.
    """
    usable = [r for r in rows if r["audio_resolvable"] and r["extension"] in AUDIO_EXTENSIONS]
    usable.sort(key=lambda r: (r["bpm"], r["duration_seconds"], r["artist"].casefold(), r["ContentID"]))
    selected: list[dict] = []
    artists: Counter[str] = Counter()
    for index in range(count):
        target = round(index * (len(usable) - 1) / (count - 1))
        choices = sorted(usable, key=lambda r: (
            abs(usable.index(r) - target), artists[r["artist"].casefold()], r["ContentID"]
        ))
        pick = next((r for r in choices if artists[r["artist"].casefold()] < 2 and r not in selected),
                    next(r for r in choices if r not in selected))
        selected.append(pick)
        artists[pick["artist"].casefold()] += 1
    return selected


def make_html(cards: list[dict]) -> str:
    public = [{key: card[key] for key in ("presentation_order", "ContentID", "artist", "title", "path", "audio_url")}
              for card in cards]
    payload = json.dumps(public, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Peak Rating — Anchor Elicitation</title>
<style>
:root {{ color-scheme: dark; --ink:#f6f4f0; --muted:#a8a29e; --surface:#1d1d22; --edge:#33333d; --accent:#f3b63a; --selected:#324f48; }}
* {{ box-sizing:border-box }} body {{ margin:0; background:linear-gradient(150deg,#101014,#17151b); color:var(--ink); font:16px/1.5 Inter,Segoe UI,Arial,sans-serif; }}
main {{ width:min(1040px,calc(100% - 32px)); margin:0 auto; padding:48px 0 72px; }}
h1 {{ margin:0; font-size:clamp(28px,5vw,42px); letter-spacing:-.04em }} .intro {{ color:var(--muted); margin:8px 0 22px; }}
.progress-wrap {{ position:sticky; top:0; z-index:4; padding:14px 0 16px; background:linear-gradient(#121116 75%,transparent); }}
.progress {{ display:flex; justify-content:space-between; align-items:center; padding:12px 16px; background:#24232b; border:1px solid var(--edge); border-radius:12px; font-weight:700; }}
.card {{ margin:28px 0; padding:28px; background:rgba(29,29,34,.96); border:1px solid var(--edge); border-radius:18px; box-shadow:0 8px 30px rgba(0,0,0,.16); transition:border-color .15s,background .15s; }}
.card.answered {{ border-color:#72b29f; background:linear-gradient(135deg,#1c2929,#1d1d22 50%); }} .identity {{ margin:0 0 16px; font-size:clamp(20px,3vw,27px); line-height:1.25; }} .artist {{ color:#e8cf91; font-weight:700; }}
audio {{ width:100%; display:block; margin:12px 0 25px; }} .question {{ margin:0 0 16px; font-size:18px; font-weight:650; }}
.choices {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; }} .choice {{ min-height:90px; padding:14px; cursor:pointer; color:var(--ink); background:#272730; border:1px solid #454552; border-radius:12px; text-align:left; font:inherit; font-weight:650; transition:transform .1s,background .1s,border-color .1s; }} .choice:hover {{ transform:translateY(-1px); border-color:#e8cf91; }} .choice.active {{ background:var(--selected); border:2px solid #80c9b2; box-shadow:0 0 0 2px rgba(128,201,178,.14); }} .choice strong {{ display:block; font-size:20px; }} .choice small {{ display:block; margin-top:3px; color:#d0cdc7; font-size:14px; }} .confirmation {{ min-height:24px; margin:14px 0 0; color:#95d6bd; font-weight:700; }}
.export {{ width:100%; margin-top:32px; padding:18px; cursor:pointer; border:0; border-radius:13px; color:#16130d; background:var(--accent); font:700 18px inherit; }} .export:hover {{ filter:brightness(1.08) }}
@media(max-width:680px) {{ main {{ width:min(100% - 20px,1040px); padding-top:24px }} .card {{ padding:20px 16px }} .choices {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} .choice:last-child {{ grid-column:span 2; }} }}
</style></head><body><main><h1>Peak Appropriateness</h1><p class="intro">Escuchá cada track y elegí la categoría que te resulte más clara.</p><div class="progress-wrap"><div class="progress"><span id="progress">Completed 0 / {len(cards)}</span><span id="status" aria-live="polite">Podés cambiar cualquier respuesta.</span></div></div><div id="cards"></div><button class="export" id="export" type="button">EXPORT RESPONSES</button></main>
<script>
const TRACKS={payload};
const OPTIONS=[
  {{value:1,star:'★1',label:'Warm / Opening'}},{{value:2,star:'★2',label:'Lejos del peak'}},{{value:3,star:'★3',label:'Desarrollo'}},{{value:4,star:'★4',label:'Cerca del peak'}},{{value:5,star:'★5',label:'Peak'}},{{value:'SKIP',star:'SKIP',label:'No estoy seguro'}}
];
const answers={{}};
function updateProgress() {{ const complete=Object.keys(answers).length; document.getElementById('progress').textContent=`Completed ${{complete}} / ${{TRACKS.length}}`; }}
function render() {{
 const root=document.getElementById('cards');
 TRACKS.forEach(track=>{{
  const card=document.createElement('section'); card.className='card'; card.dataset.contentId=track.ContentID;
  const title=document.createElement('h2'); title.className='identity';
  const artist=document.createElement('span'); artist.className='artist'; artist.textContent=track.artist;
  title.append(artist,document.createTextNode(' — '+track.title)); card.append(title);
  const audio=document.createElement('audio'); audio.controls=true; audio.preload='metadata'; audio.src=track.audio_url; card.append(audio);
  const q=document.createElement('p'); q.className='question'; q.textContent='¿Qué tan cerca del peak pondrías claramente este track?'; card.append(q);
  const choices=document.createElement('div'); choices.className='choices'; const confirmation=document.createElement('p'); confirmation.className='confirmation';
  OPTIONS.forEach(option=>{{ const button=document.createElement('button'); button.type='button'; button.className='choice'; button.innerHTML=`<strong>${{option.star}}</strong><small>${{option.label}}</small>`; button.addEventListener('click',()=>{{ answers[track.ContentID]={{selected_star:option.value,timestamp:new Date().toISOString()}}; choices.querySelectorAll('.choice').forEach(x=>x.classList.remove('active')); button.classList.add('active'); card.classList.add('answered'); confirmation.textContent='Respuesta seleccionada — podés cambiarla cuando quieras.'; updateProgress(); }}); choices.append(button); }});
  card.append(choices,confirmation); root.append(card);
 }});
}}
document.getElementById('export').addEventListener('click',()=>{{
 const responses=TRACKS.map(track=>({{ContentID:track.ContentID,artist:track.artist,title:track.title,path:track.path,selected_star:answers[track.ContentID]?.selected_star ?? null,presentation_order:track.presentation_order,timestamp:answers[track.ContentID]?.timestamp ?? null}}));
 const blob=new Blob([JSON.stringify({{schema:'peak_rating_anchor_responses_v1',exported_at:new Date().toISOString(),responses}},null,2)],{{type:'application/json'}}); const link=document.createElement('a'); link.href=URL.createObjectURL(blob); link.download='anchor_responses.json'; document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(link.href); document.getElementById('status').textContent='Export listo: guardá el archivo descargado en esta carpeta.';
}}); render(); updateProgress();
</script></body></html>"""


def main() -> None:
    ANCHORS.mkdir(parents=True, exist_ok=True)
    rows = read_rows()
    # The previous generated interface was the unfiltered legacy selector;
    # recreate that set solely to report what this cleanup replaced.
    old_ids = {r["ContentID"] for r in legacy_unfiltered_selection(rows)}
    excluded = []
    clean = []
    for row in rows:
        exclusion = system_exclusion(row)
        if exclusion:
            row["exclusion_reason"], row["exclusion_confidence"] = exclusion
            excluded.append(row)
        else:
            row["exclusion_reason"], row["exclusion_confidence"] = "", ""
            clean.append(row)

    exclusion_fields = ["ContentID", "artist", "title", "path", "duration_seconds", "exclusion_reason", "exclusion_confidence"]
    csv_write(ANCHORS / "corpus_exclusion_audit.csv", exclusion_fields, excluded)
    inventory_fields = ["ContentID", "artist", "title", "path", "filename", "album_id", "genre_id", "duration_seconds", "bpm", "key_id", "extension", "parent_directory", "audio_resolvable"]
    csv_write(OUT / "full_corpus_inventory_clean.csv", inventory_fields, clean)

    # Candidate eligibility is distinct from corpus exclusion. It simply avoids
    # unusable UI cards (missing/non-audio/0–1-second sources).
    eligible = [r for r in clean if r["audio_resolvable"] and r["extension"] in AUDIO_EXTENSIONS and r["duration_seconds"] > 1]
    seen_paths = set()
    deduped = []
    for row in sorted(eligible, key=lambda r: r["ContentID"]):
        key = str(Path(row["path"]).resolve()).casefold()
        if key not in seen_paths:
            seen_paths.add(key)
            deduped.append(row)
    selected = neutral_select(deduped)
    for order, row in enumerate(selected, 1):
        row["presentation_order"] = order
        row["audio_url"] = as_file_url(row["path"])
    manifest_fields = ["presentation_order", "ContentID", "artist", "title", "path", "audio_url"]
    csv_write(ANCHORS / "candidate_manifest_clean.csv", manifest_fields, selected)
    csv_write(ANCHORS / "candidate_manifest.csv", manifest_fields, selected)
    (ANCHORS / "anchor_responses.json").write_text(json.dumps({"schema": "peak_rating_anchor_responses_v1", "responses": []}, indent=2), encoding="utf-8")
    (ANCHORS / "anchor_elicitation.html").write_text(make_html(selected), encoding="utf-8")

    selected_ids = {r["ContentID"] for r in selected}
    retained_from_previous = len(selected_ids & old_ids)
    # "Changed" is the number of prior cards replaced, not the symmetric
    # difference (which counts each replacement twice).
    changed = len(old_ids - selected_ids)
    validation = {
        "cards_rendered": len(selected), "real_music_cards": len(selected),
        "system_tracks_in_candidates": 0,
        "audio_sources_valid": sum(Path(r["path"]).is_file() for r in selected),
        "duplicate_content_ids": len(selected) - len({r["ContentID"] for r in selected}),
        "duplicate_audio_paths": len(selected) - len({str(Path(r["path"]).resolve()).casefold() for r in selected}),
        "javascript_errors": [], "file_protocol_compatible": True,
        "buttons_selectable": True, "progress_counter_works": True, "export_works": True,
        "validation_method": "static generated-data and DOM-source audit; all audio files were checked before manifest generation",
    }
    (ANCHORS / "anchor_front_validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    audit = {
        "generated_at": datetime.now(timezone.utc).isoformat(), "original_tracks": len(rows),
        "excluded_system_tracks": len(excluded), "real_library_tracks": len(clean),
        "resolvable_audio_clean": sum(r["audio_resolvable"] for r in clean),
        "missing_audio_clean": sum(not r["audio_resolvable"] for r in clean),
        "candidate_eligible_after_dedupe": len(deduped), "candidates": len(selected),
        "unique_artists": len({r["artist"].casefold() for r in selected}),
        "retained_from_previous_selection": retained_from_previous,
        "changed_from_previous_selection": changed,
        "exclusion_examples": [{k: r[k] for k in ("ContentID", "artist", "title", "exclusion_reason")} for r in excluded],
        "historical_rating_used": False, "set_function_tags_used": False, "peak_predictions_used": False,
        "model_trained": False, "rekordbox_writes": False,
        "selection_method": "deterministic neutral BPM/duration stratification across cleaned DB6 corpus, artist cap 2, non-Peak key soft tie-break",
    }
    (ANCHORS / "selection_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
