# Vocal Specialist Bake-off

## Objetivo

Evaluar modelos **pretrained y especializados** en singing voice detection,
vocal activity detection, singing voice segmentation o vocal-presence detection
dentro de música. Cada candidato debe resolver presencia vocal temporal de forma
directamente interpretable. No se aceptará source separation sola, audio-text
zero-shot, entrenamiento desde cero ni un modelo general usado de manera
especulativa.

El primer gate no es integración ni accuracy formal: es demostrar separación
semántica obvia y utilidad temporal para el DJ.

## Definición semántica

`VOCAL_RELEVANT_FOR_MIXING` significa voz o canto humano con suficiente
relevancia para advertir al DJ de un posible conflicto al superponer otra vocal.
No exige localizar cada palabra o respiración. Bleed, texturas que parecen voz,
ruido del stem o sonidos humanos irrelevantes no deben pintar secciones extensas
como vocal.

## Dataset development permitido

Usar inicialmente los mismos cinco tracks contaminados de Frankenstein POC1:

- `John Moblack - Sofia (Ewan Rill Remix).wav`
- `lane_8__jyll___stay_still__a_little_while.mp3`
- `always__tinlicker_extended_mix_.mp3`
- `Maze 28 - Quantum Touch.mp3`
- `Will DeKeizer - Dixieland.mp3`

Los roles históricos sirven sólo para selección y auditoría; no deben entrar al
modelo como features. Este dataset es development, nunca fresh holdout. Conservar
SHA256, duración, procedencia y la lattice congelada `LF Clock V1 → Anchor V2`.
No usar PQTZ/PSSI.

## Contrato común del adapter

Cada candidato debe exportar registros ordenados, machine-readable, con este
esquema mínimo:

```json
{
  "model_name": "provider/model@revision",
  "track_sha256": "sha256",
  "time_start": 31.20,
  "time_end": 31.70,
  "vocal_score": 0.73,
  "raw_output_reference": "relative/path/to/frozen_raw_output#record-id"
}
```

Reglas del contrato:

- `time_start` y `time_end` están en segundos sobre el master original.
- `vocal_score` conserva la escala nativa o una transformación única declarada;
  no se presenta automáticamente como probabilidad.
- `raw_output_reference` permite reconstruir el registro desde el output nativo
  congelado sin duplicarlo dentro de cada fila.
- El manifest del adapter debe registrar repo, versión/commit, checkpoint y hash,
  licencias separadas de código/weights, environment, sample rate, hop/window,
  transformación aplicada y SHA256 de audio/configuración.
- No se descarta la resolución temporal nativa aunque sea por frames o segundos.

Este esquema es conceptual: no se implementa ningún adapter hasta recibir y
auditar candidatos concretos.

## Resolución nativa y mapeo a cuadraturas

El candidato trabaja primero en su resolución temporal nativa. Esa secuencia raw
se congela completa. Después se crea una vista derivada para inspección DJ:

1. intersectar cada intervalo/frame con la lattice congelada;
2. conservar duración de solapamiento y scores raw dentro de cada beat;
3. agregar descriptivamente a bloques consecutivos de 32 beats con offset
   congelado en el POC1;
4. guardar tanto la referencia raw como estadísticas de la cuadratura, por
   ejemplo máximo, percentiles, media ponderada por duración y coverage;
5. no producir `VOCAL/NO_VOCAL` ni elegir threshold en este primer bake-off.

Los 32 beats son una unidad de inspección DJ, no una frase estructural. Un futuro
cambio de agregación debe poder recomputarse desde los outputs raw sin repetir
inferencia.

## Descarte rápido

Descartar o detener un candidato si ocurre cualquiera de estas condiciones:

- no existe checkpoint pretrained utilizable para presencia vocal temporal;
- la licencia de código o weights impide incluso el POC, o no puede auditarse;
- requiere entrenamiento, labels propios o una reconstrucción compleja antes de
  emitir evidencia interpretable;
- no corre en el entorno aislado acordado tras un smoke razonable;
- Top-scored y Bottom-scored no muestran separación vocal perceptible;
- pinta gran parte de los tracks instrumentales;
- convierte bleed/ruido en actividad vocal persistente;
- no localiza la vocal esporádica y sólo produce un score global de track;
- su output temporal no puede alinearse de manera auditable al master/lattice.

## Promoción dentro de development

Un candidato pasa al siguiente estudio solamente si, por inspección humana
congelada:

- las regiones Top contienen vocal claramente más a menudo que las Bottom;
- los tracks instrumentales no quedan pintados enteros;
- la vocal esporádica aparece localizada;
- no hay bleed temporal masivo;
- la evidencia es útil para `VOCAL_RELEVANT_FOR_MIXING`;
- runtime, licencias y reproducibilidad son compatibles con una evaluación más
  seria.

Pasar este gate no implica producción ni Vocal V1. Después corresponde congelar
un protocolo cuantitativo y, finalmente, usar audio nuevo como fresh Vocal
holdout antes de integrar.

## Cómo evitar repetir el error CLAP

- Empezar por un subproblema específico y un modelo entrenado para ese problema.
- Definir antes del run qué observación lo descarta o promueve.
- Inspeccionar extremos Top/Bottom y localización temporal antes de construir
  thresholds, clasificadores o fusiones.
- No retocar prompts/parámetros para mejorar visualmente el mismo dataset.
- No interpretar rango dinámico, correlación o interés técnico como evidencia de
  semántica correcta.
- Mantener resultados negativos: CLAP Vocal queda cerrado con 0/10 Top con vocal
  y al menos 1 Bottom con vocal para el checkpoint/prompts ya usados.

## Papel de BS-RoFormer

La evidencia congelada BS-RoFormer-Viperx-1297 puede mostrarse en paralelo para
diagnosticar complementariedad, bleed o fallos de separación. No es ground truth,
no se usa como label para seleccionar parámetros y no se fusiona con un candidato
antes de que éste supere por sí solo el gate semántico. El ground truth futuro
debe provenir de revisión humana bajo la definición DJ.
