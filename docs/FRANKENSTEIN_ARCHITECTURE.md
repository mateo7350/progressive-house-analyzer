# Frankenstein Architecture — reuse-first

## A. Objetivo del producto

Construir un **DJ Arrangement / Energy / Mixing Assistant** para progressive house que traduzca un track a timing estable, estructura, layers probabilísticos, textura, energía local absoluta, rating global ★1–5, compatibilidad y metadata/cues Rekordbox. Energy, loudness, density, tension, movement y cantidad de elementos son dimensiones distintas. La representación interna es multilabel; colores y cues son una decisión posterior.

## B. Filosofía reuse-first

Para cada capacidad abierta: seleccionar 2–4 soluciones pretrained fuertes; auditar código, weights, licencias y compatibilidad; ejecutar un POC aislado mínimo; medir señal, runtime y coste; descartar pronto; integrar sólo ganadores. Escribir lógica propia donde aporta diferenciación DJ o no existe una pieza suficiente. No entrenar modelos grandes ni construir detectores/UI complejos antes de demostrar señal.

## C–D. Inventario y madurez

| Componente | Estado | Decisión |
|---|---|---|
| LF Clock V1 (src/beat_clock.py) | **A — VALIDADO / CONSERVAR** | Base productiva para BPM, período y continuidad en 4/4 estable. |
| Anchor V2 + Beat This (src/beat_anchor.py) | **A — VALIDADO / CONSERVAR** | Implementado y validado en fresh holdout; no reabrir. |
| Audio loader y loudness | **B — INFRAESTRUCTURA ÚTIL** | Reutilizar como I/O y normalización, no como definición de Energy. |
| Features MIR básicas | **B/C — INFRAESTRUCTURA + RESEARCH** | Conservar descriptores; scores compuestos siguen experimentales. |
| Waveforms BLUE/RGB/3BAND y export | **A/B — CONSERVAR** | Activo de producto; BLUE/PWV4 validada, RGB/PWV4 y 3BAND/PWV6 aproximada. |
| Validación/RE Rekordbox | **B — INFRAESTRUCTURA ÚTIL** | PQTZ/PSSI/ANLZ siempre read-only como teacher/validation. |
| Tests, SHA256, manifests, freeze, dedup y contaminación task-specific | **A/B — CONSERVAR** | Disciplina transversal obligatoria. |
| Global Beat1 selector | **C — EXPERIMENTAL** | 9/14 post-Anchor-V2; provisional, no solved ni productivo. |
| Structure harmonic+timbral | **C — EXPERIMENTAL** | Señal real con recall limitado; baseline para candidatos externos. |
| phrase_analysis.py / grilla regular de 32 beats | **D — REEMPLAZABLE** | Mezcla Beat1 y phrase assumptions; contradice longitudes variables PSSI. |
| Track Energy V3 / Local Energy | **C — EXPERIMENTAL** | Baselines; Energy absoluta cross-track y ★1–5 siguen abiertos. |
| Proxies bass/percussion/density/drive | **C/D — EXPERIMENTAL** | Evidencia auxiliar, no detectores semánticos de layers. |
| keums/SingingVoiceDetection | **B — STRONG DEVELOPMENT CANDIDATE / FROZEN** | Validación humana útil; raw ~50 ms y regiones derivadas congeladas. Pendiente validación final y licencia de weights. No Vocal V1. |
| BS-RoFormer vocal stem | **C — EVIDENCIA AUXILIAR** | Feasibility A; conservar separado, sin fusión y nunca como ground truth. |
| Regla Vocal provisional y review UI | **E — TOOLING TEMPORAL** | No Vocal V1 ni producción; pausar tuning y UI. |
| HTDemucs drums → DrumSep | **C — CANDIDATO AUXILIAR** | Feasibility B para kick/percussion; substems tienen bleed/redundancia. |
| MDX23C DrumSep rhythmic evidence | **B — STRONG DEVELOPMENT CANDIDATE / FROZEN** | KICK y hh/ride/crash/snare/toms validados auditivamente para continuar; sin fórmula PERCUSSION ni Layers V1. |
| htdemucs_ft bass evidence | **B — STRONG DEVELOPMENT CANDIDATE / FROZEN** | BASS validado auditivamente para continuar; checkpoint license UNKNOWN y sin integración productiva. |
| All-In-One actual | **D — REEMPLAZAR/DIFERIR** | Resultado D por stack Windows; reconsiderar sólo aislado en Linux. |
| Scripts debug/autopsy, UIs y environments POC | **E — TOOLING TEMPORAL** | Preservar por reproducibilidad; posible limpieza futura, no borrar ahora. |
| Frontend React actual | **B — REFERENCIA TÉCNICA** | Reutilizar waveform/interacciones; separar del tooling experimental. |

## E. Arquitectura conceptual

    TRACK
      ├─ Timing: LF Clock V1 → Anchor V2 / Beat This
      ├─ Separation evidence: vocal, drums, kick, bass, other
      ├─ Representations: music embeddings, audio-text, MIR
      └─ Structure: pretrained segmentation + novelty/SSM
                             ↓
                   temporal evidence store
              (beat → quadrature → segment/zone)
                             ↓
                      evidence fusion
                             ↓
     kick / bass / percussion / pad / lead / vocal / fx probabilities
                             ↓
     texture → absolute local energy → persistent Energy Zones
                             ↓
     Track Energy ★1–5 → mix compatibility → Rekordbox → Product UI

Cada proveedor externo debe quedar detrás de un adapter con versión, checkpoint/hash, licencia, environment, runtime y outputs tipados. La representación temporal común evita acoplar el producto a un modelo.

La capa de interpretación futura se organiza así:

```text
INTERNAL EVIDENCE
        ↓
LAYER PRESENCE
        ↓
INDIVIDUAL CHARACTERISTICS / ROLE OPEN
        ↓
PAIRWISE + TEXTURE / CONTEXT
        ↓
MIX COMPATIBILITY
        ↓
DJ-RELEVANT COMPRESSION
        ↓
REKORDBOX REPRESENTATION
```

Energy es un eje separado que aporta contexto, no una consecuencia directa de
presencia, prominencia o Texture. `Texture != Energy`. La arquitectura conserva
tres ejes independientes: A) Layer/Role = qué funciones musicales están ocupadas
y qué domina cuando aplica; B) Texture/Density = cuánto espacio perceptual queda;
C) Energy = cuánta intensidad entrega la sección.

### Representación interna y Memory Cues

`INTERNAL REPRESENTATION != MEMORY CUE REPRESENTATION`.

La representación interna debe conservar evidencia rica, temporal y multilabel:
Kick, Bass, Hi-Hats, Percussion Components, Harmonic Background, Melody/Lead,
Vocal, FX, Structure, Texture y Energy pueden coexistir. Los Memory Cues son una compresión DJ-relevante posterior, limitada por
un máximo práctico de ocho colores y por la utilidad durante una mezcla; no deben determinar
qué detecta ni qué preserva el sistema.

No se deben usar ocho estados sólo porque existan ocho colores ni asignar un
detector a cada color. Las hipótesis mínimas actuales son Vocal, Melody
Foreground, Harmonic/Atmospheric, Groove/Mix-Friendly, Dense/Busy y
Transition/Change. No son categorías cerradas ni tienen colores asignados.
Kick, Bass, componentes percusivos, Texture numérica, Energy local/global y
subtipos FX permanecen disponibles internamente aunque no reciban color propio.

El criterio principal de esa futura compresión será el riesgo de conflicto entre
tracks. `SAME LAYER != AUTOMATIC COLLISION` no es simétrico entre familias:
Vocal relevante + Vocal relevante implica riesgo muy alto por defecto; Melody
depende principalmente de foreground/background; Harmony permanece abierta y
depende de tonalidad, prominencia, registro/espectro y textura; Kick y Bass son
riesgos same-function rítmico/low-end; Percussion depende de subcapa/contexto;
FX sigue unresolved. Esto es arquitectura conceptual, no reglas productivas.
La prioridad hipotética `Vocal > Melody > Harmonic > Groove` queda registrada sólo
como hipótesis de UX: no es una regla productiva, no fue validada y no se
implementa ahora. Los subtipos FX tampoco necesitan consumir un color individual;
su representación final en cues permanece abierta.

El inventario funcional y las preguntas previas a cualquier mapping se mantienen
en `docs/DJ_LAYER_INFORMATION_ARCHITECTURE.md`. FX queda **OPEN / UNRESOLVED** y
pausado tras POC1 B y POC2 B; no buscar otro detector hasta decidir si su función
DJ debe ser color, categoría `TRANSITION`, cue position/label o contexto de
Structure/Energy.

No existe aún `prominence_score` ni `compatibility_score`. Confidence del
detector, RMS, stem level, melody existence y saliencia espectral son evidencias
heterogéneas; ninguna debe convertirse o combinarse arbitrariamente en rol. En
Melody, `FOREGROUND / BACKGROUND` absoluto queda OPEN porque la escucha aislada
elimina el contexto competitivo. El próximo estudio válido es pairwise y controla
tempo, beat/phase, key, loudness, longitud y timing estructural. El diseño está en
`docs/MELODY_PAIR_COMPATIBILITY_POC.md`.

Corrección vigente para Melody Pair: `GLOBAL KEY COMPATIBILITY != LOCAL
HARMONIC COMPATIBILITY`. Los primeros diez estímulos fallaron el preflight
humano porque key global/Camelot no controlaron acordes ni progresión local. El
pipeline obligatorio es `global key coarse filter -> local harmonic trajectory
-> numeric preflight -> technical preparation -> human harmony preflight`;
sólo `HUMAN_HARMONY_PASS` puede entrar al GT de competencia. Detalle:
`docs/LOCAL_HARMONIC_PREFLIGHT.md`.

## F–G. Problemas abiertos y piezas externas necesarias

| Problema | Pieza externa a buscar |
|---|---|
| Global Beat1 / fase 4/4 | Downbeat/metrical-position pretrained compatible con lattice fija o evidencia fusionable de fase. |
| Structure | Segmentador pretrained moderno o embeddings/SSM robustos sin imponer 32 beats. |
| Vocal semántico | Separación más detector/embedding audio-text que distinga voz relevante de bleed/textura. |
| Kick/Bass/Percussion | Separador especializado o tagging temporal; comparar con LF/transients existentes. |
| Pad/Lead/FX | Embeddings/taggers instrumentales o audio-text con taxonomía adaptable a funciones DJ. |
| Texture/Density | Representación musical más MIR, calibrada separadamente de Energy. |
| Energía local absoluta | Embedding/regressor de arousal/intensity y loudness robusto cross-track. |
| Track Energy ★1–5 | Modelo/ranking pretrained como evidencia, fusionado con agregación estructural DJ. |
| Mix compatibility | Motor propio sobre layers, energía, key/tempo, estructura y contexto DJ. |
| Rekordbox export | Librería madura para metadata, tras auditoría de licencia y seguridad. |

## H. Puntos de fusión

- **Vocal:** stem energy + semantic/audio-text + persistencia + cuadratura.
- **Rhythm layers:** stems drum/kick/bass + LF flux + onsets/transients + tagging.
- **Structure:** embeddings/SSM + novelty armónica/tímbrica + cambios de layers/energía.
- **Energy:** loudness controlada + groove/drive + embeddings arousal/intensity + estructura.
- **Track rating:** distribución de energía y secciones principales, no promedio ingenuo.
- **Compatibility:** colisiones/complementariedad multilabel + energy match + entradas/salidas.

## I. Reglas de licencias

Antes de descargar o ejecutar registrar: nombre/URL; versión/commit; licencia del código; licencia separada de weights; permiso comercial o UNKNOWN; restricciones; arquitectura/framework; mantenimiento; Windows/Python; GPU/VRAM; instalación; rol. UNKNOWN bloquea distribución comercial. La licencia del wrapper no cubre automáticamente los pesos.

## J. Estrategia de evaluación

Problema → shortlist 2–4 → preflight/licencias → POC aislado → output mínimo → señal/runtime → descarte → freeze → holdout nuevo → integración.

Mantener SHA256, development/holdout separados, contaminación task-specific, predicciones congeladas antes de GT, PQTZ/PSSI sólo teacher y ausencia de grid searches masivos. Definir antes qué resultado justifica avanzar y comparar con el baseline vigente.

## K. Research Tooling vs Product Frontend

Research tooling puede ser mínimo y descartable, mostrando internals sólo cuando ayudan a diagnosticar. El Product Frontend es central y propio: waveform Rekordbox-style, playback, secciones/cuadraturas, Energy, layers, cues, entradas/salidas y mixing risk. GT, thresholds, offsets, índices y source flags pertenecen a debug avanzado.

## L. Qué no desarrollar desde cero por ahora

- Beat/downbeat trackers completos.
- Separadores o grandes modelos de embeddings.
- Segmentadores end-to-end.
- Clasificadores complejos de layers sin probar pretrained evidence.
- Taxonomías instrumentales basadas sólo en thresholds artesanales.
- Un modelo grande de Energy antes de validar representaciones.
- Más UI de Vocal o tuning de su regla provisional.

La lógica propia prioritaria es integración temporal, fusión, semántica DJ, Energy/zones, compatibility, Rekordbox y UX final.

## M. Próximos POCs recomendados

1. **Melody Pair Compatibility:** audit humano listo en `output/melody_pair_gt/`: 10 pares development, A/B/A+B y labels `COMPATIBLE / CONFLICT / AMBIGUOUS / INVALID_PAIR`. Próximo paso: completar y congelar el CSV humano; no calcular features ni scores antes de ese freeze.
2. **Music representation bake-off:** 2–3 embeddings pretrained; medir estabilidad temporal y utilidad común para layers/structure/energy.
3. **Structure external baseline:** un segmentador viable más embedding+SSM contra harmonic+timbral, con PSSI read-only.
4. **Energy representation:** evidencia pretrained de arousal/intensity contra Track Energy V3 y ranking humano, sin calibrar aún ★1–5.

Vocal queda temporalmente cerrado como candidato fuerte de desarrollo: no ajustar threshold, persistencia o post-procesado, no fusionar BS-RoFormer y no usar fresh holdout hasta reabrir formalmente la validación final.

No implementar hasta recibir y auditar candidatos concretos.
