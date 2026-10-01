"""Melody evidence (Melodic SegNet, frozen checkpoint) per bar, for the Melody V1 bit - into
output/melody_bars_v1/<key>.json. Read-only on audio and on every existing analysis; never touches Rekordbox.

    .venv-vocal-separation/Scripts/python.exe scripts/product/melody_segnet_v1.py --library "Prueba Melodía" [--workers 3]
    .venv-vocal-separation/Scripts/python.exe scripts/product/melody_segnet_v1.py --keys 23479637 174621864

Model: experiments/third_party/melodic-segnet, checkpoint MSnet/pretrain_model/MSnet_melody, upstream preprocessing
cfp_process(sr=44100, hop=256, model_type='melody'). Per frame, the published decision argmax(class) != 0 (class 0 =
no melody); no probability threshold. The CFP features are computed in 15 s blocks with a 2048-sample margin and the
upstream global log/min-max normalisation applied once over the concatenated raw features: every CFP frame only
depends on its +-1024 neighbouring samples, so the result is identical to the upstream whole-track call (verified
2026-10-01: max abs input difference 2.2e-16, 100 % identical frame decisions) at a fraction of the memory - the
whole-track call needs tens of GB for a 7-minute track. MP3 decoding uses the same pydub/ffmpeg decoder as upstream,
in memory (upstream leaks its mkstemp handle on Windows and cannot delete the temp file).

Needs the torch runtime of .venv-vocal-separation (CUDA if available). ~3.5-4 min per track (CFP is CPU-bound,
~4 GB RAM per worker). The melody RULE (bars -> quadrature bit, flags) lives in melody_rule_v1.py; this file only
produces the stored evidence.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from melody_rule_v1 import BARS_PER_QUADRATURE, MELODY_BARS_DIR, MELODY_BARS_SCHEMA, load_melody_bars  # noqa: E402

SEG = ROOT / "experiments" / "third_party" / "melodic-segnet"
CHECKPOINT = SEG / "MSnet" / "pretrain_model" / "MSnet_melody"
CHECKPOINT_SHA256 = "d56d10ede86aaf2053fca10047e0120ccb75b05f7e55f4dcaba90a0b2be159cb"
SR, HOP, PAD, BLOCK_SECONDS = 44100, 256, 8 * 256, 15.0  # PAD >= the CFP half-window (1024 samples)
BINS_PER_SEMITONE = 5  # 60 bins per octave
FRAME_SECONDS = HOP / SR


def _cfp():
    import scipy.signal
    np.float = float  # upstream NumPy compatibility, this process only
    if not hasattr(scipy.signal, "blackmanharris"):
        scipy.signal.blackmanharris = scipy.signal.windows.blackmanharris
    sys.modules.setdefault("pandas", types.ModuleType("pandas"))  # upstream imports it only for ground-truth CSVs
    if str(SEG) not in sys.path:
        sys.path.insert(0, str(SEG))
    from MSnet import cfp
    return cfp


def load_audio(path: str):
    import scipy.signal
    cfp = _cfp()
    if ".mp3" not in path.lower():
        return cfp.load_audio(path, sr=SR)
    from pydub import AudioSegment
    a = AudioSegment.from_mp3(path)
    x = np.array(a.get_array_of_samples(), dtype=np.float64).reshape(-1, a.channels) / float(1 << (8 * a.sample_width - 1))
    x = scipy.signal.resample_poly(x.mean(axis=1), SR, a.frame_rate)
    return x.astype("float32"), SR


def cfp_features(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Upstream CFP input (3 x 400 x frames) and frame times, computed block-wise (see module docstring)."""
    import scipy.signal
    cfp = _cfp()
    window = scipy.signal.blackmanharris(2049)
    n = len(x)
    centres = np.arange(HOP, np.ceil(n / HOP) * HOP, HOP).astype(int)
    block = int(BLOCK_SECONDS * SR) // HOP * HOP
    parts = [[], [], []]
    for s in range(0, n, block):
        e = min(s + block, n)
        a, b = max(0, s - PAD), min(n, e + PAD)
        l0, lf, lq, _, _, t, _ = cfp.CFP_filterbank(x[a:b], 2.0, SR, HOP, window, 20.0, 1 / 2048.0, np.array([0.24, 0.6, 1]), 60)
        g = t.astype(int) + a
        keep = (g >= max(s, 1)) & (g < e) if s > 0 else (g < e)
        for i, m in enumerate((l0, lf, lq)):
            parts[i].append(m[:, keep])
    raw = [np.concatenate(p, axis=1) for p in parts]
    if raw[0].shape[1] != len(centres):
        raise RuntimeError(f"CFP frame count {raw[0].shape[1]} != {len(centres)}")
    return np.concatenate([cfp.norm(cfp.lognorm(m))[None] for m in raw], axis=0), centres / SR


def frame_decisions(features: np.ndarray) -> np.ndarray:
    """argmax class per frame (0 = no melody, k>=1 = pitch bin k)."""
    import torch
    from MSnet.model import MSnet_melody
    net = MSnet_melody().eval()
    net.load_state_dict(torch.load(CHECKPOINT, map_location="cpu", weights_only=False))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net.to(device)
    out = []
    with torch.no_grad():
        for start in range(0, features.shape[-1], 5120):
            pred, _ = net(torch.from_numpy(features[:, :, start:start + 5120][None]).float().to(device))
            out.append(pred[0, 0].argmax(0).cpu().numpy())
    return np.concatenate(out).astype(np.int16)


def bin_hz(k: np.ndarray) -> np.ndarray:
    return 20.0 * 2.0 ** (np.asarray(k, dtype=float) / 60.0)  # upstream CenFreq for class k >= 1


def summarize(argmax: np.ndarray, times: np.ndarray, quadratures: list[dict]) -> dict:
    """Per quadrature: the fraction of melody frames in each of its 8 bars, the median melody pitch (Hz) and the share
    of melody frames on the most frequent note (+-1 semitone)."""
    on = argmax != 0
    rows = []
    for q in quadratures:
        s0, s1 = float(q["start_seconds"]), float(q["end_seconds"])
        w = (s1 - s0) / BARS_PER_QUADRATURE
        bars = []
        for k in range(BARS_PER_QUADRATURE):
            m = (times >= s0 + k * w) & (times < s0 + (k + 1) * w)
            bars.append(round(float(on[m].mean()), 5) if m.any() else 0.0)
        m = (times >= s0) & (times < s1)
        notes = argmax[m][on[m]]
        f0, one = None, None
        if len(notes) > 20:
            f0 = round(float(np.median(bin_hz(notes))), 2)
            semis = np.round((notes.astype(int) - 1) / BINS_PER_SEMITONE).astype(int)
            cnt = collections.Counter(semis.tolist())
            mode = max(cnt, key=cnt.get)
            one = round(sum(v for k, v in cnt.items() if abs(k - mode) <= 1) / len(notes), 5)
        rows.append({"bars": bars, "f0_median_hz": f0, "one_note_share": one})
    return {"quadratures": rows}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def payload(path: str, quadratures: list[dict]) -> dict:
    x, _ = load_audio(path)
    features, times = cfp_features(x)
    argmax = frame_decisions(features)
    times = times[:len(argmax)]
    return {"schema": MELODY_BARS_SCHEMA, "model": "Melodic SegNet MSnet_melody", "checkpoint_sha256": CHECKPOINT_SHA256,
            "decision": "argmax(class) != 0 per frame (class 0 = no melody)", "frame_seconds": FRAME_SECONDS,
            "audio_path": path, "audio_sha256": sha256(Path(path)), "frames": int(len(argmax)),
            "quadrature_starts": [round(float(q["start_seconds"]), 3) for q in quadratures], **summarize(argmax, times, quadratures)}


def _one(item):
    key, path, quads = item
    MELODY_BARS_DIR.mkdir(parents=True, exist_ok=True)
    dst = MELODY_BARS_DIR / f"{key}.json"
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload(path, quads)), encoding="utf-8")
    tmp.replace(dst)
    return key


def _items(keys: set[str]) -> list[tuple]:
    import vocal_questions as vq
    items = []
    for c in vq.old_contexts() + vq.new_contexts():
        key = vq.context_key(c)
        if key in keys:
            items.append((key, c["path"], [{"start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"]} for q in c["quadratures"]]))
    return items


def main(argv=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--library", help="name of a user library in data/track_libraries.json")
    a.add_argument("--keys", nargs="*", default=[])
    a.add_argument("--workers", type=int, default=1)
    a.add_argument("--force", action="store_true")
    args = a.parse_args(argv)
    keys = set(args.keys)
    if args.library:
        import track_libraries as tl
        doc = tl.load()
        lib = next((x for x in doc["libraries"] if x["name"] == args.library), None)
        if lib is None:
            raise SystemExit(f"No existe la librería {args.library!r}")
        keys |= {k for k, v in doc["assignments"].items() if v == lib["id"]}
    items = _items(keys)
    missing = keys - {i[0] for i in items}
    if missing:
        print("sin contexto (no se calculan):", sorted(missing), flush=True)
    todo = [i for i in items if args.force or load_melody_bars(i[0], i[2]) is None]
    print(f"{len(items)} con contexto, {len(todo)} por calcular", flush=True)
    if args.workers <= 1:
        for i in todo:
            print("OK", _one(i), flush=True)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            for key in ex.map(_one, todo):
                print("OK", key, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
