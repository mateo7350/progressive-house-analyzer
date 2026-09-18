"""Modern inference adapter for keums/SingingVoiceDetection (development only)."""
from __future__ import annotations

import argparse, hashlib, json, time
from pathlib import Path

import librosa
import numpy as np
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "vocal_specialist_bakeoff1"
CHECKPOINTS = OUT / "checkpoints"
WEIGHTS = CHECKPOINTS / "SVAD_CNN_ML.hdf5"
MEAN = CHECKPOINTS / "x_data_mean_svad_75.npy"
STD = CHECKPOINTS / "x_data_std_svad_75.npy"
MODEL_NAME = "keums/SingingVoiceDetection@abcd8062d24e97ebac81d6efc1653b9dd55b9409"
SAMPLE_RATE, N_FFT, HOP, N_MELS, CONTEXT, STRIDE = 16000, 1024, 160, 80, 75, 5
TRACKS = [
    "John Moblack - Sofia (Ewan Rill Remix).wav",
    "Will DeKeizer - Dixieland.mp3",
    "lane_8__jyll___stay_still__a_little_while.mp3",
    "always__tinlicker_extended_mix_.mp3",
    "Maze 28 - Quantum Touch.mp3",
]


def sha(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()


def dump(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_model():
    inp = keras.Input((75, 80, 1), name="input_1")
    x = inp; blocks = []
    specs = [(64, 3), (128, 2), (256, 2), (256, 2)]
    bn_index = 1; activation_index = 1
    for block_index, (channels, pool) in enumerate(specs, 1):
        for conv_index in (1, 2):
            x = layers.Conv2D(channels, 3, padding="same", kernel_initializer="he_normal",
                              kernel_regularizer=keras.regularizers.l2(0.0),
                              name=f"conv{block_index}_{conv_index}")(x)
            x = layers.BatchNormalization(name=f"batch_normalization_{bn_index}")(x); bn_index += 1
            x = layers.LeakyReLU(negative_slope=0.01, name=f"leaky_re_lu_{activation_index}")(x); activation_index += 1
        x = layers.MaxPooling2D((pool, pool), name=f"max_pooling2d_{block_index}")(x)
        x = layers.Dropout(0.4, name=f"dropout_{block_index}")(x)
        blocks.append(x)
    pooled = [
        layers.MaxPooling2D((8, 8), name="max_pooling2d_5")(blocks[0]),
        layers.MaxPooling2D((4, 4), name="max_pooling2d_6")(blocks[1]),
        layers.MaxPooling2D((2, 2), name="max_pooling2d_7")(blocks[2]), blocks[3]
    ]
    x = layers.Concatenate(axis=-1, name="concatenate_1")(pooled)
    x = layers.Conv2D(64, 1, padding="same", kernel_initializer="he_normal", name="conv1x1_1")(x)
    x = layers.BatchNormalization(name="batch_normalization_9")(x)
    x = layers.LeakyReLU(negative_slope=0.01, name="leaky_re_lu_9")(x)
    x = layers.Conv2D(1, 1, padding="same", kernel_initializer="he_normal", name="conv1x1_2")(x)
    x = layers.BatchNormalization(name="batch_normalization_10")(x)
    x = layers.LeakyReLU(negative_slope=0.01, name="leaky_re_lu_10")(x)
    x = layers.GlobalAveragePooling2D(name="global_average_pooling2d_1")(x)
    out = layers.Activation("sigmoid", name="sigmoid")(x)
    model = keras.Model(inp, out)
    model.load_weights(WEIGHTS)
    return model


def track_inventory():
    manifest = json.loads((ROOT / "output/layer_vocal_exp1/manifest.json").read_text(encoding="utf-8"))
    by_name = {x["track"]: x for x in manifest["tracks"]}
    return [by_name[name] for name in TRACKS]


def features(audio_path: Path, offset=0.0, duration=None):
    y, _ = librosa.load(audio_path, sr=SAMPLE_RATE, mono=True, offset=offset, duration=duration)
    mel = librosa.feature.melspectrogram(y=y, sr=SAMPLE_RATE, n_fft=N_FFT, hop_length=HOP, n_mels=N_MELS)
    return librosa.power_to_db(mel, ref=np.max).astype(np.float32)


def predict_feature(model, feature, absolute_offset=0.0, batch_size=128):
    half = CONTEXT // 2
    centers = np.arange(half, feature.shape[1] - half - 2, STRIDE)
    mean, std = np.load(MEAN).astype(np.float32), np.load(STD).astype(np.float32)
    records = []
    for start in range(0, len(centers), batch_size):
        selected = centers[start:start + batch_size]
        batch = np.stack([feature[:, j-half:j+half+1].T for j in selected])[..., None]
        batch = (batch - mean) / (std + 0.0001)
        scores = model.predict(batch, batch_size=batch_size, verbose=0).reshape(-1)
        for j, score in zip(selected, scores):
            center = absolute_offset + j * HOP / SAMPLE_RATE
            records.append({"model_name": MODEL_NAME, "time_start": max(absolute_offset, center - STRIDE * HOP / SAMPLE_RATE / 2),
                            "time_end": center + STRIDE * HOP / SAMPLE_RATE / 2,
                            "vocal_score": float(score)})
    return records


def smoke(model):
    cases = [
        ("VOCAL_CLARA", "lane_8__jyll___stay_still__a_little_while.mp3", 96.0, 16.0),
        ("INSTRUMENTAL", "John Moblack - Sofia (Ewan Rill Remix).wav", 96.0, 16.0),
    ]
    inv = {x["track"]: x for x in track_inventory()}; results = []
    for role, name, offset, duration in cases:
        values = predict_feature(model, features(ROOT / inv[name]["path"], offset, duration), offset)
        scores = np.array([x["vocal_score"] for x in values])
        results.append({"role": role, "track": name, "track_sha256": inv[name]["audio_sha256"], "start_seconds": offset,
                        "end_seconds": offset + duration, "count": len(scores), "mean": float(scores.mean()),
                        "median": float(np.median(scores)), "p90": float(np.percentile(scores, 90)), "max": float(scores.max())})
    passed = results[0]["mean"] > results[1]["mean"] and results[0]["median"] > results[1]["median"]
    payload = {"candidate": MODEL_NAME, "criterion": "clear-vocal mean and median > instrumental mean and median",
               "passed": bool(passed), "cases": results}
    dump(OUT / "smoke_test.json", payload); return payload


def lattice_quadratures(track):
    data = json.loads((ROOT / track["lattice_path"]).read_text(encoding="utf-8")); beats=data["beat_times"]; period=data["period_seconds"]
    return [{"quadrature_index": i//32, "start_beat": i, "end_beat": i+32,
             "time_start": max(0, beats[i]-period/2), "time_end": beats[i+31]+period/2}
            for i in range(0, len(beats)-31, 32)]


def run_full(model):
    checkpoint = sha(WEIGHTS); config = hashlib.sha256(f"{MODEL_NAME}|{SAMPLE_RATE}|{N_FFT}|{HOP}|{N_MELS}|{CONTEXT}|{STRIDE}".encode()).hexdigest()
    started=time.perf_counter(); outputs=[]; runtime=[]
    for track in track_inventory():
        target=OUT/"per_track"/(Path(track["track"]).stem+".json")
        integrity={"track_sha256":track["audio_sha256"],"checkpoint_sha256":checkpoint,"config_sha256":config}
        if target.exists():
            cached=json.loads(target.read_text(encoding="utf-8"))
            if cached.get("integrity")==integrity: outputs.append(cached); runtime.append({"track":track["track"],"seconds":0,"resumed":True}); continue
        tick=time.perf_counter(); native=predict_feature(model,features(ROOT/track["path"]))
        for i,row in enumerate(native):
            row["track_sha256"]=track["audio_sha256"]; row["raw_output_reference"]=f"per_track/{target.name}#/native/{i}"
        quadratures=[]
        for q in lattice_quadratures(track):
            values=[r["vocal_score"] for r in native if r["time_end"]>q["time_start"] and r["time_start"]<q["time_end"]]
            quadratures.append({**q,"mean":float(np.mean(values)),"p90":float(np.percentile(values,90)),"max":float(np.max(values)),
                                "fraction_ge_upstream_0_5":float(np.mean(np.array(values)>=0.5))})
        obj={"track":track["track"],"path":track["path"],"integrity":integrity,"native":native,"quadratures":quadratures,
             "diagnostics":{"fraction_ge_upstream_0_5":float(np.mean(np.array([r["vocal_score"] for r in native])>=0.5))}}
        dump(target,obj); outputs.append(obj); runtime.append({"track":track["track"],"seconds":time.perf_counter()-tick,"resumed":False})
    dump(OUT/"candidate_a_results.json",{"candidate":MODEL_NAME,"tracks":outputs})
    dump(OUT/"runtime.json",{"total_seconds":time.perf_counter()-started,"per_track":runtime,"device":"CPU"})
    return outputs


def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--smoke",action="store_true"); args=parser.parse_args()
    model=build_model(); result=smoke(model)
    print(json.dumps(result,ensure_ascii=False))
    if not args.smoke:
        if not result["passed"]: raise SystemExit("STOP: smoke criterion failed")
        run_full(model)

if __name__=="__main__": main()
