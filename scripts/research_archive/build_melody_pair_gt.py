"""Build the isolated Melody Pair Compatibility human audit.

Uses contaminated development MASTER audio and frozen LF Clock V1 -> Anchor V2
lattices.  It creates listening stimuli only: no melody features or scores.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import math
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm as pyln
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "melody_pair_gt"
CLIPS = OUT / "clips"
MIXES = OUT / "mixes"
TARGET_SR = 44_100
TARGET_LUFS = -18.0
MIX_COMPONENT_GAIN = 0.5  # -6.0206 dB per source; equal gain, no ducking.

TRACKS = {
    "quantum": {
        "name": "Maze 28 - Quantum Touch.mp3",
        "source": "audio/audios4/Maze 28 - Quantum Touch.mp3",
        "lattice": "output/layer_vocal_exp1/lattices/Maze 28 - Quantum Touch.json",
        "key": "Eb Major",
        "camelot": "5B",
        "key_source": "Beatport track 18972450",
        "key_url": "https://www.beatport.com/track/quantum-touch/18972450",
    },
    "lane8": {
        "name": "Lane 8, Jyll - Stay Still, A Little While.mp3",
        "source": "audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3",
        "lattice": "output/layer_vocal_exp1/lattices/lane_8__jyll___stay_still__a_little_while.json",
        "key": "F Major",
        "camelot": "7B",
        "key_source": "Beatport track 22819921",
        "key_url": "https://www.beatport.com/track/stay-still-a-little-while/22819921",
    },
    "dixie": {
        "name": "Will DeKeizer - Dixieland.mp3",
        "source": "audio/audios4/Will DeKeizer - Dixieland.mp3",
        "lattice": "output/layer_vocal_exp1/lattices/Will DeKeizer - Dixieland.json",
        "key": "F Major",
        "camelot": "7B",
        "key_source": "Beatport artist track listing",
        "key_url": "https://www.beatport.com/artist/will-dekeizer/574943/tracks?page=1&preorders=true",
    },
    "mos": {
        "name": "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).wav",
        "source": "audio/audios4/M.O.S. & Michael Simon - Without You (Quivver Extended Remix).wav",
        "lattice": "output/layer_vocal_exp1/lattices/M.O.S. & Michael Simon - Without You (Quivver Extended Remix).json",
        "key": "F# Minor",
        "camelot": "11A",
        "key_source": "Traxsource track 13906865",
        "key_url": "https://www.traxsource.com/track/13906865/without-you-quivver-extended-remix",
    },
    "yashar": {
        "name": "Yashar - One Step Closer.wav",
        "source": "audio/audios4/Yashar - One Step Closer.wav",
        "lattice": "output/layer_vocal_exp1/lattices/Yashar - One Step Closer.json",
        "key": "B Minor",
        "camelot": "10A",
        "key_source": "Beatport track 20507578",
        "key_url": "https://www.beatport.com/track/one-step-closer/20507578",
    },
}

# Fractions align broad arrangement position without claiming phrase GT. Buckets
# are sampling intentions only and are never shown as human ground truth.
PAIR_SPECS = [
    ("P01", "PROTAGONIST_PROTAGONIST_CANDIDATE", "quantum", 0.32, "lane8", 0.32, -2.0),
    ("P02", "PROTAGONIST_PROTAGONIST_CANDIDATE", "quantum", 0.36, "dixie", 0.36, -2.0),
    ("P03", "PROTAGONIST_PROTAGONIST_CANDIDATE", "lane8", 0.68, "dixie", 0.68, 0.0),
    ("P04", "PROTAGONIST_SOFT_CANDIDATE", "quantum", 0.30, "lane8", 0.30, -2.0),
    ("P05", "PROTAGONIST_SOFT_CANDIDATE", "quantum", 0.40, "dixie", 0.40, -2.0),
    ("P06", "PROTAGONIST_SOFT_CANDIDATE", "lane8", 0.55, "dixie", 0.55, 0.0),
    ("P07", "SOFT_SOFT_CANDIDATE", "lane8", 0.05, "dixie", 0.05, 0.0),
    ("P08", "SOFT_SOFT_CANDIDATE", "lane8", 0.53, "dixie", 0.53, 0.0),
    ("P09", "DIFFICULT_CONTEXTUAL_CANDIDATE", "mos", 0.45, "yashar", 0.45, 0.0),
    ("P10", "DIFFICULT_CONTEXTUAL_CANDIDATE", "mos", 0.70, "yashar", 0.70, 0.0),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_track(track_id: str) -> dict:
    item = dict(TRACKS[track_id])
    source = ROOT / item["source"]
    lattice_path = ROOT / item["lattice"]
    if not source.is_file() or not lattice_path.is_file():
        raise FileNotFoundError(f"Missing source/lattice for {track_id}")
    lattice = json.loads(lattice_path.read_text(encoding="utf-8"))
    with sf.SoundFile(source) as audio:
        item["duration"] = len(audio) / audio.samplerate
    item["bpm"] = float(lattice["bpm"])
    item["period_seconds"] = float(lattice["period_seconds"])
    item["beat_times"] = np.asarray(lattice["beat_times"], dtype=float)
    item["source_sha256"] = sha256(source)
    return item


def choose_window(track: dict, fraction: float) -> dict:
    beats = track["beat_times"]
    target = fraction * track["duration"]
    max_start = len(beats) - 33
    if max_start < 0:
        raise ValueError(f"Not enough beats in {track['name']}")
    valid_indices = np.arange(0, max_start + 1, 32, dtype=int)
    index = int(valid_indices[np.argmin(np.abs(beats[valid_indices] - target))])
    # Preserve the global lattice and use one common provisional 32-beat phase.
    start = float(beats[index])
    end = float(beats[index + 32])
    return {
        "beat_index": index,
        "start": start,
        "end": end,
        "duration": end - start,
        "fraction": fraction,
    }


def read_window(track: dict, window: dict) -> np.ndarray:
    source = ROOT / track["source"]
    with sf.SoundFile(source) as audio:
        start_frame = round(window["start"] * audio.samplerate)
        end_frame = round(window["end"] * audio.samplerate)
        audio.seek(start_frame)
        samples = audio.read(end_frame - start_frame, dtype="float32", always_2d=True)
        sr = audio.samplerate
    if sr != TARGET_SR:
        samples = np.stack(
            [librosa.resample(samples[:, channel], orig_sr=sr, target_sr=TARGET_SR)
             for channel in range(samples.shape[1])],
            axis=1,
        )
    if samples.shape[1] == 1:
        samples = np.repeat(samples, 2, axis=1)
    elif samples.shape[1] > 2:
        samples = samples[:, :2]
    return samples.astype(np.float32, copy=False)


def pitch_shift_stereo(samples: np.ndarray, semitones: float) -> np.ndarray:
    if semitones == 0:
        return samples
    return np.stack(
        [librosa.effects.pitch_shift(samples[:, c], sr=TARGET_SR, n_steps=semitones)
         for c in range(samples.shape[1])],
        axis=1,
    ).astype(np.float32)


def stretch_to_length(samples: np.ndarray, target_frames: int) -> tuple[np.ndarray, float]:
    rate = samples.shape[0] / target_frames
    if abs(rate - 1.0) < 1e-8:
        stretched = samples
    else:
        stretched = np.stack(
            [librosa.effects.time_stretch(samples[:, c], rate=rate)
             for c in range(samples.shape[1])],
            axis=1,
        )
    if stretched.shape[0] < target_frames:
        stretched = np.pad(stretched, ((0, target_frames - stretched.shape[0]), (0, 0)))
    return stretched[:target_frames].astype(np.float32), float(rate)


def integrated_loudness(samples: np.ndarray) -> float:
    meter = pyln.Meter(TARGET_SR)
    return float(meter.integrated_loudness(samples))


def loudness_match(samples: np.ndarray) -> tuple[np.ndarray, float, float, float]:
    before = integrated_loudness(samples)
    gain_db = TARGET_LUFS - before
    matched = samples * (10.0 ** (gain_db / 20.0))
    after = integrated_loudness(matched)
    return matched.astype(np.float32), before, after, gain_db


def save_wav(path: Path, samples: np.ndarray) -> dict:
    peak = float(np.max(np.abs(samples)))
    if not math.isfinite(peak) or peak >= 1.0:
        raise ValueError(f"Clipping/non-finite audio before write: {path} peak={peak}")
    sf.write(path, samples, TARGET_SR, subtype="PCM_16")
    written, sr = sf.read(path, dtype="float32", always_2d=True)
    written_peak = float(np.max(np.abs(written)))
    if written_peak >= 1.0:
        raise ValueError(f"Clipping after write: {path} peak={written_peak}")
    return {
        "path": path.relative_to(OUT).as_posix(),
        "duration": len(written) / sr,
        "peak": written_peak,
        "sha256": sha256(path),
    }


def build_pair(spec: tuple, tracks: dict[str, dict]) -> dict:
    pair_id, bucket, a_id, a_fraction, b_id, b_fraction, b_pitch = spec
    a_track, b_track = tracks[a_id], tracks[b_id]
    a_window = choose_window(a_track, a_fraction)
    b_window = choose_window(b_track, b_fraction)
    a_raw = read_window(a_track, a_window)
    b_raw = pitch_shift_stereo(read_window(b_track, b_window), b_pitch)
    b_aligned, stretch_rate = stretch_to_length(b_raw, len(a_raw))
    if abs(stretch_rate - 1.0) > 0.06:
        raise ValueError(f"Stretch gate failed for {pair_id}: {stretch_rate}")

    a_match, a_lufs_before, a_lufs_after, a_gain = loudness_match(a_raw)
    b_match, b_lufs_before, b_lufs_after, b_gain = loudness_match(b_aligned)
    if abs(a_lufs_after - b_lufs_after) > 1.0:
        raise ValueError(f"Loudness residual gate failed for {pair_id}")

    mix = (a_match + b_match) * MIX_COMPONENT_GAIN
    mix_safety_db = 0.0
    mix_peak = float(np.max(np.abs(mix)))
    if mix_peak >= 0.98:
        mix_safety_db = 20.0 * math.log10(0.97 / mix_peak)
        mix *= 10.0 ** (mix_safety_db / 20.0)

    clip_a = save_wav(CLIPS / f"{pair_id}_A.wav", a_match)
    clip_b = save_wav(CLIPS / f"{pair_id}_B.wav", b_match)
    mix_info = save_wav(MIXES / f"{pair_id}_MIX.wav", mix)
    key_relation = (
        "B transposed -2 semitones: F Major -> Eb Major; exact key match"
        if b_pitch == -2.0
        else ("same key" if a_track["key"] == b_track["key"] else "adjacent Camelot")
    )
    return {
        "pair_id": pair_id,
        "selection_bucket": bucket,
        "track_a": a_track["name"],
        "source_a": a_track["source"],
        "source_sha256_a": a_track["source_sha256"],
        "start_a": a_window["start"],
        "end_a": a_window["end"],
        "start_beat_a": a_window["beat_index"],
        "track_b": b_track["name"],
        "source_b": b_track["source"],
        "source_sha256_b": b_track["source_sha256"],
        "start_b": b_window["start"],
        "end_b": b_window["end"],
        "start_beat_b": b_window["beat_index"],
        "beats": 32,
        "bpm_a": a_track["bpm"],
        "bpm_b": b_track["bpm"],
        "stretch_rate_b": stretch_rate,
        "stretch_method": "librosa phase vocoder; pitch-preserving",
        "pitch_shift_b_semitones": b_pitch,
        "key_a": a_track["key"],
        "camelot_a": a_track["camelot"],
        "key_b_original": b_track["key"],
        "camelot_b_original": b_track["camelot"],
        "key_relation_after_transform": key_relation,
        "key_source_a": a_track["key_source"],
        "key_url_a": a_track["key_url"],
        "key_source_b": b_track["key_source"],
        "key_url_b": b_track["key_url"],
        "lufs_a_before": a_lufs_before,
        "lufs_b_before": b_lufs_before,
        "gain_a_db": a_gain,
        "gain_b_db": b_gain,
        "lufs_a_after": a_lufs_after,
        "lufs_b_after": b_lufs_after,
        "mix_component_gain_db": 20.0 * math.log10(MIX_COMPONENT_GAIN),
        "mix_safety_gain_db": mix_safety_db,
        "structural_alignment": "same normalized arrangement position; both starts at beat_index mod 32 = 0 on frozen lattices",
        "technical_status": "PREPARED_FOR_HUMAN_PREFLIGHT",
        "clip_a": clip_a,
        "clip_b": clip_b,
        "mix": mix_info,
    }


def write_pairs_csv(pairs: list[dict]) -> None:
    fields = [
        "pair_id", "selection_bucket", "track_a", "start_a", "end_a", "start_beat_a",
        "track_b", "start_b", "end_b", "start_beat_b", "beats", "bpm_a", "bpm_b",
        "stretch_rate_b", "stretch_method", "pitch_shift_b_semitones", "key_a",
        "camelot_a", "key_b_original", "camelot_b_original", "key_relation_after_transform",
        "gain_a_db", "gain_b_db", "lufs_a_after", "lufs_b_after", "mix_component_gain_db",
        "mix_safety_gain_db", "structural_alignment", "technical_status", "clip_a", "clip_b", "mix",
    ]
    with (OUT / "pairs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        for pair in pairs:
            row = dict(pair)
            row["clip_a"] = pair["clip_a"]["path"]
            row["clip_b"] = pair["clip_b"]["path"]
            row["mix"] = pair["mix"]["path"]
            writer.writerow({key: row[key] for key in fields})


def write_html(pairs: list[dict]) -> None:
    payload = json.dumps(pairs, ensure_ascii=False).replace("</", "<\\/")
    labels = ("COMPATIBLE", "CONFLICT", "AMBIGUOUS", "INVALID_PAIR")
    dominance = ("A_DOMINATES", "B_DOMINATES", "NEITHER", "UNCLEAR")
    cards = []
    for pair in pairs:
        label_buttons = "".join(f'<button data-label="{x}">{x}</button>' for x in labels)
        dom_buttons = "".join(f'<button data-dominance="{x}">{x}</button>' for x in dominance)
        cards.append(f'''<section class="card" data-id="{pair['pair_id']}">
<h2>{pair['pair_id']}</h2>
<p class="question">¿Pueden coexistir estas dos melodías sin competir perceptualmente demasiado?</p>
<div class="technical"><b>A:</b> {html.escape(pair['track_a'])} · {pair['start_a']:.3f}–{pair['end_a']:.3f}s · {pair['bpm_a']:.3f} BPM · {pair['key_a']} ({pair['camelot_a']})<br>
<b>B:</b> {html.escape(pair['track_b'])} · {pair['start_b']:.3f}–{pair['end_b']:.3f}s · {pair['bpm_b']:.3f} BPM · {pair['key_b_original']} ({pair['camelot_b_original']})<br>
Stretch B: {pair['stretch_rate_b']:.6f} · pitch B: {pair['pitch_shift_b_semitones']:+.1f} st · {html.escape(pair['key_relation_after_transform'])}<br>
Gain A/B: {pair['gain_a_db']:+.2f}/{pair['gain_b_db']:+.2f} dB · mix safety: {pair['mix_safety_gain_db']:+.2f} dB</div>
<div class="transport" style="margin:15px 0;padding:14px;background:#10141c;border:1px solid #394458;border-radius:8px">
<div class="transport-row" style="display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:7px 0"><b>TRANSPORT:</b> <button type="button" data-transport="play">▶ PLAY</button> <span class="time" style="font-variant-numeric:tabular-nums;color:#cbd5e1">00:00.000 / --:--.---</span> <label class="loop-label" style="margin-left:auto"><input type="checkbox" data-loop checked> LOOP</label></div>
<div class="transport-row" style="display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:7px 0"><b>LISTEN:</b> <button type="button" data-mode="A" class="active">A</button><button type="button" data-mode="B">B</button><button type="button" data-mode="MIX">A+B</button></div>
<input class="seek" style="width:100%;accent-color:#9a67d1" data-seek type="range" min="0" max="1" step="0.001" value="0" aria-label="Shared pair timeline">
<audio hidden class="sync-audio" data-audio="A" preload="metadata" src="{pair['clip_a']['path']}"></audio><audio hidden class="sync-audio" data-audio="B" preload="metadata" src="{pair['clip_b']['path']}"></audio><audio hidden class="sync-audio" data-audio="MIX" preload="metadata" src="{pair['mix']['path']}"></audio>
</div>
<p><b>Label:</b> <span class="current-label">SIN ETIQUETAR</span></p><div class="actions">{label_buttons}</div>
<p><b>Dominance opcional:</b> <span class="current-dominance">SIN SELECCIÓN</span></p><div class="actions">{dom_buttons}</div>
<label>Notes<textarea rows="2"></textarea></label></section>''')
    template = '''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Melody Pair Compatibility audit</title><style>
body{margin:0;background:#0e1117;color:#edf1f7;font:15px system-ui}main{max-width:1050px;margin:auto;padding:22px}.card{background:#181d27;border:1px solid #343d4c;border-radius:10px;padding:18px;margin:18px 0}.question{font-size:17px;color:#fff}.technical{color:#b8c2d2;line-height:1.55}.players{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:15px 0}.players label{font-weight:700}.players audio{width:100%;display:block;margin-top:6px}.actions{display:flex;flex-wrap:wrap;gap:8px}button{padding:9px 11px;border:1px solid #566278;background:#252c39;color:#eef2f7;border-radius:7px;cursor:pointer}button.active{background:#69449a;border-color:#d9b5ff}.download{background:#315f4b}textarea{width:100%;box-sizing:border-box;margin-top:6px;background:#10141c;color:#eef2f7;border:1px solid #465168;border-radius:6px;padding:8px}.sticky{position:sticky;top:0;background:#0e1117;padding:10px 0;z-index:3}@media(max-width:760px){.players{grid-template-columns:1fr}}</style></head><body><main><h1>Melody Pair Compatibility — human audit</h1><p>Sólo MASTER development contaminado. Los buckets de selección no son GT. Si hay key clash, flam/drift, loudness desigual, artifacts de stretch o mismatch estructural, usar <b>INVALID_PAIR</b>, no CONFLICT.</p><div class="sticky"><b id="progress">0/10</b> <button class="download" id="download">Download reviewed CSV</button></div>__CARDS__</main><script>
if(typeof document==='undefined'){WScript.Quit(0)}
var D=__DATA__,K='melody-pair-compatibility-gt-v1',S={};try{S=JSON.parse(localStorage.getItem(K)||'{}')||{}}catch(e){S={}}function esc(v){return '"'+String(v==null?'':v).split('"').join('""')+'"'}function save(){try{localStorage.setItem(K,JSON.stringify(S))}catch(e){}var n=0;for(var k in S){if(S[k]&&S[k].human_label)n++}document.getElementById('progress').textContent='Reviewed '+n+'/'+D.length}function paint(c,id){var s=S[id]||{human_label:'',dominance:'',notes:''};c.querySelector('.current-label').textContent=s.human_label||'SIN ETIQUETAR';c.querySelector('.current-dominance').textContent=s.dominance||'SIN SELECCIÓN';var bs=c.querySelectorAll('button[data-label]');for(var i=0;i<bs.length;i++)bs[i].className=bs[i].getAttribute('data-label')===s.human_label?'active':'';bs=c.querySelectorAll('button[data-dominance]');for(i=0;i<bs.length;i++)bs[i].className=bs[i].getAttribute('data-dominance')===s.dominance?'active':'';c.querySelector('textarea').value=s.notes||''}var C=document.querySelectorAll('.card');for(var i=0;i<C.length;i++){(function(c){var id=c.getAttribute('data-id');if(!S[id])S[id]={human_label:'',dominance:'',notes:''};var bs=c.querySelectorAll('button[data-label]');for(var j=0;j<bs.length;j++)bs[j].onclick=function(){S[id].human_label=this.getAttribute('data-label');paint(c,id);save()};bs=c.querySelectorAll('button[data-dominance]');for(j=0;j<bs.length;j++)bs[j].onclick=function(){S[id].dominance=this.getAttribute('data-dominance');paint(c,id);save()};c.querySelector('textarea').oninput=function(){S[id].notes=this.value;save()};paint(c,id)})(C[i])}document.getElementById('download').onclick=function(){var r=['pair_id,track_a,start_a,track_b,start_b,human_label,dominance,notes'];for(var i=0;i<D.length;i++){var d=D[i],s=S[d.pair_id]||{};r.push([d.pair_id,d.track_a,d.start_a,d.track_b,d.start_b,s.human_label||'',s.dominance||'',s.notes||''].map(esc).join(','))}var a=document.createElement('a');a.href=URL.createObjectURL(new Blob([r.join(String.fromCharCode(10))],{type:'text/csv;charset=utf-8'}));a.download='melody_pairs_reviewed.csv';a.click();setTimeout(function(){URL.revokeObjectURL(a.href)},0)};save();window.__PAIR_AUDIT__={cards:C.length,audios:document.querySelectorAll('audio').length,labels:document.querySelectorAll('button[data-label]').length,dominance:document.querySelectorAll('button[data-dominance]').length,rows:D.length};
</script><script>
var SYNC_TOLERANCE_SECONDS=0.02,PAIR_TRANSPORTS=[];
function pairTime(v){if(!isFinite(v))return'--:--.---';var m=Math.floor(v/60),s=v-m*60;return('0'+m).slice(-2)+':'+('0'+s.toFixed(3)).slice(-6)}
function makePairTransport(card){
 var audios={},nodes=card.querySelectorAll('audio[data-audio]'),mode='A',playing=false,frame=0,loopGuard=false;
 var playButton=card.querySelector('button[data-transport]'),seek=card.querySelector('[data-seek]'),clock=card.querySelector('.time'),loop=card.querySelector('[data-loop]');
 for(var i=0;i<nodes.length;i++){audios[nodes[i].getAttribute('data-audio')]=nodes[i];nodes[i].muted=true;nodes[i].loop=false}
 function active(){return audios[mode]}
 function duration(){var d=active().duration;return isFinite(d)?d:0}
 function setAudible(){for(var key in audios)audios[key].muted=true;audios[mode].muted=false}
 function syncAll(t,force){for(var key in audios)if(force||Math.abs(audios[key].currentTime-t)>SYNC_TOLERANCE_SECONDS)audios[key].currentTime=t}
 function update(){
  var t=active().currentTime,d=duration();seek.max=d||1;seek.value=Math.min(t,d||1);clock.textContent=pairTime(t)+' / '+pairTime(d);
  if(playing&&d&&t>=d-0.025){if(loop.checked&&!loopGuard){loopGuard=true;syncAll(0,true);playAll();setTimeout(function(){loopGuard=false},60)}else if(!loop.checked)pauseAll()}
  if(playing){for(var key in audios)if(key!==mode&&Math.abs(audios[key].currentTime-t)>SYNC_TOLERANCE_SECONDS)audios[key].currentTime=t;frame=requestAnimationFrame(update)}
 }
 function playAll(){var t=active().currentTime;syncAll(t,true);setAudible();playing=true;playButton.textContent='❚❚ PAUSE';for(var key in audios){var promise=audios[key].play();if(promise&&promise['catch'])promise['catch'](function(){})}cancelAnimationFrame(frame);frame=requestAnimationFrame(update)}
 function pauseAll(){playing=false;playButton.textContent='▶ PLAY';cancelAnimationFrame(frame);for(var key in audios)audios[key].pause();update()}
 function setMode(next){var t=active().currentTime;for(var key in audios)audios[key].muted=true;mode=next;syncAll(t,true);setAudible();var buttons=card.querySelectorAll('button[data-mode]');for(var i=0;i<buttons.length;i++)buttons[i].className=buttons[i].getAttribute('data-mode')===mode?'active':'';update()}
 function setTime(t){var d=duration(),value=Math.max(0,Math.min(Number(t)||0,d||0));syncAll(value,true);update()}
 playButton.onclick=function(){playing?pauseAll():playAll()};var modes=card.querySelectorAll('button[data-mode]');for(i=0;i<modes.length;i++)modes[i].onclick=function(){setMode(this.getAttribute('data-mode'))};seek.oninput=function(){setTime(this.value)};for(i=0;i<nodes.length;i++)nodes[i].onloadedmetadata=update;setAudible();update();
 return{play:playAll,pause:pauseAll,setMode:setMode,seek:setTime,isSingleAudible:function(){var n=0;for(var key in audios)if(!audios[key].muted)n++;return n===1},positionSpread:function(){var low=Infinity,high=-Infinity;for(var key in audios){low=Math.min(low,audios[key].currentTime);high=Math.max(high,audios[key].currentTime)}return high-low}};
}
for(var pairIndex=0;pairIndex<C.length;pairIndex++)PAIR_TRANSPORTS.push(makePairTransport(C[pairIndex]));
window.__PAIR_TRANSPORTS__=PAIR_TRANSPORTS;window.__PAIR_AUDIT__.transports=PAIR_TRANSPORTS.length;window.__PAIR_AUDIT__.modeButtons=document.querySelectorAll('button[data-mode]').length;window.__PAIR_AUDIT__.seekBars=document.querySelectorAll('[data-seek]').length;window.__PAIR_AUDIT__.loopControls=document.querySelectorAll('[data-loop]').length;window.__PAIR_AUDIT__.syncToleranceSeconds=SYNC_TOLERANCE_SECONDS;
</script></body></html>'''.replace("__DATA__", payload).replace("__CARDS__", "".join(cards))
    (OUT / "audit.html").write_text(template, encoding="utf-8")


def write_readme(pairs: list[dict]) -> None:
    (OUT / "README.md").write_text(f"""# Melody Pair Compatibility human audit

Development-only audit with {len(pairs)} pairs and 30 MASTER-derived WAV files.
No melody feature, prominence score, compatibility score, classifier or fresh
holdout is involved.

## Controls

- Audit transport: one synchronized Play/Pause control per pair, instant A/B/A+B
  listening at the same position, a shared seek bar and loop enabled by default.
  A+B always plays the frozen generated MIX file; the browser never sums A+B.
- Window: exactly 32 beats on frozen `LF Clock V1 -> Anchor V2` lattices.
- Tempo: B time-stretched to A with librosa's pitch-preserving phase vocoder;
  every recorded rate is within ±6%.
- Key: published store metadata is recorded in `pairs.csv`. Lane 8/Dixieland are
  same-key F Major; M.O.S./Yashar are adjacent Camelot 11A/10A. For Quantum/F
  Major pairs, B is shifted -2 semitones to match Eb Major. Treat audible pitch
  artifacts as `INVALID_PAIR`.
- Loudness: each solo matched independently to {TARGET_LUFS:.1f} LUFS; A+B uses
  equal -6.02 dB component gains and only a documented safety attenuation when
  required. No limiter, ducking or EQ.
- Structure: paired windows use the same normalized arrangement position and
  start on frozen beats. Human audit remains the final gate; a bad structural
  match is `INVALID_PAIR`.

Run from repository root:

`python -m http.server 8765 --bind 127.0.0.1`

Open:

`http://localhost:8765/output/melody_pair_gt/audit.html`

Selections persist in browser localStorage. **Download reviewed CSV** exports all
10 pairs with label, optional dominance and notes.
""", encoding="utf-8")


def write_manifest(pairs: list[dict]) -> None:
    files = []
    for path in sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "freeze_manifest.json"):
        files.append({"path": path.relative_to(ROOT).as_posix(), "size": path.stat().st_size, "sha256": sha256(path)})
    manifest = {
        "status": "MELODY_PAIR_COMPATIBILITY_HUMAN_AUDIT_READY",
        "dataset": "DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT",
        "pair_count": len(pairs),
        "audio_count": len(pairs) * 3,
        "sampling_distribution": {
            name: sum(p["selection_bucket"] == name for p in pairs)
            for name in sorted({p["selection_bucket"] for p in pairs})
        },
        "features_computed": False,
        "scores_computed": False,
        "generator": {"path": "scripts/build_melody_pair_gt.py", "sha256": sha256(Path(__file__))},
        "validator": {
            "path": "scripts/validate_melody_pair_gt.py",
            "sha256": sha256(ROOT / "scripts" / "validate_melody_pair_gt.py"),
        },
        "files": files,
    }
    (OUT / "freeze_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ui-only",
        action="store_true",
        help="Regenerate only audit UI/docs/manifest from frozen technical_report.json",
    )
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    CLIPS.mkdir(parents=True, exist_ok=True)
    MIXES.mkdir(parents=True, exist_ok=True)
    if args.ui_only:
        pairs = json.loads((OUT / "technical_report.json").read_text(encoding="utf-8"))
        write_html(pairs)
        write_readme(pairs)
        write_manifest(pairs)
        print(json.dumps({
            "mode": "ui-only", "pairs": len(pairs), "audios_regenerated": 0,
            "output": str(OUT),
        }, indent=2))
        return
    tracks = {track_id: load_track(track_id) for track_id in TRACKS}
    pairs = [build_pair(spec, tracks) for spec in PAIR_SPECS]
    write_pairs_csv(pairs)
    write_html(pairs)
    write_readme(pairs)
    (OUT / "technical_report.json").write_text(json.dumps(pairs, indent=2), encoding="utf-8")
    write_manifest(pairs)
    print(json.dumps({"pairs": len(pairs), "audios": len(pairs) * 3, "output": str(OUT)}, indent=2))


if __name__ == "__main__":
    main()
