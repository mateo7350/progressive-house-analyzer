# Harmonic / Melodic Layers — Candidate Audit 1

## Alcance

Auditoría documental, sin instalación ni inferencia. Escala: **A** = primera
opción de smoke; **B** = útil con adaptación acotada; **C** = referencia o
auxiliar; **D** = no usar en el próximo POC. Ninguna salida equivale a una layer
productiva ni a Energy.

## Ranking técnico y legal

| Área | Candidato | Output / resolución | Estado técnico | Licencias y datos | Rank |
|---|---|---|---|---|---|
| Melody | Spotify Basic Pitch 0.4.0 | onset/note/contour raw y note events `(start,end,pitch,amplitude)`; hop nominal 11.61 ms | Pretrained; Windows/ONNX; adaptación baja | código Apache-2.0; modelo incluido, pero weights/datos sin declaración separada bastante clara para aprobación comercial | **B** |
| Melody | Essentia PredominantPitchMelodia | F0 Hz + confidence; hop default 128/44.1 kHz = 2.90 ms | Algoritmo sin checkpoint; adaptación media en Windows | Essentia AGPL-3.0 o licencia propietaria; sin weights | **B** |
| Melody | keums/melodyExtraction_JDC | timestamp + singing-melody F0 cada 10 ms | Pretrained; stack Linux/Keras 2.2.2/librosa 0.6.2/madmom; adaptación alta | código MIT; licencia separada de weights **UNKNOWN** | **C** |
| Melody | ICASSP 2025 LeadInstrumentDetection | modelos generales frame-level requieren multitrack; en mezcla sólo hay segment-level guitar | No existe checkpoint general de lead sobre master | código MIT; checkpoint MJN CC-BY-NC-ND-4.0; licencias de los otros weights no declaradas en sus model cards | **D** |
| Harmony | MIR local harmonic/chroma+sustain | chroma beat-sync, cambio/persistencia tonal, harmonic energy, sustain/onset sparsity | parcialmente implementado; sin modelo; adaptación baja | stack local/librosa ISC; sin weights | **A** |
| Harmony | htdemucs_ft OTHER / residual accompaniment | stem continuo 44.1 kHz + features a resolución elegida | pretrained ya disponible; Windows/CUDA probado; `OTHER != PAD` | código MIT; weights **UNKNOWN** | **B** |
| Harmony | Essentia TF + MTG-Jamendo instrument head | scores de 40/41 instrumentos; no rol PAD ni boundaries finos garantizados | requiere Essentia/modelos; adaptación media | Essentia AGPL/comercial; metadata CC BY-NC-SA; dataset declarado no comercial; weights a auditar | **C** |
| FX | movimiento espectral/noise | slopes de centroid/bandwidth/rolloff/flatness y flux direccional; 20–100 ms | flux/log-mel parciales ya existen; faltan slopes/noise ratio | stack local; sin weights | **A** |
| FX | transient/envelope asymmetry | onset/flux/LF flux + ataque/decay/reverse shape; 20–100 ms | onset/flux existen; falta envelope asymmetry | stack local; sin weights | **B** |
| Source | synth/piano stems | ningún checkpoint concreto ya auditado en el repo | requeriría candidato nuevo | desconocidas | **D** |

## Shortlist congelada para smoke

- **Melody (máximo 2):** Basic Pitch mediante `note_events`; Melodia mediante
  F0+confidence raw.
- **Harmony (máximo 2):** familia MIR local harmonic/chroma+sustain;
  htdemucs_ft OTHER/accompaniment sólo como evidencia auxiliar.
- **FX (máximo 2):** movimiento espectral/noise; transient/envelope asymmetry.

## Hallazgos y límites

### Melody no es LEAD

Basic Pitch hace transcripción polifónica instrument-agnostic; Melodia estima
pitch predominante; JDC estima singing melody. Los tres pueden evidenciar
actividad, continuidad y saliencia melódica, pero no prueban rol foreground. Un
smoke debe separar `lead claro`, `pad/arpegio sin lead`, `bass tonal`, `vocal` y
`PAD+LEAD`.

Basic Pitch 0.4.0 tiene un issue upstream abierto sobre drift acumulativo si se
interpreta el índice de sus matrices frame-level concatenadas como tiempo. Según
el reporte, los `note_events` temporizados no están afectados. Por eso sólo éstos
entran al primer smoke; cualquier raw mapping deberá reconstruirse por ventanas y
validarse contra audio/playhead.

### Harmony reutilizable

El repo ya tiene HPSS harmonic, chroma STFT beat-sync, embeddings/SSM/novelty
armónica, harmonic chroma change, log-mel novelty, spectral flux y onset evidence.
La familia A deberá exponer raw inspeccionable de energía armónica, estabilidad y
persistencia tonal, sustain y escasez de ataques. No debe reducirse a “chroma alto”.

OTHER o un residual tras Vocal/Drums/Bass es heterogéneo y acumula bleed. Puede
limpiar fuentes para extraer features, pero nunca se renombrará PAD ni será GT.

MTG-Jamendo aporta tags instrumentales, no roles funcionales. Aunque synth,
keyboard, strings o piano puedan ser auxiliares, un tagger no demuestra PAD/LEAD,
su resolución temporal debe validarse y la cadena legal impide priorizarlo ahora.

### Cobertura FX existente

- **Riser:** hay flux/energy; faltan slopes robustos, continuidad ascendente y duración.
- **Impact:** hay broadband/percussive onset y LF/fullband flux; falta ataque+decay
  y discriminar kick/crash/fill.
- **Sweep/noise:** hay log-mel/flux; faltan noise ratio y slopes de
  flatness/centroid/bandwidth/rolloff.
- **Reverse:** no hay señal explícita; falta asimetría crescendo→corte frente a
  ataque→decay.

Son familias de evidencia, no clasificadores. Structure puede dar contexto más
adelante, pero una boundary no define FX.

## Primer POC recomendado

**Harmony MIR smoke, audio-only, development:** congelar raw de harmonic energy,
chroma stability/persistence, sustain y onset sparsity sobre pocas ventanas ya
contaminadas con tres casos fijados antes de medir: pad claro, pad ausente y
PAD+LEAD. No fusionar, no buscar threshold y no crear `pad_probability`. Es la
opción de menor adaptación y sin checkpoint nuevo. Fast-fail si sigue sobre todo
lead, reverb, bass o loudness en lugar de cama armónica sostenida.

## Fuentes primarias auditadas

README/código/issues de Spotify Basic Pitch; documentación y licencia de
Essentia; README de `keums/melodyExtraction_JDC`; matriz de checkpoints de
`Sonata165/LeadInstrumentDetection`; README y términos de MTG-Jamendo.

Estado: **AUDIT COMPLETE / NO INFERENCE**.

## Melody POC 1 — Deep Salience y Melodic SegNet

### Deep Salience

- Repo/revisión: `rabitt/ismir2017-deepsalience` @
  `4b2ff4449ee9d4b27b9a116d80a9393f246879a7`.
- Arquitectura: CNN fully-convolutional de seis capas sobre HCQT de seis
  armónicos; salida sigmoid `360 pitch bins × time`.
- Input: mono resampleado a 22050 Hz; HCQT 6 octavas, 60 bins/octave,
  `hop=256` (11.61 ms), Fmin 32.7 Hz.
- Checkpoint: `predict/weights/melody1.h5`, SHA256
  `7fc1daf6250933f96e5b753dfc8bb830ae7a2711f4883efd653c97b1b21f8e94`;
  publicado dentro del repo. Permite conservar la matriz time×pitch y derivar
  peak, concentración, cantidad efectiva de pitches, continuidad, motion y
  dominance ratio sin entrenar.
- Dataset melody: full mixes y human-labeled Melody 2 de MedleyDB; esto estima
  una melodía predominante que puede cambiar de fuente, no un rol synth-lead.
- Stack upstream: Python 2.7.15, TensorFlow 1.12, Keras 2.0.3. Código MIT;
  licencia separada del checkpoint **UNKNOWN**.
- Reproducibilidad: el checkpoint carga en una recreación fiel con TF 2.21 /
  Keras 3.15, pero TensorFlow moderno no usa CUDA en Windows nativo. Dos intentos
  CPU (32 s y 8 s) excedieron una ventana práctica y se detuvieron sin output
  válido. Requeriría WSL/Linux GPU o un port de modelo; **NO reproducible
  razonablemente para este POC / fast-fail**.

### Melodic SegNet

- Repo/revisión: `bill317996/Melody-extraction-with-melodic-segnet` @
  `6d9d758f167d5fd2b56aa26da0618c4d451896b2`.
- Arquitectura: encoder/decoder SegNet con pooling indices y bottleneck de
  existencia; CFP de tres canales como input.
- Input standard: mono 44100 Hz, hop 256 (5.805 ms), 400 pitch bins de 20–2048
  Hz. También publica fast mode 22050/512, no usado.
- Checkpoint: `MSnet/pretrain_model/MSnet_melody`, SHA256
  `d56d10ede86aaf2053fca10047e0120ccb75b05f7e55f4dcaba90a0b2be159cb`;
  publicado dentro del repo.
- Output real: softmax temporal con **una clase no-melody + 400 bins de pitch**.
  La curva exacta `melody_existence = 1-P(no_melody)` está disponible en el
  forward del checkpoint; el CLI upstream no la exporta porque guarda sólo
  timestamp+F0 argmax. Este POC conserva softmax, bottleneck, times, frequencies
  y curva existence sin threshold.
- Dataset/alcance publicado: general melody sobre MedleyDB y evaluación
  ADC2004/MIREX05/MedleyDB; no está especializado en progressive house ni en rol
  LEAD. Código MIT; licencia separada de weights **UNKNOWN**.
- Stack upstream Python 3.6/PyTorch 0.4.1. Corrió en Python 3.12/PyTorch 2.11 CUDA
  con una corrección NumPy de tipo entero y aliases locales; adaptación pequeña.
- Smoke development: candidato melódico `mean/median/p90 = 0.5846/0.9166/1.0`;
  groove/no-clear-lead `0.00634/0.000050/0.00588`. Separación descriptiva fuerte,
  pendiente de audit humano. **Reproducible SÍ / smoke PASS**.

Artefactos: `output/melody_poc1/`. No se modificó la shortlist de Harmony/FX,
producción, Anchor, Vocal ni Rhythmic Layers.

Audit humano posterior: **PASS claro**; Melodic SegNet queda **STRONG DEVELOPMENT
CANDIDATE / FROZEN PENDING FINAL VALIDATION**. Deep Salience queda **DEFERRED /
NOT WORTH PURSUING NOW** sin más optimización.

PAD POC1 local quedó preparado en `output/pad_poc1/`: tres fragmentos A/B/C,
curvas independientes HPSS/chroma/sustain/onset/flux y Melodic SegNet foreground.
No se inventó fórmula compuesta; chroma persistence fue alta en los tres casos y
no mostró discriminación descriptiva aislada. Pendiente de auditoría humana.

Audit humano PAD POC1: **PASS fuerte A/B/C**. Promoción limitada a la familia
**HARMONIC BACKGROUND EVIDENCE / MIR = STRONG DEVELOPMENT CANDIDATE / FROZEN
PENDING BROADER VALIDATION**. No existe todavía PAD detector/score: `PAD = OPEN /
NOT YET DEFINED`. Se preservan las siete señales individuales y la coexistencia
PAD+Melody; chroma persistence no es discriminante aislada.
