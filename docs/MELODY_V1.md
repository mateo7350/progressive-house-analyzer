# Melody V1 — Melodía en lugar de Armonía (alcance: librería «Prueba Melodía»)

Decisiones del usuario, 2026-10-01. Implementado el mismo día con alcance limitado: **solo los temas con evidencia de
melodía guardada** (hoy, los 30 de la librería «Prueba Melodía») usan Melodía. Todo tema sin esa evidencia sigue con
Armonía (H) exactamente como antes, sin ningún cambio de cue, color ni huella de decisión.

## Evidencia: Melodic SegNet

`scripts/product/melody_segnet_v1.py` corre el checkpoint congelado `MSnet_melody`
(`experiments/third_party/melodic-segnet`, SHA256 `d56d10ed…be159cb`) con el preprocesado oficial
(`cfp_process`, 44.1 kHz, hop 256). Decisión por cuadro: `argmax(clase) != 0` (clase 0 = sin melodía), sin umbral
de probabilidad. Guarda por tema `output/melody_bars_v1/<key>.json`: fracción de cuadros con melodía en cada uno de
los 8 compases de cada cuadratura, nota mediana (Hz) y proporción de cuadros en la nota más frecuente (±1 semitono).

- CFP en bloques de 15 s con margen de 2048 muestras y la normalización global oficial aplicada una sola vez:
  idéntico al cálculo oficial de tema completo (diferencia máx. 2.2e-16, decisiones 100 % iguales), que necesita
  decenas de GB para un tema de 7 minutos.
- MP3: mismo decodificador pydub/ffmpeg que el original, en memoria (el original deja abierto el archivo temporal
  en Windows y falla).
- Runtime: `.venv-vocal-separation` (torch + CUDA). ~3.5–4 min por tema; ~4 GB de RAM por worker.

```
.venv-vocal-separation/Scripts/python.exe scripts/product/melody_segnet_v1.py --library "Prueba Melodía" --workers 3
```

## Regla congelada (`scripts/product/melody_rule_v1.py`)

| Paso | Regla |
|---|---|
| Compás con melodía | ≥ 10 % de sus cuadros con melodía |
| Relleno de compases | huecos de 1–2 compases entre compases con melodía (también entre cuadraturas) |
| Cuadratura M=1 | ≥ 4 de 8 compases con melodía tras el relleno |
| Hueco (1 cuadratura M=0 entre M=1) | se rellena, **salvo** que Ritmo o Voz cambien al entrar o salir (posible break real); Armonía no cuenta |
| Isla (1 cuadratura M=1 entre M=0, no en los bordes) | **se conserva**, con bandera «Evidencia breve» |

Validada a ciegas en 26 temas sin reajustar parámetros; la escucha confirmó islas reales (YOTTO – Flares 1:50,
Henry Saiz – Madre Noche 1:16), por eso no se fusionan.

### Banderas de revisión (no bloquean, piden aprobación)

- **`MELODY_CONFUSION` «Posible confusión de melodía»** (cuadraturas M=1): nota mediana < 180 Hz (*grave*),
  ≥ 70 % de los cuadros en la misma nota ±1 semitono (*nota fija*), o < 4 compases propios (*débil*), salvo un
  hueco rellenado (es continuidad, no evidencia propia).
- **`MELODY_BRIEF` «Evidencia breve de melodía»**: cada isla, ampliada a las cuadraturas vecinas con 1–3 compases
  de evidencia propia (falsos negativos del modelo junto a una detección real), para escuchar la ventana completa.

## Colores (`src/rekordbox_memorycue_colors.py`)

Dos tablas. Una cue de un tema con melodía lleva `state_scheme: "MVR"` (bits Melodía-Voz-Ritmo); sin ese campo es
H/V/R y usa la tabla de siempre.

| Bits | H/V/R (sin melodía, sin cambios) | M/V/R (Melody V1) |
|---|---|---|
| 000 | Verde | Verde |
| 001 | Aguamarina | Aguamarina |
| 100 | Amarillo (solo Armonía) | Amarillo (solo Melodía) |
| 101 | Azul | Azul |
| 010 | Rosa | Rosa |
| 011 | **Naranja** (Voz+Ritmo) | **Morado** (Voz+Ritmo) |
| 110 | **Morado** (Armonía+Voz) | **Naranja** (Melodía+Voz) |
| 111 | Rojo | Rojo |

El comentario escrito en Rekordbox sigue siendo `PHA <bits>`; el color sale de la tabla del esquema de la cue.

## Dónde entra el fallback

- `vocal_questions._with_melody`: el contexto de un tema lleva `melody` solo si existe
  `output/melody_bars_v1/<key>.json` para esa misma grilla de cuadraturas.
- `vocal_questions.cues_from_bits`: con `melody` → M/V/R + tabla de Melodía + protección; sin `melody` → el mismo
  código H/V/R de antes.
- `review_api._with_rhythm_rule`: un plan con contexto de melodía rearma sus cues desde ese contexto. Un plan *dev*
  (Rezident) usa, solo para melodía, el contexto de la librería vieja con su mismo ContentID; las preguntas de voz
  siguen ignorando los planes dev.
- `review_decisions.fingerprint`: las cues M/V/R agregan su esquema a la huella (los mismos bits significan otro
  estado y color), así una decisión tomada sobre la propuesta H/V/R queda «Decisión vieja». Las cues H/V/R tienen la
  huella de siempre.

## Compresión (`src/memory_cue_projection.py`)

`project_state_runs` nunca omite un tramo marcado `protected` (cuadraturas «Evidencia breve»), igual que ya no
omite cambios de Voz. **El límite sigue en 10.**

## Pendiente (no implementado, no aprobado)

- **Límite de cues de contenido 10 → 9**, junto con el **cue obligatorio en el primer beat** (ocupa el décimo lugar).
  Capas a cambiar: `src/memory_cue_projection.py` (`> 10`), `analyze_new_library_track_v1.py`
  (`MAX_CUES_BEFORE_MANUAL_REVIEW`), `review_flags.py` (`CUE_LIMIT`), `reviewLogic.ts` (`suggestedCueTrim(limit)`
  y la etiqueta «Más de 10 cues»). La escritura (`rekordbox_sync.MAX_MEMORY_CUES`) queda en 10 si el cue del
  inicio se escribe como una cue más contada ahí.
- Melodía para temas fuera de «Prueba Melodía» (librería nueva): correr `melody_segnet_v1.py` con `--keys`.
