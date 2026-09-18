# DJ Layer Information Architecture

## Objetivo

Separar tres niveles que no deben colapsarse:

1. **Internal Evidence:** evidencia temporal rica, raw o derivada, que el sistema conserva aunque nunca se muestre directamente.
2. **DJ Decision Variable:** traducción funcional que ayuda a decidir qué puede mezclarse encima y qué colisión puede ocurrir.
3. **Rekordbox Representation:** compresión visual posterior mediante posición, label, color, waveform/overlay, estructura, Energy o detalle auxiliar.

`INTERNAL REPRESENTATION != MEMORY CUE REPRESENTATION`. Una capa detectada no implica un color. Este documento es inventario conceptual; no congela categorías, prioridades, colores ni reglas de coexistencia.

`SAME LAYER != AUTOMATIC COLLISION` sigue siendo el principio general, pero no
se aplica de manera simétrica a todas las familias. Presencia, características
individuales y compatibilidad son niveles separados y cada familia tiene una
lógica de conflicto distinta. En particular, dos instancias independientes de
`VOCAL_RELEVANT_FOR_MIXING` implican riesgo muy alto por defecto. Para Melody,
la auditoría aislada mostró que `FOREGROUND / BACKGROUND` no es todavía una
propiedad absoluta fiable: la competencia debe estudiarse en contexto pairwise.
Harmony permanece contextual y abierta.

## Pipeline conceptual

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

Energy permanece como eje paralelo: puede aportar contexto a compatibilidad y
compresión, pero no se deriva automáticamente de presencia/prominencia ni se
confunde con Texture.

## Tres ejes independientes

- **Layer / Role:** qué ocupa funciones musicales relevantes y, cuando aplica,
  qué elemento domina.
- **Texture / Density:** cuánto espacio perceptual queda disponible.
- **Energy:** cuánta intensidad entrega la sección.

No deben fusionarse conceptualmente. Una sección puede ser poco densa pero
energética, densa pero tranquila, melódica y poco densa, o vocal y energética.

## Compatibilidad por familia

No existe una regla universal de colisión:

| Familia | Modelo conceptual de compatibilidad |
|---|---|
| Vocal | `VOCAL_RELEVANT_FOR_MIXING + VOCAL_RELEVANT_FOR_MIXING` = riesgo muy alto por defecto. No se prioriza un eje Vocal background/foreground porque el detector ya intenta excluir voz irrelevante para la mezcla. |
| Melody | Competencia/compatibilidad pairwise. Las categorías foreground/background absolutas quedan OPEN: un par puede coexistir, competir o depender del contexto aun cuando ambos clips aislados parezcan prominentes. |
| Harmony / Atmosphere | Conflicto abierto y multidimensional: tonalidad, prominencia, registro/espectro, textura y densidad. Dos pads suaves pueden convivir; dos atmósferas grandes o armonías tonalmente incompatibles pueden competir. |
| Kick | Riesgo rítmico/low-end por compartir función. No es todavía una regla productiva. |
| Bass | Riesgo low-end por compartir función. No es todavía una regla productiva. |
| Percussion | Depende de subcapa, contexto y densidad; no se reduce a presencia agregada. |
| FX | OPEN: evidencia de transición, sin modelo de compatibilidad congelado. |

## Compresión a Memory Cues

Rekordbox ofrece un máximo práctico de ocho colores, pero no es obligatorio
usarlos todos ni corresponde asignar `un detector = un color`. El objetivo es
el menor número de estados que preserve la información necesaria para responder
rápidamente: “¿qué necesito saber de esta sección antes de superponer otro
track?”.

Hipótesis actuales —no categorías cerradas ni colores asignados—:

- Vocal
- Melody Foreground
- Harmonic / Atmospheric
- Groove / Mix-Friendly
- Dense / Busy
- Transition / Change

Un intervalo puede preservar internamente Vocal, Melody, Harmony, Kick, Bass,
Percussion, FX, Texture y Energy, aunque la representación Rekordbox muestre sólo
la advertencia más relevante. Ejemplos conceptuales: Kick+Bass+Hats+Vocal podría
comprimirse a Vocal; Kick+Bass+Hats a Groove/Mix-Friendly; Kick+Bass+Pad+Melody
Foreground a Melody; una ocupación extrema podría justificar Dense. No existe
aún prioridad implementada ni mapping de colores.

## Tabla de decisión conceptual

| Signal | DJ Meaning | Internal only? | Memory-Cue candidate? | Compatibility role | Current technical status |
|---|---|---|---|---|---|
| Vocal | Voz humana relevante para una decisión de mezcla | No; conservar también raw internamente | **Sí, candidato fuerte** | Occupancy conflict muy sensible; doble vocal relevante = riesgo muy alto por defecto | keums/SingingVoiceDetection strong development candidate congelado; no Vocal V1 |
| Melody | Actividad melódica y, todavía por resolver, si ocupa foreground | No | **Sí, especialmente Melody Foreground** | Conflicto de prominencia/rol | Melodic SegNet strong development candidate congelado; presencia no equivale a LEAD |
| Harmony | Cama o contenido armónico/atmosférico | No | **Posible** | Tonalidad + prominencia + registro/espectro + textura | Evidencia MIR congelada; PAD final y compatibilidad OPEN |
| Kick | Pulso principal activo/retirado/filtrado | **Probablemente sí como detalle individual** | No individual; podría alimentar Groove/Rhythmic Core | Same-function rhythmic/low-end risk | MDX23C DrumSep candidate congelado; no Layer V1 |
| Bass | Bassline/sub y ocupación grave | **Probablemente sí como detalle individual** | No individual; podría alimentar Groove/Low-End | Same-function low-end risk | htdemucs_ft candidate congelado; no Layer V1 |
| Percussion | Groove, fills, movimiento y ocupación rítmica | **Sí por subcomponentes** | Posible sólo agregada dentro de Groove/Dense | Depende de sublayer, contexto y densidad | Componentes DrumSep congelados; sin fórmula PERCUSSION |
| FX | Evidencia puntual de cambio/transición | Raw y subtipo probablemente sí | **Posible como Transition/Change**, quizá por posición/label | Contextual; no ocupación persistente resuelta | OPEN/UNRESOLVED; POC1 B y POC2 B preservados |
| Texture | Espacio perceptual disponible / densidad del arreglo | **Sí como valor detallado** | Posible como `Dense/Busy`, no decidido | Modula compatibilidad sin ser una capa | OPEN; debe calibrarse separada de Energy |
| Local Energy | Intensidad local comparable entre tracks | **Sí como eje/overlay separado** | No asumir color de Memory Cue | Energy mismatch, separado de layer collision | Baseline research; absoluto cross-track no resuelto |
| Global Track Energy | Posición global aproximada en el arco del set | No: metadata track-level | No como cue temporal; salida ★1–5 | Selección global, no colisión temporal directa | Obligatorio; Track Energy V3 no final |
| Structure | Dónde cambia el arreglo y qué zonas son accionables | No | Posible mediante posición/label/división, no necesariamente color | Alineación contextual de entradas/salidas | Baseline harmonic+timbral experimental, recall limitado |

Timing estable (`LF Clock V1 → Anchor V2`) es infraestructura transversal ya validada. Sostiene posiciones y alineación, pero no constituye una layer ni consume una categoría visual.

## Variables DJ de alto nivel candidatas

Estas variables son propuestas de diseño, no detectores ni categorías finales:

- **Vocal Occupancy:** hay voz relevante; evitar o gestionar otra voz.
- **Melodic Occupancy:** hay melodía relevante; su riesgo de coexistencia no se infiere todavía desde foreground/background absoluto y requiere contexto pairwise.
- **Harmonic Occupancy:** existe fondo armónico importante; evaluar key, complementariedad y densidad tonal.
- **Rhythmic Core:** Kick/Bass/groove dominan la zona y requieren gestión del low-end, aunque sus evidencias internas permanezcan separadas.
- **Mix-Friendly Space:** no hay Vocal ni Melody foreground importantes y existe espacio perceptual para introducir material. No significa silencio, baja Energy ni compatibilidad garantizada.
- **Transition Event:** existe evidencia de cambio por FX, estructura o movimiento de Energy; no exige clasificar riser/reverse/impact/sweep/downlifter.

Las candidatas con mayor necesidad de lectura instantánea son Vocal Occupancy, Melodic Occupancy, Structure/posiciones de mezcla y Energy local. Harmonic Occupancy puede ser inmediata o contextual. Rhythmic Core, Texture y Transition pueden expresarse mediante overlays, labels o posiciones sin color dedicado.

## Coexistencia y prioridad de conflicto

La hipótesis UX actual es `VOCAL > MELODY > HARMONIC > RHYTHMIC/GROOVE`, pero no es una jerarquía productiva. Su función es impedir que capas energéticamente dominantes oculten información conflictiva: `Kick + Bass + Vocal` debe conservar Vocal visible; `Kick + Bass + Pad + Lead` probablemente debe hacer visible Melody. Todas las capas siguen almacenadas internamente.

Corrección metodológica vigente: escuchar un fragmento aislado elimina la
competencia y puede hacer que casi toda melodía perceptible parezca foreground.
Por eso no se deriva riesgo fuerte de dos labels absolutos. La pregunta útil es
si A y B, técnicamente alineados, pueden coexistir sin competir demasiado. Esta
lógica no se traslada a Vocal: si ambos contenidos ya cumplen
`VOCAL_RELEVANT_FOR_MIXING`, el riesgo es muy alto por defecto. Harmony tampoco
hereda una regla binaria: dos fondos tenues pueden convivir y dos elementos
incompatibles tonal o espectralmente pueden competir.

Principales riesgos a representar o calcular:

- Vocal relevante + Vocal relevante: riesgo muy alto por defecto por competencia
  semántica/perceptual.
- Lead/Melody + Lead/Melody: competencia foreground.
- Bass + Bass: acumulación y conflicto low-end.
- Kick + Kick: superposición de transientes/pulso, normalmente gestionable.
- Harmonic + Harmonic: puede ser conflicto o complemento; depende de key, voicing, movimiento y densidad.
- Texture densa + Texture densa y Energy mismatch: problemas distintos de la mera presencia de una capa.

Antes de formular la pregunta pairwise debe controlarse otro confusor:
`GLOBAL KEY COMPATIBILITY != LOCAL HARMONIC COMPATIBILITY`. Key/Camelot global
sólo filtra candidatos; la armonía de los fragmentos exactos requiere trayectoria
local y un `HUMAN_HARMONY_PASS`. Sin ese gate, un choque tonal no es evidencia de
competencia melódica.

## Casos especiales

### Kick y Bass

Ambos deben permanecer como evidencias independientes porque sus riesgos, entradas/cortes y acciones de EQ no son iguales. Sin embargo, gastar dos colores puede duplicar información que el DJ ya percibe en waveform y low-end. La opción más prometedora para estudiar es una variable visible `Rhythmic Core` o riesgo `Low-End Occupancy`, manteniendo Kick/Bass separados en detalle interno. No se elige todavía entre color, overlay, label o tooltip.

### FX

POC1 y POC2 no justifican clasificación fina ni color propio. Las cuatro opciones siguen abiertas: color FX, categoría compartida `TRANSITION`, cue position/label, o integración contextual con Structure/Energy. Con la evidencia actual, la representación menos costosa y más alineada con la función DJ parece una marca de `TRANSITION / CHANGE`, pero esto es una hipótesis de producto, no una decisión.

## Preguntas abiertas antes del mapping

1. ¿Cuántos estados puede leer de forma fiable un DJ en cabina sin sobrecarga?
2. ¿Color debe expresar ocupación dominante, riesgo principal o función de mezcla?
3. ¿Cómo mostrar coexistencia Vocal+Melody o Melody+Harmony sin perder capas?
4. ¿`Mix-Friendly Space` debe inferirse por ausencia/persistencia o validarse directamente mediante decisiones humanas de mezcla?
5. ¿Kick/Bass necesitan indicador conjunto low-end, detalle separado o ninguno?
6. ¿Transition debe provenir de FX, Structure, Energy movement o una fusión futura, y qué evidencia humana la valida?
7. ¿Qué información pertenece al color, al label, a la posición, al waveform o sólo al motor de compatibility?
8. ¿Cómo representar confidence/ambigüedad sin contaminar la lectura rápida?

No implementar UI, cues, colores, thresholds ni reglas de prioridad hasta resolver estas preguntas con un protocolo de producto explícito.

## Auditoría de evidencia actual para prominencia

| Familia | A) Evidencia de presencia disponible | B) Potencialmente útil para prominencia | C) Definitivamente insuficiente por sí sola |
|---|---|---|---|
| Melody / Melodic SegNet | `melody_existence=1-P(no_melody)`, softmax temporal no-melody+400 pitch bins y F0/argmax | Persistencia, continuidad de contorno, concentración/distribución de pitch y bottleneck podrían aportar saliencia relativa | `melody_existence`, F0 o bottleneck no están calibrados como foreground/background ni como rol LEAD; también pueden responder a vocal, bass o pad |
| Vocal / SingingVoiceDetection | `vocal_score` raw ~50 ms y regiones temporales derivadas/persistencia | Duración, continuidad y contraste temporal; en una fusión separada, ratios de nivel del stem BS-RoFormer podrían aportar dominancia relativa | Probabilidad/persistencia indican actividad vocal, no si es voz principal, chop tenue, backing o conflicto perceptual; BS-RoFormer tiene bleed y no es GT |
| Harmonic Background MIR | Energía armónica, HPSS harmonic/mixture ratio, sustain, harmonic flux, chroma persistence y melody existence paralela | Nivel relativo, sustain, estabilidad y contraste con foreground melódico podrían ayudar a distinguir cama frente a elemento dominante | Energía/ratio altos no demuestran rol; chroma persistence quedó casi saturada y ninguna curva individual define PAD o prominencia |
| Rhythmic layers | Stems separados de Kick/Bass/hh/ride/crash/snare/toms, actividad temporal y vistas beat/cuadratura | Nivel relativo stem/mixture, continuidad, ocupación y contraste entre capas podrían describir dominio del Rhythmic Core | RMS, stem level o actividad aislados dependen del mastering, bleed y separación; no demuestran prominencia perceptual ni riesgo de mezcla |

No crear un `prominence_score` combinando confidence, RMS, stem level, melody
existence o features espectrales. Esas magnitudes tienen escalas y semánticas
distintas y requieren ground truth humano de rol antes de cualquier fusión.

## Reuse-first: candidatos externos auditados

Auditoría documental acotada al 4 de septiembre de 2026; no hubo instalación,
descarga ni inferencia.

| Candidato | Qué estima / resolución | Input y checkpoint | Viabilidad/licencias | Utilidad concreta |
|---|---|---|---|---|
| [Lead Instrument Detection — ICASSP 2025](https://github.com/Sonata165/LeadInstrumentDetection) | Qué track/instrumento ocupa el rol lead, frame-level; audio preparado en clips de 5 s con overlap 2.5 s | Los tres checkpoints generales requieren **multitracks** sincronizados + metadata; en mezcla sólo se publicó un clasificador **segment-level de guitar solo** | PyTorch/MERT, 24 kHz; training reportado en RTX 3090 24 GB. Código MIT. Checkpoint MJN declara CC-BY-NC-ND-4.0; los otros model cards no declaran licencia, por lo que weights = UNKNOWN donde no se explicita | Es el mejor match semántico, y su atención track↔mixture es conceptualmente reutilizable si ya existen stems fiables; hoy no ofrece detector general master-only ni features intermedias validadas para nuestro dominio |
| [MOSS-Music-8B-Instruct](https://github.com/OpenMOSS/MOSS-Music) | Comprensión musical generativa; afirma identificar instrumentos/voces prominentes. Encoder temporal 12.5 Hz, pero la salida es texto/timestamps, no score calibrado de prominencia por frame | Master/mixture; checkpoint publicado ~9.1B | Python 3.12/PyTorch, SGLang recomendado; demasiado grande/riesgoso para asumir viabilidad en RTX 4070 8 GB. Repo y modelo Apache-2.0 | Candidato **oracle/reference** para describir rol, no componente operativo actual: falta benchmark específico foreground/background y salida numérica estable |
| [Essentia PredominantMelody / MELODIA](https://essentia.upf.edu/reference/std_PredominantPitchMelodia.html) | F0 y pitch confidence de la melodía predominante; hop configurable (default 128 samples) | Master/mixture; algoritmo DSP, sin checkpoint | C++/Python y Windows potencialmente viable. Essentia AGPL-3.0 o licencia comercial; no hay weights | Proxy práctico de predominancia melódica y continuidad, pero no identifica instrumento, background melody ni rol LEAD por sí solo |
| [Deep Salience](https://github.com/rabitt/ismir2017-deepsalience) | Salience multipitch 360×time a ~11.6 ms, desde mezcla | Checkpoint publicado `melody1.h5` | Código MIT; weights UNKNOWN; stack Python 2/TF1/Keras legacy. Ya fast-failed localmente por runtime CPU | Podría aportar concentración/saliencia tonal, pero no foreground/background ni identidad de fuente; permanece DEFERRED |
| [OpenPIR / Instrument Recognition with Diffusion](https://github.com/charisrenee/InstrumentRecognitionWithDiffusion) | Instrumento predominante en clips; representación diffusion + clasificador, no role score temporal listo | Master/mixture a 22.05 kHz; el repo lista checkpoints, pero el flujo público entrena un head y marca model training como incompleto | PyTorch plausible; licencia de código y weights no declarada claramente; requiere datasets/preprocesado/training | Interesante como representación futura, pero falla el gate actual: no es inferencia pretrained directa ni salida foreground/background temporal |

Conclusión: ningún candidato satisface hoy simultáneamente semántica de rol,
master-only, salida temporal auditable, stack razonable y licencia clara. Lead
Instrument Detection es el mejor diseño semántico, pero no es desplegable sobre
el master general. La ruta práctica más prometedora es estudiar más adelante una
fusión validada de `semantic presence + relative source level + temporal
persistence + spectral/perceptual salience`, conservando canales separados y
sin pesos ni fórmula hasta disponer de labels humanos foreground/background.

## Próximo cuello de botella elegido

**Melody Role / Prominence: distinguir `BACKGROUND` de
`FOREGROUND / DOMINANT` sobre intervalos con presencia melódica.**

Es el siguiente problema por impacto DJ —dos melodías foreground constituyen uno
de los riesgos más claros—, alta incertidumbre actual y reutilización directa de
Melodic SegNet congelado (softmax, existence, F0, bottleneck y persistencia). El
próximo paso debe ser diseñar un protocolo humano development acotado sobre audio
ya contaminado para etiquetar rol melódico y comprobar si la evidencia existente
separa los casos. No se ejecuta ahora, no consume fresh holdout y no crea score,
threshold, fusión ni detector.
