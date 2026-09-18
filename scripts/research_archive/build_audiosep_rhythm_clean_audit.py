"""Build a conservative DrumSep-informed cleanup audit for AudioSep candidates."""

from pathlib import Path
import shutil

import librosa
import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
SOURCE_AUDIT = ROOT / "output" / "audiosep_hive_pad_poc" / "human_audit"
DESTINATION = ROOT / "output" / "audiosep_hive_pad_poc" / "rhythm_clean_audit"
DRUMS_ROOT = ROOT / "output" / "rhythmic_layers_bakeoff1" / "stems"
SAMPLE_RATE = 32000
N_FFT = 1024
HOP = 256

ITEMS = [
    ("deadly_valentine", 74.462, 84.462, "01_deadly_valentine_74.462_84.462", "Deadly Valentine", "74.462–84.462 s"),
    ("deadly_valentine", 90.000, 100.000, "02_deadly_valentine_90.000_100.000", "Deadly Valentine", "90.000–100.000 s"),
    ("neurotransmitter", 125.376, 135.376, "03_neurotransmitter_125.376_135.376", "Neurotransmitter", "125.376–135.376 s"),
    ("neurotransmitter", 145.000, 155.000, "04_neurotransmitter_145.000_155.000", "Neurotransmitter", "145.000–155.000 s"),
    ("lane8", 153.669, 163.669, "05_lane8_153.669_163.669", "Lane8", "153.669–163.669 s"),
]
ROLES = ("kick", "snare", "hh", "ride", "crash", "toms")


def load_drums(track: str, start: float, end: float, target_len: int) -> np.ndarray:
    cuts = []
    for role in ROLES:
        stem = next((DRUMS_ROOT / track).glob(f"*_({role})_MDX23C-DrumSep-aufr33-jarredou.flac"), None)
        if stem is None:
            continue
        audio, sample_rate = sf.read(stem, start=round(start * 44100), stop=round(end * 44100), always_2d=True)
        audio = librosa.resample(audio.mean(axis=1), orig_sr=sample_rate, target_sr=SAMPLE_RATE)
        cuts.append(np.pad(audio, (0, max(0, target_len - len(audio))))[:target_len])
    return np.sum(np.stack(cuts), axis=0)


def clean(candidate: np.ndarray, drums: np.ndarray) -> np.ndarray:
    """Attenuate only DrumSep-supported transient regions, capped at 25% amplitude."""
    candidate_stft = librosa.stft(candidate, n_fft=N_FFT, hop_length=HOP)
    drum_stft = librosa.stft(drums, n_fft=N_FFT, hop_length=HOP)
    candidate_magnitude = np.abs(candidate_stft)
    drum_magnitude = np.abs(drum_stft)

    drum_frame_energy = drum_magnitude.mean(axis=0)
    drum_flux = np.maximum(0.0, np.diff(drum_frame_energy, prepend=drum_frame_energy[:1]))
    transient_weight = drum_flux / (drum_flux + np.median(drum_flux) + 1e-12)
    stem_support = drum_magnitude / (drum_magnitude + candidate_magnitude + 1e-12)
    mask = np.clip(1.0 - 0.30 * stem_support * transient_weight[None, :], 0.75, 1.0)
    return librosa.istft(candidate_stft * mask, hop_length=HOP, length=len(candidate)).astype(np.float32)


def main() -> None:
    DESTINATION.mkdir(parents=True, exist_ok=True)
    rows = []
    for track, start, end, ident, display_track, timestamp in ITEMS:
        source = SOURCE_AUDIT / ident
        destination = DESTINATION / ident
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / "MASTER.wav", destination / "MASTER.wav")
        shutil.copy2(source / "PAD_CANDIDATE.wav", destination / "PAD_CANDIDATE_ORIGINAL.wav")
        candidate, _ = librosa.load(source / "PAD_CANDIDATE.wav", sr=SAMPLE_RATE, mono=True)
        drums = load_drums(track, start, end, len(candidate))
        sf.write(destination / "PAD_CANDIDATE_CLEAN.wav", clean(candidate, drums), SAMPLE_RATE, subtype="PCM_16")
        rows.append((ident, display_track, timestamp))

    lines = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        "<title>Audio audit</title><style>body{max-width:800px;margin:32px auto;padding:0 16px;font:16px system-ui,sans-serif;color:#202124}h1{font-size:1.35rem}.row{padding:18px 0;border-top:1px solid #ddd}.meta{font-weight:600;margin-bottom:12px}.clip{display:grid;grid-template-columns:210px 1fr;gap:12px;align-items:center;margin:9px 0}audio{width:100%}</style></head><body><h1>Audio audit</h1>",
    ]
    for ident, track, timestamp in rows:
        lines.append(f'<div class="row"><div class="meta">{track} — {timestamp}</div><div class="clip"><span>MASTER</span><audio controls preload="metadata" src="{ident}/MASTER.wav"></audio></div><div class="clip"><span>PAD CANDIDATE ORIGINAL</span><audio controls preload="metadata" src="{ident}/PAD_CANDIDATE_ORIGINAL.wav"></audio></div><div class="clip"><span>PAD CANDIDATE CLEAN</span><audio controls preload="metadata" src="{ident}/PAD_CANDIDATE_CLEAN.wav"></audio></div></div>')
    lines.append("</body></html>")
    (DESTINATION / "audit.html").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
