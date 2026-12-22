"""One-off listening tool (2026-12-22): mate hears each far tie of output/loop_listening_v1/cases.json with the loop of the
indicated colour playing AT THE SAME TIME as the track's own stretch (the track excerpt plus a synthetic chord pad of that
arc, the same pad blind_test_v1 used, mixed simultaneously), and marks "compatible" or "choca". Nothing else.

  prepare   (needs librosa/soundfile: the .venv)  renders the six mixes + the page into output/loop_listening_v1/site/
  serve     starts http://127.0.0.1:8765 (stdlib only); each click is saved at once to output/loop_listening_v1/answers.json
  compare   prints mate's answers next to what the halves rule predicted (answer_key.json, never shown to mate)

The page never shows the prediction. Reads audio files read-only; writes only under output/loop_listening_v1/."""
from __future__ import annotations

import json
import sys
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
BASE = ROOT / "output" / "loop_listening_v1"
SITE = BASE / "site"
SR = 44100
PAD_DB = -6.0           # blind_test_v1's own pad level against the excerpt's RMS
ARC_OFFSET = 1          # the pipeline's arc pairing: arc a covers circle positions (1 + 2a, 2 + 2a)
VALID_ANSWERS = ("compatible", "choca")


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x ** 2)) + 1e-12)


def mix_simultaneous(fragment: np.ndarray, pad: np.ndarray, pad_db: float = PAD_DB) -> np.ndarray:
    """Excerpt and pad summed sample by sample (they sound together, never one after the other). Same recipe as
    blind_test_v1.render_pair: pad at `pad_db` against the excerpt's RMS, peak held under -1 dBFS."""
    n = min(len(fragment), len(pad))
    fr = fragment[:n]
    out = fr + rms(fr) * 10 ** (pad_db / 20) * pad[:n] / rms(pad[:n])
    peak = float(np.abs(out).max())
    return out * (0.89 / peak) if peak > 0.89 else out


def save_answer(path: Path, case_id: str, answer: str, now: datetime | None = None) -> dict:
    if answer not in VALID_ANSWERS:
        raise ValueError(f"answer must be one of {VALID_ANSWERS}")
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data[case_id] = {"answer": answer, "at": (now or datetime.now()).isoformat(timespec="seconds")}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def compare(key: list[dict], answers: dict) -> list[dict]:
    """Per case: the rule's prediction, mate's answer and whether they agree. 'compatible' <-> predicted compatible;
    'choca' <-> predicted real mix. A case mate has not answered yet is 'sin respuesta'."""
    rows = []
    for c in key:
        got = (answers.get(c["id"]) or {}).get("answer")
        want = "compatible" if c["predicted"] == "compatible" else "choca"
        rows.append({"id": c["id"], "track": f"{c['artist']} — {c['title']}", "predicted": want, "answer": got,
                     "agree": None if got is None else got == want})
    return rows


def prepare() -> None:
    import librosa
    import soundfile as sf
    import blind_test_v1 as bt
    import harm_feature_cache_v1 as hfc
    import loop_playlists_v1 as lp
    cases = json.loads((BASE / "cases.json").read_text(encoding="utf-8"))
    (SITE / "audio").mkdir(parents=True, exist_ok=True)
    public = []
    for c in cases:
        plan = json.loads((ROOT / "data" / "harm_plans" / f"{c['content_id']}.json").read_text(encoding="utf-8"))
        cache = hfc.cache_dir() / f"track_{hfc._key(hfc.track_key(plan['fingerprints']['audio_sha256']))}.pkl"
        import pickle
        tuning_cents = float(pickle.loads(cache.read_bytes()).band_chroma["midhigh"]["tuning"]) * 100.0
        duration = c["end_seconds"] - c["start_seconds"]
        y, _ = librosa.load(c["path"], sr=SR, mono=True, offset=c["start_seconds"], duration=duration)
        bpm = 32 * 60.0 / duration                      # a quadrature is 8 bars = 32 beats
        pad = bt.arc_pad(c["loop"], bpm, tuning_cents, offset=ARC_OFFSET, n_bars=8, sr=SR)
        sf.write(SITE / "audio" / f"{c['id']}.wav", mix_simultaneous(y, pad), SR, subtype="PCM_16")
        public.append({"id": c["id"], "audio": f"audio/{c['id']}.wav",
                       "label": f"Caso {c['id'].split('_')[1]} — {c['artist'] or ''} {c['title']}".replace("  ", " "),
                       "detail": f"cuadratura {c['quadrature']}, {lp.mmss(c['start_seconds'])}–{lp.mmss(c['end_seconds'])} "
                                 f"(la segunda mitad empieza en {lp.mmss(c['half_start_seconds'])}). "
                                 f"Loop encima: {lp.arc_label(c['loop'])}."})
    (SITE / "cases_public.json").write_text(json.dumps(public, ensure_ascii=False, indent=1), encoding="utf-8")
    (BASE / "answer_key.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    (SITE / "index.html").write_text((Path(__file__).with_name("loop_listening_page_v1.html")).read_text(encoding="utf-8"),
                                     encoding="utf-8")
    print(f"prepared {len(public)} cases in {SITE}")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(SITE), **kw)

    def log_message(self, *args):  # quiet
        pass

    def do_GET(self):
        if self.path == "/answers":
            path = BASE / "answers.json"
            body = path.read_bytes() if path.is_file() else b"{}"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def do_POST(self):
        if self.path != "/answer":
            self.send_error(404)
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            known = {c["id"] for c in json.loads((SITE / "cases_public.json").read_text(encoding="utf-8"))}
            if body.get("id") not in known:
                raise ValueError("unknown case")
            save_answer(BASE / "answers.json", body["id"], body["answer"])
        except Exception:  # noqa: BLE001 - a bad request is a 400, never a crash
            self.send_error(400)
            return
        self.send_response(200)
        self.end_headers()


def serve(port: int = 8765) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"http://127.0.0.1:{port}  (Ctrl+C to stop)", flush=True)
    server.serve_forever()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare":
        prepare()
    elif cmd == "serve":
        serve()
    elif cmd == "compare":
        key = json.loads((BASE / "answer_key.json").read_text(encoding="utf-8"))
        answers = json.loads((BASE / "answers.json").read_text(encoding="utf-8")) if (BASE / "answers.json").is_file() else {}
        for r in compare(key, answers):
            print(f"{r['id']}: rule={r['predicted']:<10} mate={str(r['answer']):<10} agree={r['agree']}  {r['track']}")
    else:
        print("usage: loop_listening_v1.py prepare|serve|compare")


if __name__ == "__main__":
    main()
