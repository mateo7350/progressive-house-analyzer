"""Helpers for loading audio files."""

import librosa


def load_audio(file_path):
    """Load a track from disk and return the waveform and sample rate."""
    audio, sample_rate = librosa.load(file_path, sr=None)
    return audio, sample_rate
