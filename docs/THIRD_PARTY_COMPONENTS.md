# Third-party components

This ledger separates source-code licensing from model-weight licensing. A
successful technical experiment is not a commercial-use approval.

## LAION CLAP

- Project: `LAION-AI/CLAP`
- Upstream: https://github.com/LAION-AI/CLAP
- Upstream HEAD audited: `1fd4c37df5ffbfcfbad5415c170bc66cf94c9994`.
- Installed package: `laion-clap==1.1.7`.
- Code license: CC0-1.0 (repository declaration).
- Candidate architecture: HTSAT-base, non-fusion.
- Candidate checkpoint: `music_audioset_epoch_15_esc_90.14.pt`.
- Checkpoint provenance: upstream README identifies it as trained on music +
  AudioSet + LAION-Audio-630k and recommends it for music.
- Weight license: **UNKNOWN / NOT EXPLICITLY SEPARATED BY UPSTREAM**. The CC0
  repository license must not silently be assumed to settle the checkpoint's
  training-data or weight-use rights.
- Commercial-use status: **UNRESOLVED; legal review required before product use**.
- Framework/environment: isolated `.venv-clap`; exact versions and GPU are
  frozen in `output/frankenstein_poc1/environment.json` after smoke validation.
- Checkpoint hash: frozen after download.
- Checkpoint SHA256: `fae3e9c087f2909c28a09dc31c8dfcdacbc42ba44c70e972b58c1bd1caf6dedd`.
- Runtime: Python 3.12.10, PyTorch 2.11.0+cu128, Windows, RTX 4070
  Laptop GPU 8 GB.
- Observations: upstream calls the larger checkpoints a temporary release and
  advises use at the user's own risk.

## MERT

- Project: `yizhilll/MERT` / `m-a-p/MERT-v1-95M`.
- Upstream code: https://github.com/yizhilll/MERT
- Upstream HEAD audited: `391062e4c384aaad4e5a992be339ef70769dbd6f`.
- Code license: Apache-2.0.
- Model card: https://huggingface.co/m-a-p/MERT-v1-95M
- Candidate checkpoint/revision: `m-a-p/MERT-v1-95M` (smallest viable published
  MERT candidate selected for an 8 GB RTX 4070 Laptop GPU).
- Weight license: CC-BY-NC-4.0 (official model-card declaration).
- Commercial-use status: **NOT PERMITTED by the published non-commercial weight
  license without separate permission**.
- Framework/environment: isolated `.venv-mert`; Transformers with upstream
  remote model code. Exact versions and GPU are frozen after smoke validation.
- Checkpoint hash/revision: frozen after download.
- Hugging Face revision: `12af15fef9d0ac838c3f475bfbbf26d2060dd4f5`.
- Runtime: Python 3.12.10, Transformers 4.57.6, PyTorch 2.11.0+cu128,
  Windows, RTX 4070 Laptop GPU 8 GB.
- Observations: useful as a discovery/reference encoder; licensing blocks direct
  commercial production adoption as currently published.

## Existing BS-RoFormer vocal evidence

- Candidate: BS-RoFormer-Viperx-1297,
  `model_bs_roformer_ep_317_sdr_12.9755.ckpt`.
- Use in this POC: read-only aggregation of the already-generated Vocal Exp1
  beat-synchronous curves. No separation rerun, fusion, thresholding, or claim of
  ground truth.
- Detailed provenance, environment, checkpoint hash, and license notes remain in
  the existing Vocal feasibility / Vocal Exp1 artifacts.

## Vocal Specialist Bake-off 1 — keums/SingingVoiceDetection

- Repository: `keums/SingingVoiceDetection`.
- URL: https://github.com/keums/SingingVoiceDetection
- Audited commit: `abcd8062d24e97ebac81d6efc1653b9dd55b9409`.
- Purpose: CNN singing-voice activity classification in polyphonic music.
- Code license: MIT, explicitly present at repository root.
- Pretrained weights: `weights/SVAD_CNN_ML.hdf5`, 9.15 MB, stored directly in
  the official repository.
- Checkpoint SHA256: `fb3091c1808465d76d4963127bb98f87ee602f8a841e676dfd31c5477e204fe3`.
- Normalization arrays SHA256: mean
  `7e0c2e3ba3b8afd40f9fd0668b0b348d3cc74c80438c19007f6a5de8887b7e7f`;
  std `852b86d6a5da093004d71f7896742ac9fdd530559fafe8c6a78c8fe131a1f123`.
- Weight license: **UNKNOWN / NOT SEPARATELY DECLARED**. The repository has an
  MIT license, but upstream does not explicitly state a separate license or
  commercial-use grant for the trained checkpoint.
- Commercial-use status: **UNRESOLVED** until the weight rights are confirmed.
- Checkpoint format: legacy Keras HDF5 weights-only file.
- Architecture: multi-level 2-D CNN with four convolutional blocks, pooled
  multi-level feature concatenation, 1×1 convolutions, global average pooling,
  and a sigmoid scalar output.
- Native input: mono 16 kHz; 80-bin log-mel spectrogram; FFT 1024; hop 160
  samples (10 ms); 75-frame context (approximately 750 ms).
- Native output: one sigmoid score per context window. The upstream inference
  uses stride 5, corresponding to approximately 50 ms between outputs, then
  hard-thresholds at 0.5. This bake-off must retain the pre-threshold sigmoid.
- Original environment: Linux, Python 3.5, Keras 2.1.2,
  TensorFlow-GPU 1.4.0, librosa 0.6.1, madmom 0.15.1, ffmpeg, GTX 1080.
- Windows/CUDA assessment: the original stack is not realistically reproducible
  on current native Windows. A minimal adapter may recreate the published
  architecture with modern `tf.keras` and load the official weights. Native
  Windows TensorFlow will be treated as CPU unless a supported GPU path exists;
  no legacy TensorFlow/CUDA reconstruction is justified.
- Adapter environment: `.venv-svad-keums`, Python 3.12.10,
  `tensorflow-cpu==2.21.0`, `keras==3.15.1`, `librosa==0.11.0` and
  `soundfile==0.14.0`. Native Windows CPU; no supported TensorFlow CUDA path.
- Adaptation result: the unmodified official HDF5 loaded successfully into the
  faithfully recreated modern `tf.keras` architecture.
- Smoke result: **PASS** on fixed 96–112 s fragments. Clear-vocal mean/median
  `0.7374 / 0.9873`; instrumental mean/median `0.0163 / 0.0147`.
- Batch result: five development tracks complete in approximately 128 s on CPU,
  preserving 43,561 native pre-threshold scores at approximately 50 ms spacing.
- Human validation: clearly better than CLAP for the DJ semantic target;
  instrumentals were practically clean and clear/sporadic vocal was usefully
  localized.
- Frozen raw evidence: 43,561 native pre-threshold scores at approximately
  50 ms spacing. It remains the source of evidence and is not overwritten.
- Frozen diagnostic temporal view: `threshold=0.5`, gap merge `2.0 s`, minimum
  duration `1.0 s`; 350 raw micro-regions become 42 merged regions. This layer
  is reversible and not a productive detector.
- Status: **STRONG DEVELOPMENT CANDIDATE / FROZEN PENDING FINAL VALIDATION**;
  not Vocal V1, not production, no fresh holdout yet, and weight licensing
  remains **UNKNOWN**. BS-RoFormer remains separate auxiliary evidence only.

## Vocal Specialist Bake-off 1 — moses1994/singing-voice-detection

- Repository: `moses1994/singing-voice-detection`.
- URL: https://github.com/moses1994/singing-voice-detection
- Audited commit: `bb07b9e717bb30af3d09e62095efdf537771179a`.
- Associated paper: *Transfer Learning for Improving Singing-Voice Detection in
  Polyphonic Instrumental Music*, Interspeech 2020, DOI
  `10.21437/Interspeech.2020-1806`.
- Intended architecture/output: frame-level binary CNN singing/non-singing
  detection using 64 mel filterbanks, 40 ms windows with 50% overlap and a
  25-frame context in the reported final configuration.
- Code availability: **NO**. The official repository is a supplementary-results
  page; `7-source-codes/README.md` contains only `Waiting for uploading...`.
- Pretrained weights: **NONE PUBLISHED / NOT REPRODUCIBLE**.
- Code license: **UNKNOWN**; no repository license is declared.
- Weight license: **NOT APPLICABLE / NO WEIGHTS PUBLISHED**.
- Sample rate, checkpoint format, exact runtime environment, Windows/CUDA path:
  not reproducibly specified by released artifacts.
- Status: **NO INFERIBLE**. Do not create an environment or reconstruct training.

## Rhythmic Layers Bake-off 1 — MDX23C DrumSep

- Checkpoint: `MDX23C-DrumSep-aufr33-jarredou.ckpt`.
- Checkpoint SHA256: `d2a4aa53eb584d21eead358a4e66d1882ad182911be018f052b5da73be9096d0`.
- Config SHA256: `17d1649a227f841165bdb4c11a42082898192a1ea3ceab7e7e0b9293d6589dd6`.
- Architecture: MDX23C / KUIELab TFC-TDF v3; 44.1 kHz; six outputs:
  kick, snare, toms, hh, ride and crash.
- Runtime: native MDXC support in `python-audio-separator 0.47.0`; successful
  PyTorch CUDA execution on Windows / RTX 4070 Laptop 8 GB.
- Code license: MIT for python-audio-separator and the MDX23C implementation.
- Weight license: **UNKNOWN / NOT SEPARATELY DECLARED**.
- Human development result: **STRONG DEVELOPMENT CANDIDATE** for KICK and
  **STRONG DEVELOPMENT CANDIDATES** for hh/ride/crash/snare/toms. The user found
  them sufficiently useful in a reasonable DJ listening audit. Raw and
  beat/quadrature evidence remains frozen, without a PERCUSSION formula,
  thresholds, fusion or production. Weight license remains UNKNOWN.

## Rhythmic Layers Bake-off 1 — htdemucs_ft Bass

- Existing model/checkpoints reused without a new download.
- Architecture/output: fine-tuned Hybrid Transformer Demucs bag; vocals,
  drums, bass and other.
- Code license: MIT. Weight license: **UNKNOWN**.
- Human development result: **STRONG DEVELOPMENT CANDIDATE** for BASS. The user
  found it sufficiently useful in a reasonable DJ listening audit. This remains
  frozen development evidence, not ground truth, Layers V1 or a productive
presence detector. Weight license remains UNKNOWN.

## Harmonic / Melodic Candidate Audit 1

- **Spotify Basic Pitch 0.4.0:** audio-to-MIDI pretrained; Windows/ONNX;
  onset/note/contour raw y note events. Código Apache-2.0; weights/datos sin una
  declaración separada suficientemente clara para aprobación comercial. Rank B.
  Un issue upstream abierto reporta drift de matrices raw concatenadas; comenzar
  sólo con note events temporizados.
- **Essentia PredominantPitchMelodia:** F0 + confidence, hop default 128 samples
  a 44.1 kHz, sin checkpoint. Essentia AGPL-3.0/licencia propietaria. Rank B.
- **keums/melodyExtraction_JDC:** singing-melody F0 cada 10 ms, código MIT, stack
  legacy y licencia separada de weights UNKNOWN. Rank C.
- **Sonata165/LeadInstrumentDetection:** modelos generales publicados requieren
  multitracks; el único checkpoint sobre mezcla es segment-level guitar-only.
  Código MIT. El checkpoint MJN declara CC-BY-NC-ND-4.0; los otros model cards
  no declaran licencia de weights. Es el mejor match semántico para rol lead,
  pero no existe un detector general master-only. Rank D para integración actual.
- **Essentia/MTG-Jamendo instrument tagging:** 41 tags en metadata/40 en splits,
  no roles PAD/LEAD. Dataset metadata CC BY-NC-SA y uso declarado no comercial;
  weights a auditar. Rank C.

No hubo instalación, descarga ni inferencia. Detalle en
`docs/HARMONIC_MELODIC_CANDIDATE_AUDIT.md`.

## Melody POC 1

- **Deep Salience:** commit `4b2ff4449ee9d4b27b9a116d80a9393f246879a7`;
  `melody1.h5` SHA256 `7fc1daf6250933f96e5b753dfc8bb830ae7a2711f4883efd653c97b1b21f8e94`.
  Código MIT; weights UNKNOWN. HCQT 22050 Hz/hop 256 → sigmoid 360×time.
  Checkpoint load PASS en Keras moderno, inferencia Windows CPU fast-fail.
- **Melodic SegNet:** commit
  `6d9d758f167d5fd2b56aa26da0618c4d451896b2`;
  `MSnet_melody` SHA256
  `d56d10ede86aaf2053fca10047e0120ccb75b05f7e55f4dcaba90a0b2be159cb`.
  Código MIT; weights UNKNOWN. CFP 44100 Hz/hop 256 → softmax
  no-melody+400 pitches cada 5.805 ms. Modern adapter PyTorch 2.11/CUDA PASS;
  raw tensor preserved. Strong development candidate pending human audit.

Human audit result: Melodic SegNet distinguished the clear foreground-melody
fragment from groove/no-clear-melody **very well**. Frozen status: **STRONG
DEVELOPMENT CANDIDATE / FROZEN PENDING FINAL VALIDATION**. Deep Salience is
**DEFERRED / NOT WORTH PURSUING NOW**. No threshold, smoothing, postprocessing,
Vocal fusion or production integration was added.

## FX POC2 — PretrainedSED / BEATs Strong

- Repository: `fschmid56/PretrainedSED`.
- URL: https://github.com/fschmid56/PretrainedSED
- Audited code revision: `1aa47e482f7e89904cba2338999345025d8b4e36`.
- Checkpoint release revision: `a7e4996e4a355066134a3dab9a5aef88068416fe`.
- Checkpoint: `BEATs_strong_1.pt`, 364,091,999 bytes.
- Checkpoint SHA256:
  `db13a79ae90a0cfd0f9911a6a1d8cdb89324322bee642dcfe32de022123b8b54`.
- Architecture/output: BEATs 12-layer transformer plus linear 447-class
  AudioSet Strong head; mono 16 kHz, 10 s chunks, raw probabilities every 40 ms.
- Code license: MIT.
- Weight license: **UNKNOWN / NOT SEPARATELY DECLARED FOR THE RELEASE ASSET**.
- Commercial-use status: **UNRESOLVED**; repository MIT must not be assumed to
  cover the trained checkpoint.
- Relevant taxonomy exists only at generic level: impact, sound effect, whoosh,
  boom/pop/explosion, hiss/noise and reverberation. There are no direct
  riser/downlifter/reverse classes.
- Environment: reused isolated `.venv-mert`; Python 3.12.10, PyTorch
  2.11.0+cu128, Windows, CUDA, RTX 4070 Laptop GPU. No package installation was
  needed for this POC.
- Upstream requirements include `numpy<2`, librosa, pandas, timm, nnAudio, av,
  h5py, PyTorch Lightning, transformers and evaluation/training packages. POC2
  used only the exact inference code and dependencies already present; its
  successful minimal path ran with numpy 2.5.2 and must not be represented as a
  full upstream-environment compatibility claim.
- Windows/CUDA/VRAM: minimal inference **PASS** on native Windows and the 8 GB
  RTX 4070 Laptop GPU. No claim is made for the upstream training/evaluation
  stack.
- Measured runtime: 4.57 s total for model load plus four short development
  clips; model load 2.05 s. The first CUDA clip took 1.13 s and the remaining
  clips approximately 0.17–0.23 s each.
- Development smoke: three POC1 human-PASS positives plus negative groove;
  Lane 8 ambiguous case excluded. All 447 raw outputs retained at native
  resolution, with no thresholds, smoothing, training or global FX score.
- Result: **B — SOME USEFUL SIGNAL BUT INSUFFICIENT**. `Sound effect` adds a weak
  generic cue, but subtype semantics and robust negative separation are absent.
  Not frozen and not approved for production.

## Madmom-infer chord-level probe

- Repository: `openmirlab/madmom-infer`; exact revision `a3419d4043abeb8cdb73c1f678f93cc1c1016a52`; package version 0.3.0.
- Isolated environment: `.venv-madmom-chords`, Python 3.13.5, Windows native, CPU/NumPy. Existing `.venv-madmom-infer` 0.2.0 was not changed.
- Code license: BSD-2-Clause. Weights license: CC BY-NC-SA 4.0 / **NON-COMMERCIAL**.
- `chroma_dnn.pkl`: `d91aff59113ec6b85de9c9b1aafb065ed0c756072284cebc61564237e901ca94`.
- `chords_dccrf.pkl`: `64e72027c989d6db8ecaa2f097592d3124b94f0362bde225d0c686a8a68d8d03`.
- `chords_cnnfeat.pkl`: `59ac731a514880d7ec22ed9ee33935fc1683d2a03d8a7b4b81d26a3da944ce7d`.
- `chords_cnncrf.pkl`: `4b8a63b4bb5bea076cf1babc76d5cb0a3618e6125d9a3a998f441d61308676af`.
- Output: DeepChroma `(T,12)`, CNN chord features `(T,128)`, and hard major/minor/no-chord segments at 10 fps; calibrated confidence is unavailable through the inference API.
- Development result: **C — LITTLE/NO VALUE** for improving Local Harmonic Preflight. Diagnostic only and prohibited from production by both the result and non-commercial weights license.

## Essentia tonal stack — audit only

- Scope: deterministic `HPCP`, `ChordsDetectionBeats`, `KeyExtractor` and tonal descriptors; no checkpoint required.
- `HPCP`: frame-level k×12 profile from spectral peaks.
- `ChordsDetectionBeats`: chord/strength per supplied inter-beat segment; upstream marks quality experimental and the chord method naive.
- `KeyExtractor`: HPCP-derived key/scale/strength for a region, not compatibility.
- Code: AGPLv3; proprietary/commercial licensing offered by UPF.
- Windows: C++/extractors possible through cross-build; native Windows Python bindings unsupported. WSL/Docker/Linux CLI are research options.
- Decision: technically viable reference but unattractive for proprietary deployment and unlikely to repair madmom's semantic limitation. **Do not install.** Route C: permissive tonal DSP plus mandatory human preflight.
