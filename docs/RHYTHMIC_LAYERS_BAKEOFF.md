# Rhythmic Layers Bake-off

## Objetivo y alcance

Evaluar evidencia externa/pretrained para tres capacidades distintas: **KICK**,
**BASS** y **PERCUSSION**. No se modelarán como una variable única, no se
confundirán con Energy y todavía no se implementará ningún candidato. Cada
salida futura debe conservar resolución nativa y procedencia, y recién después
derivar vistas sobre `LF Clock V1 → Anchor V2`.

Una presencia alta significa que una capa está musicalmente activa o es
relevante para mezclar; no significa por sí sola que la sección tenga mayor
dancefloor Energy.

## Infraestructura reutilizable ya disponible

- `.venv-vocal-separation`: Python 3.12.10, `python-audio-separator 0.47.0`,
  PyTorch CUDA 12.8 y RTX 4070 Laptop 8 GB ya verificados.
- Ecosistema de separación accesible mediante audio-separator: Demucs y modelos
  MDX/MDXC. BS-RoFormer es una implementación MDXC ya probada para
  vocal/instrumental; demuestra viabilidad del runtime, no es por sí mismo un
  candidato rítmico.
- `htdemucs_ft` ya produjo stems `drums`, `bass`, `vocals`, `other` para dos
  tracks contaminados en `output/layer_drumsep_probe/stems/`. Sus checkpoints
  están congelados; licencia de weights UNKNOWN.
- DrumSep 1.0.0, commit `b2ce6c086ad4fe526897845b76b3fe8825ee0f33`,
  código MIT y DSP determinista en `.venv-drumsep`. Existen substems y curvas
  beat-synchronous de kick/snare/hihat/cymbals/toms en
  `output/layer_drumsep_probe/`; son evidencia auxiliar con bleed, no GT.
- Features MIR existentes: LF spectral flux/onset 30–180 Hz, transient/onset
  broadband, HPSS percussive onset/RMS, potencia por bandas, RMS, ratios de
  stem/master o stem/drums y muestreo beat/half-beat.
- Lattice estable `LF Clock V1 → Anchor V2`, manifests, SHA256, freeze y
  contaminación task-specific para mapear outputs sin usar PQTZ/PSSI.

## KICK

### Significado DJ

Presencia y continuidad del golpe fundamental que sostiene el pulso
four-on-the-floor. Interesa distinguir kick activo, retirado, filtrado o débil y
localizar entradas/cortes útiles para mezcla; no estimar Energy global.

### Evidencia externa/pretrained posible

- Stem `drums` de un separador pretrained seguido de un separador o detector de
  kick especializado.
- DrumSep `kick` como baseline auxiliar, no ground truth.
- LF onset/flux, transientes, periodicidad respecto del beat y contraste
  beat-versus-half-beat ya implementados.

### Resolución, smoke y descarte

Conservar salida nativa por frame/evento idealmente ≤100 ms. El smoke debe
contrastar fragmentos development obvios de kick estable y kick ausente/cortado.
Avanza sólo si sigue el pulso, cae en cortes y no responde principalmente a
bass/toms. Descartar si pinta todo el track, pierde cortes, dispara con bass sin
kick, tiene bleed masivo o no mejora la lectura frente a LF/transientes.

### Mapeo posterior

Preservar tiempos exactos; agregar después por beat coverage, peak, alineación
de onset y continuidad. Cuadraturas y secciones serán resúmenes posteriores; no
se necesita Beat1 perfecto para detectar presencia básica.

## BASS

### Significado DJ

Presencia de bajo musical relevante —sub, bassline o cuerpo grave sostenido— y
sus entradas/cortes. Debe distinguirse del kick y de simple potencia LF; puede
crear riesgo de colisión bass+bass durante una mezcla.

### Evidencia externa/pretrained posible

- Stem `bass` de Demucs, MDX/MDXC u otro separador pretrained especializado.
- Energía, continuidad y modulación del stem; ratios stem/master.
- Potencia LF y cambio espectral existentes sólo como evidencia auxiliar, con
  comparación explícita contra kick para medir leakage.

### Resolución, smoke y descarte

Frames de aproximadamente 50–250 ms son suficientes si preservan ataques y
silencios. El smoke debe incluir entrada/corte claro de bass, pasajes kick-only y
bass sostenido. Descartar ante leakage dominante de kick, stem siempre activo,
ausencia de contraste en bass cuts, artefactos mayores que la señal útil o
licencia/runtime incompatibles con una futura ruta de producto.

### Mapeo posterior

Conservar evidencia frame-level; derivar por beat RMS, ratio, coverage y
persistencia. Cuadraturas/secciones sólo resumen la trayectoria y no convierten
presencia de bass en Energy ni implican `phrase = 32 beats`.

## PERCUSSION

### Significado DJ

Actividad rítmica complementaria al kick: hats, shakers, claps/snares y
percusión de groove relevante como conjunto funcional. No se expondrán cinco
layers independientes cuando sus fuentes sean redundantes.

### Evidencia externa/pretrained posible

- Stem `drums` o separador/tagger temporal de percusión, excluyendo o
  condicionando kick cuando sea posible.
- DrumSep hihat/cymbals/snare/toms sólo como auxiliares: hihat/cymbals mostraron
  casi redundancia y snare/toms bleed.
- HPSS percussive onset/RMS, high-frequency activity, spectral flux y densidad
  de transientes existentes.

### Resolución, smoke y descarte

Frames/eventos ≤100 ms para conservar patrones offbeat y fills. El smoke debe
contrastar groove percusivo activo, sección kick-only/sparse y transición/fill.
Debe aportar más que copiar Energy o kick. Descartar si replica kick, loudness o
Energy, duplica hats/cymbals como canales falsamente independientes, pinta toda
la mezcla por bleed o no localiza cambios perceptibles de groove.

### Mapeo posterior

Conservar evidencia nativa y derivar por beat coverage, onset density y band
balance. Cuadraturas pueden estabilizar la lectura DJ y secciones resumir
patrones persistentes, pero fills de 1–4 beats no crean automáticamente una
sección ni una Energy Zone.

## Protocolo común futuro

1. Elegir un candidato específico por capa y auditar repo, versión, checkpoint,
   hashes, licencias separadas de código/weights, Windows/CUDA, VRAM y runtime.
2. Definir antes del download un smoke binario con development contaminado; no
   usar fresh holdout.
3. Ejecutar una única configuración publicada, sin grid search ni thresholds
   productivos.
4. Congelar output nativo antes de agregación o inspección humana.
5. Comparar con stems, DrumSep y features existentes y medir bleed entre KICK,
   BASS y PERCUSSION.
6. Promover sólo evidencia temporal claramente útil para la semántica DJ. Aun
   promovida seguirá siendo development hasta freeze y fresh holdout posterior.

No ejecutar modelos, instalar dependencias, modificar producción/frontend,
Anchor o Energy como parte de este diseño.

## Estado congelado tras Bake-off 1

Validación humana: el usuario considera que las tres familias funcionan lo
suficientemente bien para continuar. Es una validación auditiva DJ razonable,
no una validación experta de producción musical ni aprobación productiva.

- **KICK: STRONG DEVELOPMENT CANDIDATE.** Evidencia activa: MDX23C DrumSep.
- **BASS: STRONG DEVELOPMENT CANDIDATE.** Evidencia activa: `htdemucs_ft`.
- **PERCUSSION COMPONENTS: STRONG DEVELOPMENT CANDIDATES.** Evidencia activa:
  hihat/hh, ride, crash, snare y toms de MDX23C DrumSep.

Los outputs nativos y las vistas derivadas beat/quadrature quedan congelados en
`output/rhythmic_layers_bakeoff1/`. No ajustar parámetros ni definir todavía
una fórmula PERCUSSION. Las licencias de checkpoints permanecen UNKNOWN. Estos
candidatos no son Layers V1 productivas y no justifican fresh holdout aún.

La separación conceptual es obligatoria: `layer presence != Energy`. Kick,
bass y percusión podrán ser inputs futuros de un modelo de Energy junto con
otras dimensiones, pero ninguna presencia o suma de presencias se transforma
directamente en Energy.
