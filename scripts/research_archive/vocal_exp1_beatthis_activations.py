"""Generate Beat This activations solely for frozen Anchor V2 lattices."""
from pathlib import Path

import numpy as np
import torch
from beat_this.inference import Audio2Frames
from beat_this.preprocessing import load_audio

SOURCE = Path("audio/audios4")
OUTPUT = Path("output/layer_vocal_exp1/anchor_activations")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    model = Audio2Frames(checkpoint_path="final0", device="cpu", float16=False)
    for track in sorted(p for p in SOURCE.iterdir() if p.is_file()):
        signal, sample_rate = load_audio(str(track.resolve()))
        with torch.inference_mode():
            raw_beat_logits, _ = model(signal, sample_rate)
        probabilities = torch.sigmoid(raw_beat_logits).cpu().numpy().astype(float)
        np.save(OUTPUT / f"{track.stem}.npy", probabilities)
        print(track.name, len(probabilities))


if __name__ == "__main__":
    main()
