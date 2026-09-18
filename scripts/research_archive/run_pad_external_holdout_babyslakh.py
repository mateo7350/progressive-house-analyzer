"""Frozen, descriptive BabySlakh external PAD proxy holdout.

The selection is deliberately hard-coded from the metadata/MIDI-only audit made
before this program ran.  No output is used to revise that selection.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.stats import theilslopes

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "pad_external_holdout_babyslakh"
ARCHIVE = ROOT / "experiments" / "slakh" / "babyslakh_16k.zip"
MODEL_DIR = ROOT / "output" / "rhythmic_layers_bakeoff1" / "models"
SELECTION = (
    # First three pad-only, MIDI-eligible tracks in ascending ID order.
    {"id": "pad_track00008", "proxy": "EXTERNAL SYNTH_PAD PROXY", "track": "Track00008", "start": 7.2, "target": "Synth Pad", "opposite": "Synth Lead"},
    {"id": "pad_track00010", "proxy": "EXTERNAL SYNTH_PAD PROXY", "track": "Track00010", "start": 0.0, "target": "Synth Pad", "opposite": "Synth Lead"},
    {"id": "pad_track00017", "proxy": "EXTERNAL SYNTH_PAD PROXY", "track": "Track00017", "start": 0.0, "target": "Synth Pad", "opposite": "Synth Lead"},
    # All three lead tracks with a 10 s target-active/opposite-silent MIDI window.
    {"id": "lead_track00002", "proxy": "EXTERNAL SYNTH_LEAD PROXY", "track": "Track00002", "start": 0.0, "target": "Synth Lead", "opposite": "Synth Pad"},
    {"id": "lead_track00018", "proxy": "EXTERNAL SYNTH_LEAD PROXY", "track": "Track00018", "start": 4.0, "target": "Synth Lead", "opposite": "Synth Pad"},
    {"id": "lead_track00019", "proxy": "EXTERNAL SYNTH_LEAD PROXY", "track": "Track00019", "start": 130.3, "target": "Synth Lead", "opposite": "Synth Pad"},
)
FEATURES = (
    "harmonic_sustain_100ms", "harmonic_energy_dbfs",
    "harmonic_to_mixture_ratio", "chroma_persistence_500ms",
    "melody_probability", "kick_onset_strength", "hh_onset_strength",
    "vocal_probability", "spectral_flux_theil_slope_per_second",
    "log_rms_theil_slope_per_second",
)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cosine_lag(matrix: np.ndarray, lag: int) -> np.ndarray:
    out = np.full(matrix.shape[1], np.nan, dtype=np.float32)
    a, b = matrix[:, lag:], matrix[:, :-lag]
    out[lag:] = np.sum(a * b, axis=0) / (np.linalg.norm(a, axis=0) * np.linalg.norm(b, axis=0) + 1e-12)
    return out


def prepare() -> None:
    """Create six 10 s controlled mixtures, summing only original aligned stems."""
    import yaml
    OUT.mkdir(parents=True, exist_ok=True)
    rendered = []
    with zipfile.ZipFile(ARCHIVE) as z:
        available = set(z.namelist())
        for item0 in SELECTION:
            item = dict(item0, end=item0["start"] + 10.0)
            base = f"babyslakh_16k/{item['track']}"
            metadata = yaml.safe_load(z.read(f"{base}/metadata.yaml"))
            included, excluded, sources = [], [], []
            for stem_id, info in metadata["stems"].items():
                stem_path = f"{base}/stems/{stem_id}.wav"
                if stem_path not in available:
                    continue
                if info.get("inst_class") == item["opposite"]:
                    excluded.append({"stem": stem_id, "program": info.get("midi_program_name"), "class": info.get("inst_class")})
                    continue
                source = sf.SoundFile(io.BytesIO(z.read(stem_path)))
                sr = source.samplerate
                start_sample, count = round(item["start"] * sr), round(10 * sr)
                source.seek(start_sample)
                audio = source.read(count, dtype="float32", always_2d=True)
                source.close()
                if len(audio) != count:
                    raise RuntimeError(f"{item['track']} {stem_id}: insufficient source duration")
                sources.append(audio)
                included.append({"stem": stem_id, "program": info.get("midi_program_name"), "class": info.get("inst_class"), "is_drum": bool(info.get("is_drum"))})
            if not sources:
                raise RuntimeError(f"{item['track']}: no source stems")
            mixture = np.sum(np.stack(sources, axis=0), axis=0, dtype=np.float32)
            path = OUT / "mixtures" / f"{item['id']}.wav"
            path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(path, mixture, sr, subtype="FLOAT")
            target = [x for x in included if x["class"] == item["target"]]
            if not target:
                raise RuntimeError(f"{item['track']}: selected target stem missing")
            rendered.append({**item, "mixture": path.relative_to(ROOT).as_posix(), "mixture_sha256": sha(path),
                             "sample_rate": sr, "channels": int(mixture.shape[1]), "included_stems": included,
                             "excluded_opposite_stems": excluded, "target_stems": target})
    dump(OUT / "selection_manifest.json", {
        "status": "SELECTION_FROZEN_BEFORE_FEATURES",
        "dataset": "BabySlakh official subset, locally downloaded archive only",
        "archive": ARCHIVE.relative_to(ROOT).as_posix(), "archive_sha256": sha(ARCHIVE),
        "license": "CC BY 4.0", "audio": "16 kHz mono WAV source stems",
        "criterion": "From the prior complete metadata/MIDI audit: for each class, choose an existing 10 s window on a 0.1 s grid with at least one target-class MIDI note active and zero opposite-class MIDI activity over the full window. PAD uses the first three eligible pad-only track IDs in ascending order; LEAD uses all three eligible lead track IDs. No feature/audio-listening result can alter this manifest.",
        "mixture_rule": "Sum all available real aligned stems from the same track at their stored gain; exclude every stem whose Slakh inst_class is the opposite proxy class. No normalization, synthesis, augmentation, or source alteration.",
        "examples": rendered,
    })


def harmony_melody_trajectory() -> None:
    from run_melody_poc1 import run_melodic_segnet
    manifest = json.loads((OUT / "selection_manifest.json").read_text(encoding="utf-8"))
    for item in manifest["examples"]:
        folder = OUT / "raw" / item["id"]; folder.mkdir(parents=True, exist_ok=True)
        mix = ROOT / item["mixture"]
        mel = folder / "melody.npz"
        run_melodic_segnet(mix, mel)
        y, sr = librosa.load(mix, sr=44100, mono=True)
        n_fft, hop = 2048, 512
        stft = librosa.stft(y, n_fft=n_fft, hop_length=hop)
        harmonic, _ = librosa.decompose.hpss(stft)
        hmag, mmag = np.abs(harmonic), np.abs(stft)
        hrms = librosa.feature.rms(S=hmag, frame_length=n_fft, hop_length=hop)[0]
        mrms = librosa.feature.rms(S=mmag, frame_length=n_fft, hop_length=hop)[0]
        chroma = librosa.feature.chroma_stft(S=hmag, sr=sr, n_fft=n_fft, hop_length=hop)
        np.savez_compressed(folder / "harmonic.npz", harmonic_energy_dbfs=20*np.log10(hrms+1e-8),
                            harmonic_to_mixture_ratio=hrms/(mrms+1e-8),
                            chroma_persistence_500ms=cosine_lag(chroma, max(1, round(.5*sr/hop))),
                            harmonic_sustain_100ms=cosine_lag(hmag, max(1, round(.1*sr/hop))))
        mag = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop, center=True))
        flux = np.r_[0., np.sqrt(np.sum(np.maximum(np.diff(mag, axis=1), 0.)**2, axis=0))]
        log_rms = np.log(np.maximum(librosa.feature.rms(S=mag)[0], 1e-10))
        times = librosa.frames_to_time(np.arange(mag.shape[1]), sr=sr, hop_length=hop, n_fft=n_fft)
        dump(folder / "trajectory.json", {"spectral_flux_theil_slope_per_second": float(theilslopes(flux, times)[0]),
                                            "log_rms_theil_slope_per_second": float(theilslopes(log_rms, times)[0])})


def vocal() -> None:
    from run_vocal_specialist_keums import build_model, features, predict_feature, MODEL_NAME, WEIGHTS, MEAN, STD
    manifest = json.loads((OUT / "selection_manifest.json").read_text(encoding="utf-8"))
    model = build_model()
    for item in manifest["examples"]:
        records = predict_feature(model, features(ROOT / item["mixture"]))
        dump(OUT / "raw" / item["id"] / "vocal.json", {"model": MODEL_NAME, "checkpoint_sha256": sha(WEIGHTS),
             "mean_sha256": sha(MEAN), "std_sha256": sha(STD), "records": records})


def drums() -> None:
    from audio_separator.separator import Separator
    manifest = json.loads((OUT / "selection_manifest.json").read_text(encoding="utf-8"))
    sep = Separator(log_level=30, model_file_dir=str(MODEL_DIR), output_dir=str(OUT / "drumsep"), output_format="WAV", sample_rate=44100,
                    mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": None, "pitch_shift": 0})
    sep.load_model("MDX23C-DrumSep-aufr33-jarredou.ckpt")
    for item in manifest["examples"]:
        outputs = sep.separate(str(ROOT / item["mixture"]))
        dump(OUT / "raw" / item["id"] / "drumsep.json", {"outputs": outputs, "checkpoint_sha256": sha(MODEL_DIR / "MDX23C-DrumSep-aufr33-jarredou.ckpt"),
              "config_sha256": sha(MODEL_DIR / "config_drumsep_mdx23c.yaml")})


def mean_finite(values):
    values = np.asarray(values, dtype=float); values = values[np.isfinite(values)]
    return float(np.mean(values)) if len(values) else float("nan")


def finalize() -> None:
    manifest = json.loads((OUT / "selection_manifest.json").read_text(encoding="utf-8")); rows=[]
    for item in manifest["examples"]:
        folder = OUT / "raw" / item["id"]
        h = np.load(folder / "harmonic.npz"); mel = np.load(folder / "melody.npz")
        v = json.loads((folder / "vocal.json").read_text(encoding="utf-8"))["records"]
        d = json.loads((folder / "drumsep.json").read_text(encoding="utf-8"))
        paths = [Path(p) if Path(p).is_absolute() else OUT / "drumsep" / p for p in d["outputs"]]
        by_name = {p.name.lower(): p for p in paths}
        kick = next(p for n,p in by_name.items() if "kick" in n); hh = next(p for n,p in by_name.items() if "hh" in n)
        def onset(path):
            audio, sr = sf.read(path, dtype="float32", always_2d=True); y=np.mean(audio,axis=1)
            return librosa.onset.onset_strength(y=y,sr=sr,hop_length=2048)
        tr = json.loads((folder / "trajectory.json").read_text(encoding="utf-8"))
        rows.append({"id":item["id"],"track_id":item["track"],"proxy":item["proxy"],"start_seconds":item["start"],"end_seconds":item["end"],
            **{key:mean_finite(h[key]) for key in h.files}, "melody_probability":mean_finite(mel["melody_existence"]),
            "kick_onset_strength":mean_finite(onset(kick)), "hh_onset_strength":mean_finite(onset(hh)),
            "vocal_probability":mean_finite([x["vocal_score"] for x in v]), **tr,
            "notes":"EXTERNAL proxy; metadata/MIDI label, not human functional PAD ground truth"})
    fields=("id","track_id","proxy","start_seconds","end_seconds",*FEATURES,"notes")
    with (OUT / "summary.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    groups={p:[r for r in rows if r["proxy"]==p] for p in ("EXTERNAL SYNTH_PAD PROXY","EXTERNAL SYNTH_LEAD PROXY")}
    means={p:{k:mean_finite([r[k] for r in rs]) for k in FEATURES} for p,rs in groups.items()}
    report = "# BabySlakh small external PAD proxy holdout\n\n"
    report += "Six selections were frozen from Slakh metadata/MIDI before feature calculation. No listening, tuning, classifier, threshold, replacement, or result-driven selection occurred. Each controlled mixture sums original aligned same-track stems and excludes the opposite proxy class. `Synth Pad`/`Synth Lead` are **external instrument-program proxies**, not complete functional-role ground truth.\n\n"
    report += "## Descriptive values\n\n| proxy | track | interval | sustain | harmonic dBFS / ratio / chroma | melody probability | kick / HH onset | vocal probability | flux slope / log-RMS slope |\n|---|---|---|---:|---|---:|---|---:|---|\n"
    for r in rows:
        report += f"| {r['proxy']} | {r['track_id']} | {r['start_seconds']:.1f}-{r['end_seconds']:.1f} | {r['harmonic_sustain_100ms']:.3f} | {r['harmonic_energy_dbfs']:.2f} / {r['harmonic_to_mixture_ratio']:.3f} / {r['chroma_persistence_500ms']:.3f} | {r['melody_probability']:.3f} | {r['kick_onset_strength']:.3f} / {r['hh_onset_strength']:.3f} | {r['vocal_probability']:.3f} | {r['spectral_flux_theil_slope_per_second']:.3f} / {r['log_rms_theil_slope_per_second']:.3f} |\n"
    report += "\n## Group means (descriptive only; N=3 each)\n\n| proxy | " + " | ".join(FEATURES) + " |\n|---|" + "|".join(["---:"]*len(FEATURES)) + "|\n"
    for p in groups: report += "| "+p+" | "+" | ".join(f"{means[p][k]:.5f}" for k in FEATURES)+" |\n"
    report += "\n## Reading\n\n"
    report += "- This is a descriptive external-proxy check only: no accuracy, F1, ROC/AUC, hypothesis test, PAD score, or formula is reported.\n"
    report += "- Interpret `melody_probability` only as `1-P(no_melody)` from Melodic SegNet: evidence of predominant melody, not continuous foreground prominence.\n"
    report += "- BabySlakh is 16 kHz mono and auto-rendered MIDI music. This domain difference and instrument-program labels are the principal confounds relative to real progressive-house masters and functional PAD.\n"
    (OUT / "report.md").write_text(report,encoding="utf-8")


def main():
    p=argparse.ArgumentParser(); p.add_argument("stage",choices=("prepare","harmony_melody_trajectory","vocal","drums","finalize")); a=p.parse_args()
    {"prepare":prepare,"harmony_melody_trajectory":harmony_melody_trajectory,"vocal":vocal,"drums":drums,"finalize":finalize}[a.stage]()

if __name__ == "__main__": main()
