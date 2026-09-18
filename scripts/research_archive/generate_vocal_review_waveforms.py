"""Generate presentation-only waveform data using the existing frontend exporter."""
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.audio_loader import load_audio
from src.frontend_export import _waveform_peaks, _waveform_spectral_bands

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/layer_vocal_exp1"

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()

def main():
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    destination = OUT / "waveforms"; destination.mkdir(exist_ok=True)
    items = []
    for track in manifest["tracks"]:
        if not track["vocal_eligible"]: continue
        audio, sample_rate = load_audio(ROOT / track["path"])
        payload = {"source":"src.frontend_export waveform_peaks + spectral_bands","default_mode":"blue",
            "peaks":_waveform_peaks(audio),"spectral_bands":_waveform_spectral_bands(audio,sample_rate)}
        path = destination / f"{Path(track['track']).stem}.json"
        path.write_text(json.dumps(payload,separators=(",",":"))+"\n",encoding="utf-8")
        items.append({"track":track["track"],"path":str(path.relative_to(ROOT)).replace("\\","/"),"sha256":sha256(path)})
    (OUT/"waveform_manifest.json").write_text(json.dumps({"presentation_only":True,"items":items},indent=2)+"\n",encoding="utf-8")

if __name__ == "__main__": main()
