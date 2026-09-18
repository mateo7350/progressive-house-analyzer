"""Copy analyzer outputs and the test audio into Vite's generated public assets."""

from pathlib import Path
import shutil


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ASSET_MAP = {
    PROJECT_ROOT / "output" / "track_analysis.json": PROJECT_ROOT / "frontend" / "public" / "data" / "track_analysis.json",
    PROJECT_ROOT / "output" / "rekordbox_reference" / "rekordbox_waveforms.json": PROJECT_ROOT / "frontend" / "public" / "data" / "rekordbox_waveforms.json",
    PROJECT_ROOT / "audio" / "test.wav": PROJECT_ROOT / "frontend" / "public" / "audio" / "test.wav",
}


def main():
    for source, destination in ASSET_MAP.items():
        if not source.exists():
            raise FileNotFoundError(f"Missing generated asset: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        print(f"Prepared {destination.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
