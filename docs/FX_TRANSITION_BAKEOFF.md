# FX / Transition Bake-off

## Objetivo operacional

Construir evidencia temporal audio-only para responder:

> ¿Hay ahora un efecto diseñado principalmente para preparar, señalar o enfatizar
> una transición relevante para el DJ?

La salida futura será multilabel y temporal. `FX presence != Energy`, una
boundary estructural no implica FX y un crash/fill ordinario no debe volverse
automáticamente `IMPACT`. POC1 será sólo evidencia física local, sin clasificador,
threshold productivo, fusión ni nuevo modelo.

## Tipos de FX

### RISER / UPLIFTER

Trayectoria sostenida hacia arriba o hacia mayor tensión: crecimiento de
brightness/HF, energía, ruido ancho, pitch o flux. Debe diferenciarse de un lead
ascendente, automation normal de filtro, crescendo musical y aumento general de
Energy.

### DOWNLIFTER

Trayectoria inversa: caída sostenida de brightness/HF y/o energía, frecuentemente
con decay. Debe diferenciarse de un simple corte de arreglo, fade-out, low-pass de
un instrumento o caída de Energy sin efecto dedicado.

### IMPACT

Ataque broadband prominente seguido por decay. Puede ser tonal o noise-like. Debe
distinguirse de kick, snare, crash, clap, fill y onset estructural ordinario.

### SWEEP / NOISE SWEEP

Contenido broadband/noise-like con movimiento espectral sostenido, ascendente o
descendente. White noise estable, ambience y reverb tail no cuentan por sí solos.

### REVERSE / BUILD-UP EFFECT

Envolvente asimétrica con crecimiento previo hacia un transient/cut o secuencia
de acumulación claramente direccional. Debe distinguirse de sustain normal,
sidechain pumping y crescendos de instrumentos.

## Inventario local reutilizable

Disponible sin instalar:

- `compute_rms`: envolvente RMS.
- `compute_onset_strength`: onset broadband.
- `compute_spectral_centroid`: brightness instantánea.
- `compute_spectral_flux`: cambio espectral frame-to-frame.
- transient evidence/crest y sparsity existentes en `src/features.py`.
- broadband/percussive onset, LF flux y LF derivative usados por los estudios de
  Anchor.
- HPSS, harmonic/percussive magnitudes y harmonic positive flux de PAD POC1.
- beat lattice estable sólo para agregación posterior; no define eventos FX.

Trivial de incorporar en experimento aislado:

- high-frequency energy y su pendiente;
- spectral bandwidth, rolloff y flatness;
- broadband/noise ratio;
- pendientes robustas y consistencia de dirección en ventanas temporales;
- peak/crest de waveform o RMS;
- decay posterior y ratios pre/post;
- attack/decay asymmetry y crecimiento pre-transient.

Gaps reales: no existen todavía trajectories robustas, detector de decay,
envelope asymmetry ni separación de transients FX frente a drums/crashes.

## Diseño propuesto — FX POC1

### Dataset

Seleccionar antes de calcular features cinco fragmentos development contaminados
y auditivamente inequívocos:

1. riser/uplifter;
2. downlifter;
3. impact;
4. sweep o reverse/build-up;
5. control negativo con transición/arreglo pero sin FX dedicado.

Si un mismo fragmento contiene dos tipos, conservar ambas descripciones; no
forzar exclusividad. No usar fresh holdout, PQTZ/PSSI ni labels como inputs.

### Raw frame-level evidence

Configuración única predeclarada, por ejemplo 44.1 kHz, STFT 2048/hop 512:

- RMS y pendiente;
- centroid, bandwidth, rolloff y sus pendientes;
- HF energy ratio y pendiente;
- flatness/noise ratio;
- positive/negative spectral flux;
- onset strength y waveform/RMS crest;
- curvas pre-transient growth y post-transient decay;
- envelope attack/decay asymmetry.

Preservar cada curva y tiempo nativo. Las pendientes se calcularán sobre una sola
duración diagnóstica fijada antes de inspeccionar resultados; no grid search.

### Vista humana

HTML read-only con master, waveform/playhead, eventos candidatos conocidos sólo
como títulos de fragmento y curvas físicas agrupadas por `trajectory`, `noise`
y `transient/envelope`. Click para seek; sin annotation tool ni score final.

### PASS

- riser y downlifter muestran dirección opuesta coherente durante el evento;
- impact produce ataque+crest+decay localizado, no una región larga;
- sweep/reverse exhibe movimiento o asimetría temporal relevante;
- el control negativo no replica el mismo patrón completo;
- las curvas ayudan al usuario a ubicar el FX y diferenciarlo de Energy,
  drums y una boundary desnuda.

### FAIL / fast-fail

- las curvas responden principalmente a loudness/Energy;
- todo crash/kick/fill aparece como impact indistinguible;
- centroid/HF siguen cualquier filtro o lead sin relación con FX;
- no hay dirección temporal estable entre positivos y control;
- sólo funciona inventando muchos thresholds, pesos o excepciones.

No se creará `fx_probability`, detector final ni mapping beat/quadrature antes de
un PASS descriptivo.

## Segunda etapa: PretrainedSED / BEATs Strong

`PretrainedSED / BEATs Strong` queda como candidato externo suministrado para una
segunda etapa, no como dependencia seleccionada. Antes de usarlo deberá auditarse
el repositorio exacto, revisión, checkpoint/hash, taxonomía de eventos, resolución,
datasets, licencias de código/weights y uso comercial.

Sólo se justifica escalar si POC1 demuestra una de estas carencias concretas:

- las features físicas localizan movimiento/transients pero no distinguen FX de
  drums, leads o cambios de arreglo;
- la combinación de trajectory/noise/envelope no separa el control negativo;
- falta semántica de evento pese a una localización temporal útil.

El candidato SED deberá tener tags realmente cercanos a riser, impact, sweep,
reverse o transition; un embedding BEATs genérico sin head/checkpoint inferible y
tags pertinentes no alcanza. No instalar ni ejecutar todavía.

## POC1 ejecutado

Se ejecutó una única configuración sobre cinco fragmentos development
preseleccionados: candidatos a riser, impact, downlifter/sweep y reverse/build-up,
más un control negativo de groove estable. Las categorías son prompts para el
audit humano, no ground truth. Todas las curvas frame-level y sus timestamps se
preservan en `output/fx_poc1/raw/`; no se creó `FX_SCORE`.

Configuración congelada: mono 44.1 kHz, STFT 2048/hop 512, una sola ventana de
trayectoria/envelope de 2.0 s, HF por encima de 6 kHz y LF hasta 180 Hz. Se
guardaron RMS/nivel y slope, onset, centroid/bandwidth/rolloff, centroid slope,
HF ratio/slope, flatness, flux positivo/negativo, HPSS harmonic/percussive,
crest, LF flux, pre-rise, post-decay y spectral motion sostenido.

Resultado físico descriptivo:

- el caso reverse/build-up mostró la asimetría más clara: +5.23 dB/s de pre-rise
  antes del onset principal y +0.67 dB/s de decay posterior;
- el candidato falling sweep localizó onset y caída de centroid próximos en el
  tiempo (8.63 y 9.23 s relativos);
- el candidato impact localizó un onset fuerte cerca de 20.19 s, pero no produjo
  un decay positivo limpio en ese máximo;
- el control negativo produjo los mayores extrema de onset, crest, flux positivo
  y LF flux del conjunto, exponiendo confusión severa con groove/drums/fills.

Clasificación POC1: **B — LOCALIZE EVENTS BUT CANNOT DISTINGUISH SEMANTICS**.
Las features físicas sí exponen trayectorias y eventos localizados, pero sus
extrema no separan por sí solos FX de actividad musical ordinaria. El HTML queda
pendiente de audit auditivo para confirmar cada categoría o marcarla
`NOT EVALUATED`.

### Cierre del audit humano POC1

- Neurotransmitter / Riser-Uplifter: **PASS**.
- Deadly Valentine / Impact: **PASS**.
- Quantum Touch / Downlifter-Sweep: **PASS**.
- Lane 8 / Reverse-Build-up: **AMBIGUOUS / NOT SUITABLE FOR CONFIRMED REVERSE HUMAN AUDIT**. No se
  pudo identificar un evento inequívoco y no debe reinterpretarse como PASS.
- Dixieland / Negative Groove Control: **PASS**.

La clasificación global no cambia: **B — LOCALIZE EVENTS BUT CANNOT DISTINGUISH
SEMANTICS**. Estado: **POC1 COMPLETE / HUMAN AUDIT CLOSED / RESULT B**.

## POC2 ejecutado — PretrainedSED / BEATs Strong

Auditoría exacta: `fschmid56/PretrainedSED` revision
`1aa47e482f7e89904cba2338999345025d8b4e36`; checkpoint publicado
`BEATs_strong_1.pt`, SHA256
`db13a79ae90a0cfd0f9911a6a1d8cdb89324322bee642dcfe32de022123b8b54`.
Código MIT; licencia separada de weights **UNKNOWN**. La arquitectura es BEATs
de 12 capas con head lineal AudioSet Strong de 447 clases; recibe 16 kHz en
chunks de 10 s y devuelve frames cada 40 ms.

Fast-fail: **PASS LIMITED**. La taxonomía contiene `Generic impact sounds`,
`Sound effect`, `Whoosh, swoosh, swish`, `Boom`, `Burst, pop`, `Explosion`,
`Hiss`, `White noise, pink noise` y `Reverberation`, pero no clases directas de
riser, downlifter o reverse.

Se ejecutó una única inferencia raw en GPU sobre los tres positivos PASS y el
control negativo; Lane 8 quedó excluido. Se preservaron las 447 probabilidades
por frame sin threshold, smoothing, score FX global ni fusión. `Sound effect`
resultó mayor en promedio y máximo en los tres positivos que en el negativo,
pero con scores bajos y sin semántica de subtipo. `Generic impact sounds` falló
el contraste: el máximo del groove negativo (0.0447) superó al del impacto
confirmado (0.0139). `Whoosh` fue casi cero, y los máximos semánticos no se
alinearon consistentemente con los eventos físicos POC1.

Clasificación final POC2: **B — SOME USEFUL SIGNAL BUT INSUFFICIENT**. Estado:
**POC2 CLOSED / FX OPEN / UNRESOLVED**. FX no queda congelado; el HTML y los raw
son evidencia experimental, no una evaluación ni herramienta productiva. No
corresponde tunear thresholds, fusionar BEATs con las features físicas, buscar
otro modelo FX ni gastar fresh holdout. La investigación FX queda pausada.

POC1 physical features y POC2 semantic outputs se preservan por separado. La
función DJ `TRANSITION / CHANGE` puede resultar más útil que una taxonomía fina,
pero su representación mediante color, cue position/label o contexto de
Structure/Energy sigue abierta. Ver `docs/DJ_LAYER_INFORMATION_ARCHITECTURE.md`.
