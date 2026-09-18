# Harmonic / Melodic Layers Bake-off

## Objetivo y principios

Preparar la evaluación de tres capacidades temporales distintas:

1. **PAD / HARMONY**
2. **LEAD / MELODY**
3. **FX / TRANSITION**

No se implementa todavía ningún modelo, detector, threshold o clasificador. La
representación futura será multilabel: PAD y LEAD pueden coexistir, y FX puede
superponerse a ambos. `layer presence != Energy`; ninguna capa se convertirá
directamente en un valor de Energy.

Toda evidencia externa futura debe conservar su resolución nativa, modelo,
checkpoint/hash, licencia, tiempos y referencia raw. Después podrá mapearse a
la lattice estable `LF Clock V1 → Anchor V2` sin usar PQTZ/PSSI como input.

## PAD / HARMONY

### Definición DJ

Capa armónica sostenida o de fondo que aporta cama, atmósfera, acordes o textura
tonal: pads, strings/synths sostenidos y chordal ambience. Para mezclar interesa
saber cuándo ocupa espacio armónico, incluso si no domina la atención.

### Qué detectar temporalmente

Entradas, salidas, continuidad y cambios claros de presencia armónica sostenida;
no acordes exactos ni boundaries estructurales por defecto.

### Confusiones esperables

- Reverb/tails o ambience confundidos con pad.
- Bass sostenido con contenido armónico.
- Lead largo confundido con pad.
- Vocal procesada o noise tonal.
- Presencia constante confundida con alta Energy.

### Evidencia técnica conceptual

- Source separation multistem capaz de aislar `other`, `synthesizer`, strings o
  acompañamiento armónico; `other` por sí solo es demasiado amplio.
- Chroma/CQT, harmonic HPSS, tonal energy, spectral sustain y baja tasa de
  onsets como evidencia MIR auxiliar ya compatible con el proyecto.
- Embeddings musicales especializados o taggers instrumentales temporales con
  etiquetas de pad/synth/strings/chords; deben evaluarse por discriminación
  temporal, no por interés general del embedding.
- Separación melody/accompaniment podría aportar el residual armónico, pero no
  debe asumirse que accompaniment equivale a PAD.

### Smoke y descarte

Smoke con fragmentos development auditivamente claros de pad presente, pad
ausente y coexistencia pad+lead. Avanza si localiza la cama sostenida y respeta
cortes. Descartar si pinta todo el track, responde principalmente a reverb,
bass, vocal o loudness, o no separa pad de un lead prominente.

### Resolución y mapeo

Resolución nativa deseada: aproximadamente 100–500 ms; el sustain importa más
que precisión de ataque extrema. Agregar luego coverage/persistencia por beat,
resumir por cuadratura y finalmente por secciones detectadas. No imponer
`phrase = 32 beats`.

## LEAD / MELODY

### Definición DJ

Elemento melódico foreground reconocible que reclama atención: hook, riff,
arpegio protagonista, synth lead o motivo principal. Su presencia puede crear
colisión lead+lead aunque PAD también esté activo.

### Qué detectar temporalmente

Períodos donde una línea melódica principal aparece, desaparece o toma el rol
foreground. No se requiere transcribir notas perfectas ni identificar el timbre.

### Confusiones esperables

- Arpegios de acompañamiento versus lead.
- Vocal como melodía dominante.
- Bassline tonal/prominente.
- Plucks rítmicos entre harmony y melody.
- FX tonales, risers o synth sweeps.

### Evidencia técnica conceptual

- Melody extraction pretrained para pitch saliente, voicing probability y
  continuidad de contorno; aporta evidencia, pero pitch detectado no equivale a
  rol LEAD.
- Separación melody/accompaniment o stems `other/synthesizer/guitar/piano` como
  candidatos, siempre auditando bleed y granularidad semántica.
- Embeddings/taggers de instrumentos o funciones musicales; MERT queda sólo
  como referencia research por licencia no comercial, CLAP no se reutiliza
  automáticamente tras su fracaso en Vocal.
- Chroma salience, spectral contrast, harmonic onset y repetición de motivos
  pueden complementar, no definir solos la capa.

### Smoke y descarte

Smoke con lead/hook claro, sección sólo armónica y coexistencia PAD+LEAD. Avanza
si el score sigue al foreground melódico y cae cuando queda sólo acompañamiento.
Descartar si replica vocal, bass, chroma global o Energy, o si sólo detecta que
existe contenido tonal sin identificar prominencia melódica.

### Resolución y mapeo

Resolución deseada: 50–250 ms para conservar ataques y contorno, con
persistencia derivada posterior. Agregar evidencia por beat; cuadraturas y
secciones resumen presencia. PAD y LEAD permanecen canales independientes y
pueden ser altos simultáneamente.

## FX / TRANSITION

### Definición DJ

Eventos o capas diseñados principalmente para señalar, preparar o enfatizar una
transición: **risers, impacts, sweeps, noise transitions y reverse effects**.
No equivale a cualquier sonido raro ni a una boundary estructural confirmada.

### Qué detectar temporalmente

Eventos puntuales y trayectorias breves: inicio/fin de risers y sweeps, instante
de impacts, acumulaciones de noise y reverse effects antes de una transición.

### Confusiones esperables

- Cymbal crash o fill percusivo ordinario.
- White noise constante, ambience o reverb tail.
- Cambio de loudness/energy sin FX.
- Lead glissando o pad filtrado.
- Novelty/structural boundary sin efecto explícito.

### Evidencia técnica conceptual

- Source separation puede aportar stems `other`, effects/noise si un modelo los
  expone, pero un residual `other` requiere validación fuerte.
- Embeddings/event taggers especializados en sound events musicales pueden
  aportar scores de riser/impact/sweep si las etiquetas y resolución son útiles.
- MIR auxiliar: spectral flux direccional, centroid/bandwidth slope, broadband
  noise ratio, reverse-envelope shape, transient impact y duración. Estas
  señales describen candidatos; no forman todavía un clasificador.
- Structure/novelty podrá aportar contexto más adelante, pero FX no se define
  por coincidir con una boundary.

### Smoke y descarte

Smoke separado para un riser/sweep, un impact y una transición sin FX explícito.
Avanza si localiza eventos reales sin pintar breakdowns completos. Descartar si
responde principalmente a crashes, loudness, cualquier boundary o noise
constante, o si la resolución temporal borra impactos breves.

### Resolución y mapeo

Resolución deseada: 20–100 ms para impactos/reverse effects y 50–250 ms para
curvas de riser/sweep. Preservar eventos exactos; asociarlos después al beat más
cercano y resumir coverage/count por cuadratura o sección sin mover los tiempos
nativos ni crear automáticamente boundaries.

## Diseño del futuro bake-off

1. Seleccionar un candidato específico por subproblema, no un modelo general
   especulativo.
2. Auditar código, checkpoint/hash, licencia de código y weights, runtime,
   Windows/CUDA y resolución antes de inferencia.
3. Usar sólo development contaminado y definir smoke/fast-fail por adelantado.
4. Ejecutar una configuración publicada, sin grid search.
5. Congelar raw antes de mapear a beat/quadrature/section.
6. Evaluar PAD y LEAD tanto por separado como coexistiendo; nunca convertirlos
   en una etiqueta mutuamente excluyente.
7. Promover sólo evidencia temporal con utilidad DJ obvia. Aun promovida no será
   Layers V1 hasta freeze completo y fresh holdout posterior.

No correr inferencia, descargar modelos, modificar producción/frontend, Vocal,
Rhythmic Layers, Energy, Structure, Beat1 o Anchor durante esta preparación.

## Candidate Audit 1

Auditoría completada en `docs/HARMONIC_MELODIC_CANDIDATE_AUDIT.md`, sin instalar
ni ejecutar candidatos. Shortlist: Basic Pitch + PredominantPitchMelodia para
Melody; MIR local harmonic/chroma/sustain + htdemucs_ft OTHER auxiliar para
Harmony; movimiento espectral/noise + transient/envelope asymmetry para FX.

Primer POC recomendado: smoke acotado de Harmony con MIR local ya parcialmente
implementado. No hay threshold, fusión, inferencia ni Layer V1.

## Melody POC 1

Se auditó Deep Salience y Melodic SegNet. Deep Salience tiene checkpoint y matriz
time×pitch reales, pero fast-failed por runtime CPU en Windows después de cargar
correctamente; no justificar un port/stack grande ahora. Melodic SegNet fue
reproducible con adaptación pequeña y expuso la señal buscada: softmax por frame
con clase no-melody + 400 pitch bins, de donde se conserva
`melody_existence=1-P(no_melody)` sin threshold.

El smoke de dos fragmentos development mostró contraste descriptivo fuerte
(mean existence 0.5846 frente a 0.00634). Esto promueve Melodic SegNet a
**STRONG DEVELOPMENT CANDIDATE PENDING HUMAN AUDIT**, no a LEAD V1. La audición
read-only está en `output/melody_poc1/melody_audit.html`. Pitch/melody presence
sigue sin equivaler a rol LEAD y Vocal continúa como confounder no fusionado.

El audit humano fue completado: la señal funcionó **muy bien** para distinguir
foreground melody clara de groove/sin foreground melody. Estado congelado:
**STRONG DEVELOPMENT CANDIDATE / FROZEN PENDING FINAL VALIDATION**. Deep Salience
queda **DEFERRED / NOT WORTH PURSUING NOW**.

## PAD POC 1

Se generó `output/pad_poc1/pad_audit.html` con tres fragmentos development:
background armónico candidato, foreground melody y groove. Conserva por separado
HPSS harmonic energy/ratio, chroma persistence, harmonic sustain, onset sparsity,
harmonic flux y Melodic SegNet raw como contexto foreground.

Resultado preliminar: A lidera harmonic/mixture ratio y sustain; B lidera
harmonic energy y melody existence; C tiene melody existence casi nula. Chroma
persistence quedó casi saturada en los tres y no discrimina sola. No se construyó
un composite Harmonic Background Evidence, PAD score ni threshold.

El audit humano A/B/C terminó con **PASS fuerte** en los tres roles: A fue
descripto como atmósfera armónica muy notable, B como melodía protagonista clara
y C como groove, incluyendo una entrada melódica leve interna que confirma la
necesidad de resolución temporal. Estado congelado: **HARMONIC BACKGROUND
EVIDENCE / MIR = STRONG DEVELOPMENT CANDIDATE / FROZEN PENDING BROADER
VALIDATION**. `PAD` como etiqueta final permanece **OPEN / NOT YET DEFINED**.
PAD y Melody pueden coexistir; no convertir Melody en penalización automática.

## FX / Transitions POC1

El POC físico local documentado en `docs/FX_TRANSITION_BAKEOFF.md` fue ejecutado
sobre cuatro candidatos development y un control negativo. Conserva curvas
independientes y no define `FX_SCORE`, classifier ni threshold productivo.

Resultado: **B — LOCALIZE EVENTS BUT CANNOT DISTINGUISH SEMANTICS**. Hubo
trayectorias y transients localizados, pero el groove negativo igualó o superó
varios extrema de los candidatos, confirmando confusión con drums/fills y
actividad musical normal. El audit humano cerró Riser, Impact,
Downlifter/Sweep y Negative Groove como PASS; Lane 8 Reverse/Build-up quedó
**AMBIGUOUS / NOT SUITABLE FOR CONFIRMED REVERSE HUMAN AUDIT**.

La segunda etapa PretrainedSED / BEATs Strong fue ejecutada y cerrada como
**B — SOME USEFUL SIGNAL BUT INSUFFICIENT**: `Sound effect` separó débilmente
positivos del groove, la taxonomía no ofrece riser/downlifter/reverse, el control
negativo superó al impacto confirmado en `Generic impact sounds` y la alineación
con evidencia física fue inconsistente. **FX = OPEN / UNRESOLVED**; POC1 y POC2
se preservan como evidencia experimental, y la investigación queda pausada sin
tuning, fusión, nuevo modelo ni fresh holdout. La función visual se reconsiderará
desde `docs/DJ_LAYER_INFORMATION_ARCHITECTURE.md` antes de buscar más detectores.
