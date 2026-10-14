# Melodía: transiciones a mitad de cuadratura sin bandera — limitación conocida (2026-10-09)

**Estado: limitación conocida, sin acción inmediata. Pendiente de un proyecto de rediseño mayor si se vuelve a
priorizar — no reabrir con un ajuste de parámetros, un nuevo umbral o una corrección puntual sin un protocolo
congelado y validación independiente (mismo criterio que el resto de `docs/MELODY_V1.md`).** Nada de lo que sigue
se implementó; la regla congelada (`scripts/product/melody_rule_v1.py`) no cambió.

## Origen

El usuario encontró, escuchando **Adana Twins & Ocean Flor — Keep On Coming, 0:31–1:18**, que una cuadratura
quedaba marcada *sin ninguna bandera de duda* («confianza», sin avisar nada) pese a que la melodía entraba o salía
a mitad de la cuadratura: la mitad de compases 1–4 y la mitad 5–8 describen un contenido musical muy distinto, y
la regla congelada solo evalúa la cuadratura como un todo (≥ 4 de 8 compases con melodía → M=1), sin mirar si esos
compases están repartidos parejo o concentrados en una sola mitad.

## Medición (30 temas de «Prueba Melodía»)

Criterio: por cuadratura, contar cuántos de los 4 compases de cada mitad superan el 10 % de melodía por cuadro
(`BAR_MIN_MELODY_SHARE`, el mismo umbral que ya usa la regla congelada — no es un umbral nuevo). "Diferencia
grande" = esa diferencia entre mitades es ≥ 3 (de un máximo de 4).

- 788 cuadraturas evaluadas en total (30 temas con evidencia de melodía).
- 129 ya tienen alguna bandera hoy (`MELODY_CONFUSION` o `MELODY_BRIEF`).
- De las 659 restantes (sin ninguna bandera), **23 tienen esa diferencia grande entre mitades (≈ 3,5 % del total
  de cuadraturas, ≈ 3,5 % de las evaluadas).**

Lista completa (tema | cuadratura | tiempo | mitad 1-4 vs mitad 5-8):

| Tema | Cuad. | Tiempo | Mitad 1-4 | Mitad 5-8 |
|---|---|---|---|---|
| *(artista vacío)* — Insanity (76372739) | 11 | 2:36 | 0/4 | 4/4 |
| Adana Twins & Ocean Flor — Keep On Coming (12941114) | 9 | 2:04 | 4/4 | 0/4 |
| Adana Twins & Ocean Flor — Keep On Coming (12941114) | 10 | 2:19 | 0/4 | 4/4 |
| Adana Twins & Ocean Flor — Keep On Coming (12941114) | 16 | 3:52 | 0/4 | 4/4 |
| Albuquerque/V.Arruda/Asven — Bridges (113002289) | 13 | 3:06 | 1/4 | 4/4 |
| Blake.08 — High Fidelity (109113690) | 5 | 1:00 | 0/4 | 4/4 |
| Christian Hornbostel — Out of the Matrix (164847509) | 6 | 1:18 | 1/4 | 4/4 |
| Henry Saiz — Madre Noche (140582139) | 14 | 3:18 | 1/4 | 4/4 |
| Henry Saiz — Madre Noche (140582139) | 17 | 4:03 | 4/4 | 0/4 |
| Iovino — Determination (174621864) | 9 | 2:06 | 0/4 | 3/4 |
| Marc Lenz — Voodooland (536124026) | 12 | 2:46 | 3/4 | 0/4 |
| Marc Lenz — Voodooland (536124026) | 16 | 3:46 | 0/4 | 4/4 |
| Marc Lenz — Voodooland (536124026) | 20 | 4:47 | 1/4 | 4/4 |
| Nikhila Hashen — The Void (47818268) | 1 | 0:00 | 0/4 | 3/4 |
| Nikhila Hashen — The Void (47818268) | 8 | 1:50 | 0/4 | 3/4 |
| Patch Park — Spacious (186920533) | 11 | 2:39 | 4/4 | 1/4 |
| Unknown Artist — Back To The Roots (265053653) | 10 | 2:22 | 1/4 | 4/4 |
| Unknown Artist — Back To The Roots (265053653) | 20 | 4:59 | 4/4 | 1/4 |
| Unknown Artist — Chamaeleon (220616421) | 19 | 4:38 | 4/4 | 1/4 |
| Unknown Artist — Chamaeleon (220616421) | 27 | 6:42 | 4/4 | 0/4 |
| Victor Crain — Stolen Journey (162700902) | 11 | 2:40 | 1/4 | 4/4 |
| Weird Sounding Dude — A Mountain's Heartbeat (39644967) | 26 | 6:36 | 3/4 | 0/4 |
| YOTTO — Flares (82237742) | 14 | 3:24 | 0/4 | 3/4 |

5 al azar (semilla fija 20261009, muestreados para que el usuario los confirme por oído): Insanity q11 (2:36),
Henry Saiz — Madre Noche q17 (4:03), Unknown Artist — Back To The Roots q20 (4:59), Adana Twins & Ocean Flor —
Keep On Coming q16 (3:52), Patch Park — Spacious q11 (2:39).

16 de los 30 temas ya tienen alguna respuesta de voz/melodía/ritmo guardada; la medición usó el bit de voz
congelado parejo en todos para mantener el criterio uniforme, así que en esos 16 lo que se ve hoy en pantalla
podría diferir levemente de esta lista.

## Hipótesis del usuario: ¿brillo/agudos confundido con melodía?

A partir del caso de Insanity (q11, 2:36): el usuario escuchó que la melodía seguía sonando sin cambios, pero el
detector marcó ahí un cambio de "sin melodía" a "con melodía", e hipotetizó que una caída de agudos (hats) podría
estar confundiéndose con presencia de melodía.

**Datos crudos SegNet, Insanity q10 y q11:**

| | Cuad. 10 (2:20, sin bandera) | Cuad. 11 (2:36, el cambio) |
|---|---|---|
| Compases 1-4 (fracción con melodía) | 0.226, 0.151, 0.065, 0.095 | 0.0, 0.039, 0.012, 0.098 |
| Compases 5-8 | 0.182, 0.146, 0.042, 0.012 | 0.110, 0.140, 0.211, 0.134 |
| Nota mediana | 125.5 Hz (grave) | **442.2 Hz** (agudo, ≈A4) |
| % en una sola nota | 44 % | 59 % |

**Energía real de agudos** (banda "hats", 2-6 kHz, ya calculada en `output/rhythm_kick_bars_v1/<key>.json` para la
bandera de ritmo "Posible filtro de kick"): cuadratura 10 promedia ~28 dB, cuadratura 11 cae a ~23.8 dB — una
caída real de -4.5 dB justo ahí. Pero esa caída es pareja en los 8 compases de la cuadratura 11, mientras que
SegNet solo marca melodía en los compases 5-8: la caída de agudos coincide con un quiebre de SECCIÓN completa, no
compás por compás con el cambio de melodía.

**Correlación medida en los 23 casos** (caída de agudos entre la cuadratura anterior y la marcada, mismo método):

| Tema | Cuad. | Caída de agudos |
|---|---|---|
| Insanity (76372739) | 11 | -4.5 dB |
| Marc Lenz — Voodooland (536124026) | 12 | -6.2 dB |
| Marc Lenz — Voodooland (536124026) | 16 | -7.7 dB |
| Unknown Artist — Back To The Roots (265053653) | 20 | -8.1 dB |
| Unknown Artist — Chamaeleon (220616421) | 27 | -21.2 dB |

**5 de 23 (≈ 22 %)** muestran esa caída clara; los otros 18 no tienen relación con agudos (diferencia < 1 dB).
Conclusión: hay una conexión real pero **parcial**, no la explicación dominante del problema.

## Explicación técnica (código, no post-procesamiento)

`scripts/product/melody_segnet_v1.py::cfp_features` alimenta el modelo `MSnet_melody` (Melodic SegNet) con una
representación CFP (frecuencia + periodicidad) hasta un rango de nota máximo de ~2010 Hz
(`bin_hz(k) = 20 × 2^(k/60)`, k hasta ~400) — un rango que se superpone con donde caen muchos platillos/hi-hats
resonantes de música electrónica. **No hay ningún filtro o paso explícito que dependa del contenido de agudos
antes de decidir si hay melodía** (ni un recorte de banda, ni una regla "si baja el brillo, asumir melodía"); la
decisión es puramente el argmax de la red por cuadro. Pero el modelo (entrenado para melodía general, no para
rechazar percusión electrónica) puede confundir un transitorio brillante y resonante con una nota real si cae en
ese rango de pitch — una debilidad conocida de este tipo de arquitecturas, no un bug de este proyecto.

## Por qué queda como limitación conocida, no como bug a corregir ahora

- El patrón (3,5 % de cuadraturas) es real y medido, pero minoritario.
- La correlación con agudos es parcial (22 % de esos casos) y no coincide con la granularidad de compás que usaría
  una corrección real — una regla que mirara "mitad 1-4 vs mitad 5-8" necesitaría su propio diseño, validación
  ciega y aprobación explícita, exactamente el mismo proceso que ya exigió la regla actual (validada a ciegas en
  26 temas, cero parámetros tocados después).
- Tocar `melody_rule_v1.py` ahora, con un solo caso escuchado y sin protocolo, sería inventar un umbral nuevo sin
  validación — lo que este proyecto explícitamente no hace.

Si se retoma: el punto de partida sería evaluar si conviene que `melody_state()` opere a nivel de medio-cuadratura
en vez de cuadratura completa, con su propia validación ciega independiente — no un ajuste del umbral existente.
