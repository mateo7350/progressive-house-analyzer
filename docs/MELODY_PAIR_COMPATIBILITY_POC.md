# Melody Pair Compatibility POC — diseño

> **PAUSED / CURRENT STIMULI TONALLY INVALID FOR MELODIC-COMPETITION GT.**
> Human listening found that practically all A+B stimuli sound out of key.
> Selection used only global store key/Camelot metadata; it did not validate
> local harmony in the exact 32-beat fragments. Do not collect further GT from
> these pairs. Diagnostic evidence is in
> `output/melody_pair_gt/local_harmony_diagnostic/`.

Fundamental principle: `GLOBAL KEY COMPATIBILITY != LOCAL HARMONIC COMPATIBILITY`.

## Estado y objetivo

Este documento reemplaza como próximo paso al intento de etiquetar
`FOREGROUND / BACKGROUND` como propiedades absolutas de fragmentos escuchados
aisladamente. Esa distinción queda **OPEN**: al quitar el contexto competitivo,
casi toda melodía perceptible puede parecer foreground.

El POC pregunta una variable funcional y relacional:

> ¿Pueden coexistir estas dos melodías, en una mezcla técnicamente válida, sin
> competir perceptualmente demasiado para una decisión DJ?

No produce un `prominence_score` ni un `compatibility_score`. Tampoco demuestra
que la prominencia individual no exista; conserva esa posibilidad como una
característica abierta que puede depender del par.

Arquitectura metodológica:

```text
MELODY PRESENCE
        ↓
INDIVIDUAL CHARACTERISTICS
        ↓
PAIRWISE CONTEXT
        ↓
MELODIC COMPETITION / COMPATIBILITY
```

Las características individuales preservables incluyen existence, persistencia,
nivel, actividad F0, continuidad/registro, espectro y contexto temporal. No se
fusionan ni calibran en esta etapa.

## Dataset y tamaño inicial

- Sólo material **development contaminado** ya utilizado; nunca fresh holdout.
- Primera tanda: **10 pares**.
- Asignación intencional, usada sólo para muestreo y no como GT:
  - 3 pares de melodía claramente protagonista + claramente protagonista;
  - 3 pares de protagonista + suave/repetitiva;
  - 2 pares de suave/repetitiva + suave/repetitiva;
  - 2 casos difíciles o contextuales.
- No reutilizar las etiquetas candidatas del audit aislado como verdad. Los clips
  existentes pueden servir como pool, pero cada inclusión requiere validar el
  par completo.

## Unidad y construcción de cada par

Cada ejemplo usa una ventana común de **32 beats** sobre la lattice estable
`LF Clock V1 → Anchor V2`. Los 32 beats son una unidad regular de auditoría DJ,
no una afirmación de que una frase estructural siempre mida 32 beats. Beat1 sigue
provisional; por eso la alineación estructural/cuadratura se confirma manualmente
antes de aceptar el par.

Para cada par se generan, más adelante y con una implementación explícitamente
autorizada, tres audios a partir de exactamente las mismas ventanas:

1. `A solo`, con compensación de nivel documentada;
2. `B solo`, tempo-adaptado y con compensación de nivel documentada;
3. `A + B`, alineados beat a beat, sin ducking, EQ creativo ni automatización que
   pueda ocultar la competencia melódica.

La mezcla usa suma con ganancia igual para A y B después del matching de nivel.
Se aplica headroom común para evitar clipping, registrando todos los gains. No se
permite que un limitador cambie de forma diferente los tres estímulos.

## Gates de validez antes de auditar

Un par entra al HTML solamente si cumple y documenta:

| Variable | Gate mínimo | Registro auditable |
|---|---|---|
| Tempo | BPM suficientemente cercanos para un time-stretch moderado; objetivo inicial `|ratio-1| ≤ 0.06`. B se adapta a A preservando pitch. | BPM A/B, BPM objetivo, ratio y algoritmo. |
| Beat/phase | Primer beat y pulsos quedan alineados sobre las lattices congeladas; comprobación auditiva de ausencia de flam/drift. | Beat inicial A/B, offsets y residual al final. |
| Key/harmony | Misma key, relativa o relación Camelot adyacente cuando la metadata sea confiable; además, confirmación auditiva de que no existe key clash extremo. | Key/fuente, relación y resultado del preflight humano. |
| Loudness | A y B se igualan a un mismo target medido sobre la ventana; diferencia residual objetivo `≤ 1 LU`. | LUFS/loudness proxy antes/después y gains aplicados. |
| Section length | Exactamente 32 beats comunes, sin padding asimétrico. | Tiempos y beats de inicio/fin. |
| Structural timing | Entradas, cadencias y puntos de llegada deben ser comparables; la mezcla comienza en una cuadratura confirmada. | Phase elegida y nota de alineación estructural. |
| Clipping | Headroom suficiente en la mezcla, sin clipping. | True/sample peak final y gain común. |

Si tempo, phase, tonalidad, loudness o timing estructural no se pueden controlar
de forma razonable, el par se marca `INVALID_PAIR` y no recibe label de melodic
compatibility. No se interpreta ese fallo técnico como `CONFLICT`.

## Auditoría humana

Artefacto futuro: `output/melody_pair_gt/`. El HTML diagnóstico debe ser
autocontenido y mostrar por par:

- identidad y timestamps de A y B;
- BPM, ratio de stretch, keys/relación, gains y offsets usados;
- reproductores `A solo`, `B solo` y `A + B`;
- pregunta principal: “¿Pueden coexistir estas dos melodías sin competir
  demasiado?”;
- labels `COMPATIBLE`, `CONFLICT`, `AMBIGUOUS`;
- dominancia opcional: `A_DOMINATES`, `B_DOMINATES`, `NEITHER_CLEARLY_DOMINATES`;
- notes opcionales;
- export auditable del label y de todos los controles técnicos.

Orden de escucha recomendado: A, B y mezcla; permitir replay libre. No mostrar
features, scores ni categorías de muestreo durante el juicio. La identidad A/B
puede alternarse entre pares para reducir sesgo de orden.

## Interpretación y descarte de confusores

- `CONFLICT` sólo es válido si el par pasó todos los gates técnicos.
- Un choque tonal extremo es `INVALID_PAIR`, no conflicto melódico.
- Un elemento que domina sólo por diferencia de nivel exige corregir loudness y
  repetir; no genera label.
- Flam, drift o mala fase exigen corregir alineación y repetir.
- Una entrada/cadencia estructuralmente absurda invalida el par.
- `AMBIGUOUS` se reserva para competencia perceptual genuinamente debatible
  después de controlar esas variables.

El resultado inicial sólo debe mostrar si la compatibilidad pairwise es una
variable humana más estable y útil que el rol absoluto aislado. No se comparan
features, no se entrena clasificador y no se eligen thresholds con estos labels
en esta etapa.

## Estado de implementación

**PAUSED / STIMULI INVALID FOR MELODIC-COMPETITION GT.** Se implementaron 10 pares y 30 estímulos MASTER-derived
en `output/melody_pair_gt/`, con HTML autocontenido, persistencia local, export,
reporte técnico y freeze. La distribución de selección es 3/3/2/2. Los audios
usan lattices congeladas, phase común `beat_index mod 32 = 0`, stretch máximo
4.17%, matching a -18 LUFS y suma igualitaria con headroom; no hubo clipping.

Los pares Quantum/F Major aplican -2 semitonos documentados al segundo master
para igualar Eb Major. Esa transformación y el contexto estructural siguen
sujetos al preflight humano: cualquier artifact o mismatch se etiqueta
`INVALID_PAIR`, no `CONFLICT`. No se calcularon features melódicas, prominence,
compatibility score, classifier ni thresholds.

La auditoría humana posterior encontró incompatibilidad tonal generalizada. El
preflight local sobre estos mismos negativos obtuvo resultado **B**: HPSS + CQT
chroma + Tonnetz + trayectorias beat-synchronous ayudan a rechazar casos, pero
producen falsos aceptados y no sustituyen representación explícita de acordes.
No regenerar pairs ni recolectar GT hasta completar el pipeline definido en
`docs/LOCAL_HARMONIC_PREFLIGHT.md` y exigir `HUMAN_HARMONY_PASS`.
