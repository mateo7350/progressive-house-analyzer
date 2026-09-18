# Human Harmony Preflight — H01–H10

Estado: **PREPARADO / PENDIENTE DE ESCUCHA HUMANA**.

La autorización explícita de esta etapa permitió generar una tanda nueva,
separada de los diez pares anteriores. Hay 10 candidatos y 30 WAV en
`output/human_harmony_preflight/`; la tabla exacta de tracks/secciones y la
preparación técnica están en su `README.md`, `pairs.csv` y `technical_report.json`.

Se reutilizaron cuatro tracks development contaminados y sus lattices congeladas.
Se examinó un pool acotado de 16 ventanas con el Melodic SegNet ya instalado,
sin modificar el checkpoint ni tunear thresholds. Se eligieron 12 ventanas con
evidencia de presencia melódica. Esa evidencia no demuestra prominencia ni que
la fuente sea un lead instrumental: puede responder a vocal, bass u otra melodía.
La evidencia de B es más débil que la de A. Los buckets 3/3/2/2 son intenciones
de muestreo, no variedad perceptual confirmada ni GT. No se muestran al usuario.

Claves globales reutilizadas como filtro grueso: Lane 8/Dixieland F Major, y
M.O.S. F# Minor/Yashar B Minor. Cero pitch shifts. B se adapta a A, a 125 BPM,
en ventanas de 32 beats; solos a -18 LUFS, suma igualitaria con headroom.
No se evaluó la armonía mediante features ni se emitió ningún numeric pass.
El encaje estructural y los artefactos siguen sujetos a escucha.

Audit: `http://127.0.0.1:8765/audit.html`.
Para reiniciar: `.venv/Scripts/python.exe -B -m http.server 8765 --bind 127.0.0.1 --directory output/human_harmony_preflight`.

Un transport por pair, A/B/A+B sobre un reloj Web Audio común, sin seek al
cambiar modo; loop por defecto. Respuestas guardadas localmente, exportables
en CSV/JSON con dataset ID y hash del mix.

Labels únicos:

- ARMÓNICAMENTE BIEN → `HUMAN_HARMONY_PASS`.
- FUERA DE TONO / CHOCA ARMÓNICAMENTE → `HUMAN_HARMONY_FAIL`.
- NO ESTOY SEGURO → `HUMAN_HARMONY_AMBIGUOUS`.
- PROBLEMA TÉCNICO → `TECHNICAL_INVALID`.

PASS solo significa ausencia percibida de conflicto tonal invalidante. No
significa compatibilidad melódica. FAIL se descarta; AMBIGUOUS no es GT;
TECHNICAL_INVALID se corrige o descarta sin interpretarlo como conflicto armónico.
Solo PASS puede avanzar a una auditoría de competencia melódica en otra etapa.

Validación: 34/34 tests existentes; 30/30 WAV servidos y decodificados; audio sin
clipping (peak sample 0.6763; peak sobremuestreado 4× 0.6833); diferencia máxima
de loudness 0.00000162 LU; residual de duración menor que una muestra. Chrome
verificó cambios de modo, posición pausada exacta, loop, un solo pair activo,
persistencia, export CSV/JSON y layout móvil sin overflow. Las respuestas
sintéticas de QA se borraron del perfil aislado y nunca fueron GT.

116 archivos protegidos comprobados sin diferencias, incluidos los pares
anteriores, el POC CENS, producción y frontend. Freeze y validación en el output.
Sin fresh holdout, producción, Energy, Memory Cues, instalación ni commit.
**STOP HARMONIC NUMERIC RESEARCH sigue activo.**
