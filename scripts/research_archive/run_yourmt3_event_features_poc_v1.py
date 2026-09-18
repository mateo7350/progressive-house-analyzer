"""Research-only YourMT3 master-vs-existing-stem event-feature POC.

Uses the official YourMT3 preprocessing and inference path.  The only runtime
adaptation is batch size 1, to fit the already-audited 8 GB RTX target.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "experiments" / "yourmt3_poc" / "source"
OUTPUT = ROOT / "output" / "yourmt3_event_features_poc_v1"
CHECKPOINT = ROOT / "experiments" / "yourmt3_poc" / "checkpoint" / "logs" / "2024" / "mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops" / "checkpoints" / "last.ckpt"
EXPECTED_SHA = "ae38e415c79efd5592dcb9b658cdb99ddb11d4c4e1eaa364cab04a052473fc25"

# Frozen beforehand from already documented project intervals. "Other" is the
# best existing broad non-bass/non-drums/vocal htdemucs_ft residual, not a PAD stem.
FRAGMENTS = [
    {
        "id": "deadly", "track": "Deadly Valentine", "start": 74.462, "end": 94.462,
        "master": ROOT / "output" / "unified_layer_map" / "audio" / "deadly_valentine.wav",
        "master_offset": 57.576848072562356,
        "stem": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Layton Giordani & Bart Skils - Deadly Valentine_(Other)_htdemucs_ft.wav",
    },
    {
        "id": "neuro", "track": "Neurotransmitter", "start": 156.59506692460863, "end": 172.2048388857588,
        "master": ROOT / "output" / "unified_layer_map" / "audio" / "neurotransmitter.wav",
        "master_offset": 123.37553287981859,
        "stem": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Ruben Karapetyan - Neurotransmitter (Extended Mix)_(Other)_htdemucs_ft.wav",
    },
    {
        "id": "lane8", "track": "Lane 8 / A Little While", "start": 153.669, "end": 173.669,
        "master": ROOT / "output" / "unified_layer_map" / "audio" / "lane8.wav",
        "master_offset": 74.86823129251701,
        "stem": ROOT / "output" / "rhythmic_layers_bakeoff1" / "stems" / "lane8" / "lane_8_jyll_stay_still_a_little_while_(Other)_htdemucs_ft.flac",
    },
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def crop(source: Path, start: float, end: float, output: Path) -> None:
    info = sf.info(source)
    start_frame = round(start * info.samplerate)
    frames = round((end - start) * info.samplerate)
    audio, sr = sf.read(source, start=start_frame, frames=frames, always_2d=True)
    if len(audio) != frames:
        raise RuntimeError(f"Short crop from {source}: {len(audio)} != {frames}")
    sf.write(output, audio, sr, subtype="PCM_16")


def family(program: int, is_drum: bool) -> str:
    if is_drum or program == 128:
        return "Drums"
    if 0 <= program <= 7 or 16 <= program <= 23:
        return "Piano/Keys"
    if 24 <= program <= 31:
        return "Guitar"
    if 32 <= program <= 39:
        return "Bass"
    if 40 <= program <= 55:
        return "Strings"
    if 80 <= program <= 87:
        return "Synth Lead"
    if 88 <= program <= 95:
        return "Synth Pad"
    if program in (100, 101):
        return "Singing"
    return "Other"


def summarize(events: list[dict], duration: float) -> dict:
    n = len(events)
    durs = np.array([e["duration"] for e in events], dtype=float)
    pitches = np.array([e["pitch"] for e in events], dtype=float)
    onsets = np.array(sorted(set(e["onset"] for e in events)), dtype=float)
    intervals = np.diff(onsets)
    # Weighted polyphony over change points, including inferred drum events.
    change = []
    for e in events:
        change.append((e["onset"], 1))
        change.append((e["offset"], -1))
    change.sort(key=lambda x: (x[0], -x[1]))
    active, weighted, previous, maximum = 0, 0.0, 0.0, 0
    for at, delta in change:
        if at > previous:
            weighted += active * (at - previous)
            previous = at
        active += delta
        maximum = max(maximum, active)
    onset_counts = Counter(e["onset"] for e in events)
    simultaneous = sum(count for count in onset_counts.values() if count > 1)
    pitch_counts = Counter(e["pitch"] for e in events)
    repeated = sum(count - 1 for count in pitch_counts.values())
    return {
        "total_note_events": n,
        "events_per_second": n / duration if duration else 0.0,
        "median_note_duration": float(np.median(durs)) if n else 0.0,
        "mean_note_duration": float(np.mean(durs)) if n else 0.0,
        "short_note_ratio": float(np.mean(durs < 0.25)) if n else 0.0,
        "sustained_note_ratio": float(np.mean(durs > 1.0)) if n else 0.0,
        "pitch_range": int(np.max(pitches) - np.min(pitches)) if n else 0,
        "unique_pitch_count": len(pitch_counts),
        "mean_polyphony": weighted / duration if duration else 0.0,
        "max_polyphony": maximum,
        "onset_interval_median": float(np.median(intervals)) if len(intervals) else 0.0,
        "onset_interval_CV": float(np.std(intervals) / np.mean(intervals)) if len(intervals) and np.mean(intervals) else 0.0,
        "repeated_pitch_ratio": repeated / n if n else 0.0,
        "simultaneous_onset_ratio": simultaneous / n if n else 0.0,
    }


def parse_midi(path: Path) -> list[dict]:
    from utils.midi import midi2note
    notes, _ = midi2note(path, binary_velocity=False, ch_9_as_drum=True, quantize=True)
    return [
        {
            "program": int(note.program), "pitch": int(note.pitch), "onset": float(note.onset),
            "offset": float(note.offset), "duration": float(note.offset - note.onset),
            "velocity": int(note.velocity), "is_drum": bool(note.is_drum),
        }
        for note in notes
    ]


def transcribe_batch_one(model, audio_path: Path, name: str) -> Path:
    """Official model_helper.transcribe logic, retaining its preprocessing/postprocessing."""
    import torchaudio
    from collections import Counter as C
    from utils.audio import slice_padded_array
    from utils.note2event import mix_notes
    from utils.event2note import merge_zipped_note_events_and_ties_to_notes
    from utils.utils import write_model_output_as_midi

    audio, sr = torchaudio.load(uri=str(audio_path))
    audio = torch.mean(audio, dim=0).unsqueeze(0)
    audio = torchaudio.functional.resample(audio, sr, model.audio_cfg["sample_rate"])
    segments = slice_padded_array(audio, model.audio_cfg["input_frames"], model.audio_cfg["input_frames"])
    segments = torch.from_numpy(segments.astype("float32")).to("cuda").unsqueeze(1)
    # Official inference method; batch size only is constrained by the 8 GB target.
    pred_token_arr, _ = model.inference_file(bsz=1, audio_segments=segments)
    starts = [model.audio_cfg["input_frames"] * i / model.audio_cfg["sample_rate"] for i in range(segments.shape[0])]
    predicted, errors = [], C()
    for channel in range(model.task_manager.num_decoding_channels):
        channel_tokens = [arr[:, channel, :] for arr in pred_token_arr]
        zipped, _, channel_errors = model.task_manager.detokenize_list_batches(channel_tokens, starts, return_events=True)
        notes, note_errors = merge_zipped_note_events_and_ties_to_notes(zipped)
        predicted.append(notes)
        errors.update(channel_errors)
        errors.update(note_errors)
    notes = mix_notes(predicted)
    write_model_output_as_midi(notes, "./", name, model.midi_output_inverse_vocab)
    del segments
    torch.cuda.empty_cache()
    return Path("model_output") / f"{name}.mid"


def render_pianoroll(events: list[dict], duration: float) -> str:
    if not events:
        return '<div class="empty">No events</div>'
    low, high = min(e["pitch"] for e in events), max(e["pitch"] for e in events)
    scale = max(1, high - low + 1)
    bars = []
    for e in events:
        x = 100 * e["onset"] / duration
        width = max(0.35, 100 * e["duration"] / duration)
        y = 100 * (high - e["pitch"]) / scale
        color = "#f49342" if e["is_drum"] else "#58c7b8"
        bars.append(f'<i title="p{e["pitch"]} {e["onset"]:.2f}-{e["offset"]:.2f}" style="left:{x:.3f}%;width:{width:.3f}%;top:{y:.3f}%;background:{color}"></i>')
    return '<div class="roll">' + ''.join(bars) + '</div>'


def make_audit(rows: list[dict], all_events: dict) -> None:
    cards = []
    for row in rows:
        key = (row["track_id"], row["source"])
        events = all_events[key]
        feature_html = ''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k, v in row.items() if k not in {"track_id", "track", "source", "interval_start", "interval_end", "duration_s"})
        audio = f'inputs/{row["track_id"]}_{row["source"].lower()}.wav'
        cards.append(f'''<section class="card"><h2>{row["track"]} — {row["source"]}</h2><p>{row["interval_start"]:.3f}–{row["interval_end"]:.3f} s</p><audio controls preload="metadata" src="{audio}"></audio>{render_pianoroll(events, row["duration_s"])}<table>{feature_html}</table></section>''')
    (OUTPUT / "audit.html").write_text(f'''<!doctype html><meta charset="utf-8"><title>YourMT3 event POC audit</title><style>body{{font:15px system-ui;background:#101316;color:#e8eded;margin:24px}}h1{{margin-bottom:4px}}.grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}}.card{{background:#1b2124;border:1px solid #354247;border-radius:8px;padding:14px}}h2{{font-size:17px;margin:0}}audio{{width:100%;margin:8px 0}}.roll{{height:130px;position:relative;background:#0b1012;border:1px solid #405057;margin:8px 0}}.roll i{{height:4px;position:absolute;border-radius:2px}}table{{border-collapse:collapse;width:100%;font-size:12px}}td{{padding:2px 5px;border-bottom:1px solid #313d41}}button{{padding:8px;margin-right:8px}}@media(max-width:850px){{.grid{{grid-template-columns:1fr}}}}</style><h1>YourMT3+ master vs existing stem — research audit</h1><p>Question only: do STEM events sound/appear cleaner and more stable than MASTER events? This is not functional-role ground truth.</p><p><button onclick="save('yes')">SÍ</button><button onclick="save('no')">NO</button><button onclick="save('unsure')">NO ESTOY SEGURO</button> <span id="answer"></span></p><p><button onclick="download()">Export JSON</button></p><div class="grid">{''.join(cards)}</div><script>const k='yourmt3_event_poc_human_sanity';function save(x){{localStorage.setItem(k,x);document.querySelector('#answer').textContent='Guardado: '+x}}document.querySelector('#answer').textContent=localStorage.getItem(k)||'';function download(){{const b=new Blob([JSON.stringify({{answer:localStorage.getItem(k)}},null,2)],{{type:'application/json'}});const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='yourmt3_human_sanity.json';a.click()}}</script>''', encoding="utf-8")


def main() -> None:
    started = time.perf_counter()
    if sha256(CHECKPOINT) != EXPECTED_SHA:
        raise RuntimeError("Official checkpoint SHA256 mismatch")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    inputs = OUTPUT / "inputs"; inputs.mkdir(exist_ok=True)
    # Place a no-copy hardlink where the unmodified official loader expects it.
    expected = SOURCE / "amt" / "logs" / "2024" / "mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops" / "checkpoints" / "last.ckpt"
    expected.parent.mkdir(parents=True, exist_ok=True)
    if not expected.exists(): os.link(CHECKPOINT, expected)
    for item in FRAGMENTS:
        crop(item["master"], item["start"] - item["master_offset"], item["end"] - item["master_offset"], inputs / f'{item["id"]}_master.wav')
        crop(item["stem"], item["start"], item["end"], inputs / f'{item["id"]}_stem.wav')
    sys.path[:0] = [str(SOURCE), str(SOURCE / "amt" / "src")]
    os.chdir(SOURCE)
    from model_helper import load_model_checkpoint
    args = ["mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops@last.ckpt", "-p", "2024", "-tk", "mc13_full_plus_256", "-dec", "multi-t5", "-nl", "26", "-enc", "perceiver-tf", "-sqr", "1", "-ff", "moe", "-wf", "4", "-nmoe", "8", "-kmoe", "2", "-act", "silu", "-epe", "rope", "-rp", "1", "-ac", "spec", "-hop", "300", "-atc", "1", "-pr", "16"]
    model = load_model_checkpoint(args=args, device="cpu").to("cuda")
    os.chdir(OUTPUT)
    rows, notes_rows, dist_rows, event_map = [], [], [], {}
    peak = 0
    for item in FRAGMENTS:
        for source in ("MASTER", "STEM"):
            path = inputs / f'{item["id"]}_{source.lower()}.wav'
            torch.cuda.reset_peak_memory_stats()
            midi = transcribe_batch_one(model, path, f'{item["id"]}_{source.lower()}')
            peak = max(peak, torch.cuda.max_memory_allocated())
            events = parse_midi(midi); event_map[(item["id"], source)] = events
            dur = item["end"] - item["start"]
            stats = summarize(events, dur)
            rows.append({"track_id":item["id"], "track":item["track"], "source":source, "interval_start":item["start"], "interval_end":item["end"], "duration_s":dur, **stats})
            for e in events:
                notes_rows.append({"track_id":item["id"], "track":item["track"], "source":source, "instrument_program":e["program"], "instrument_family":family(e["program"],e["is_drum"]), "pitch":e["pitch"], "onset":e["onset"], "offset":e["offset"], "duration":e["duration"], "velocity":e["velocity"], "confidence":"", "is_drum":e["is_drum"]})
            counts = Counter(family(e["program"],e["is_drum"]) for e in events)
            for fam in ["Synth Lead","Synth Pad","Piano/Keys","Strings","Bass","Guitar","Singing","Drums","Other"]:
                dist_rows.append({"track_id":item["id"], "track":item["track"], "source":source, "instrument_family":fam, "event_count":counts[fam], "event_ratio":counts[fam]/len(events) if events else 0.0})
    def write_csv(name, data):
        with (OUTPUT / name).open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=list(data[0]) if data else []); writer.writeheader(); writer.writerows(data)
    write_csv("features.csv", rows); write_csv("note_events.csv", notes_rows); write_csv("instrument_distribution.csv", dist_rows)
    info = {"checkpoint":str(CHECKPOINT),"sha256":EXPECTED_SHA,"python":sys.version.split()[0],"torch":torch.__version__,"cuda":torch.version.cuda,"device":torch.cuda.get_device_name(0),"peak_allocated_gib":round(peak/1024**3,3),"inference_seconds":round(time.perf_counter()-started,2),"stems":{x["id"]:str(x["stem"]) for x in FRAGMENTS},"intervals":[{k:x[k] for k in ("id","track","start","end")} for x in FRAGMENTS]}
    (OUTPUT/"runtime.json").write_text(json.dumps(info,indent=2),encoding="utf-8")
    (OUTPUT/"report.md").write_text("# YourMT3+ STEM vs MASTER event features POC V1\n\nResearch-only event evidence; no functional role labels or detector changes.\n\n- Checkpoint verified against official SHA256.\n- Official preprocessing/post-processing and decoding used; batch size 1 only for the 8 GB GPU.\n- Each STEM is htdemucs_ft `Other`, the best existing broad residual—not an isolated PAD/harmonic stem.\n- `features.csv`, `note_events.csv`, and `instrument_distribution.csv` contain the frozen definitions/results.\n- GM Synth Pad/Lead values are predicted instrument families only, not musical roles.\n",encoding="utf-8")
    make_audit(rows,event_map)
    print(json.dumps(info))

if __name__ == "__main__": main()
