"""Generate frozen Beat This raw-beat activations for the vocal feasibility probe."""
from pathlib import Path

import numpy as np
import torch
from beat_this.inference import Audio2Frames
from beat_this.preprocessing import load_audio


TRACKS = [
    Path("audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3"),
    Path("audio/newaudiosv3/Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3"),
]
OUTPUT = Path("output/layer_vocal_probe/activations")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    model = Audio2Frames(checkpoint_path="final0", device="cpu", float16=False)
    for track in TRACKS:
        signal, sample_rate = load_audio(str(track.resolve()))
        with torch.inference_mode():
            raw_beat_logits, _ = model(signal, sample_rate)
        probabilities = torch.sigmoid(raw_beat_logits).cpu().numpy().astype(float)
        np.save(OUTPUT / f"{track.stem}.npy", probabilities)
        print(track.name, len(probabilities))


if __name__ == "__main__":
    main()
