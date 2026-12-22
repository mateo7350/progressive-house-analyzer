# Auditoría de UX antes de playlists — inventario y tabla (2026-12-16)

Regla de la auditoría: **sacar, no rediseñar**. Nada de esta tabla agrega pantallas. Todavía no se borró ni se cambió
nada de la app.

## 1. Inventario (generado por código)

```
cd frontend && node tools/ux-inventory.cjs                  # controles, textos, endpoints, código TS sin uso
.venv\Scripts\python.exe scripts\dev\ux_inventory_py_v1.py   # código Python fuera del camino de la app
```

Salida en `output/ux_audit/` (JSON) y capturas de cada pantalla en `output/ux_audit/pantallas/`, sacadas sobre la copia
de pruebas.

| | |
|---|---|
| Archivos fuente TS (sin pruebas) | 154 |
| Controles | 305 |
| Textos candidatos (incluye algo de ruido) | 1272 |
| Archivos TS que la app no alcanza | 10 |
| `export` que nadie de la app importa | 201 (la mayoría se usa dentro de su archivo) |
| Módulos Python fuera del camino de la app | 39 de 123 (incluye herramientas y experimentos legítimos) |

Controles nombrados en el recorrido de navegador: Preparar 53/127, Biblioteca 15/38, barras y menú 8/16, Ajustes 4/20,
Descubrir 3/29, Entrenamiento 0/75. Es un cruce por nombre, **no** prueba que el efecto esté verificado; el mapa
control → efecto es parte de los chequeos permanentes.

## 2. Tabla por pantalla

### Biblioteca

| Elemento | Veredicto | Por qué |
|---|---|---|
| Árbol de playlists, tabla, detalle, leyenda, Fases | queda | funciona y se usa |
| Filtro «Secciones: Sin marcar / Parciales / Completas» | decidir (P6) | solo cuenta temas con plan vigente; en la copia de pruebas muestra 0/0/0 con 217 temas |
| «Quitar de PHA» (detalle y selección) | decidir (P5) | uno de tres verbos para sacar un tema |
| «Actualizar estados» | falta prueba | |
| «Agregar archivos» y su diálogo | falta prueba | |

### Preparar

| Elemento | Veredicto | Por qué |
|---|---|---|
| Las 3 zonas, preguntas, respuestas, Deshacer, escritura | queda | cubierto por el recorrido |
| Zona vacía («Avisos 0», «Listos 0») muestra a la derecha el tema de **otra** zona, con sus preguntas y «Eliminar» | **se corrige** (bug) | visto en captura |
| «Plan desactualizado (cambió: code_fingerprint, decisions_fingerprint)» | se corrige | jerga interna en pantalla |
| «Biblioteca vieja / nueva», «Track de desarrollo» bajo el nombre del tema | se borra | las librerías ya no existen como concepto |
| «Sin analizar (4)» en una pestaña y «Sin analizar (0)» en la otra | se corrige | mismo nombre, dos cuentas distintas |
| «Buscar tracks nuevos» y «Volver a buscar archivos nuevos», juntos | se corrige (nombres) | hacen cosas distintas (Rekordbox / carpeta) y se leen igual |
| «"Analyze"», «dev server», «Discover», «track», «pulsos» | se corrige (textos) | inglés o vocabulario mezclado («tema» / «track») |
| «Confirmala primero desde la terminal (confirm-write-reviewed)» | se corrige | la app manda a la terminal |
| Título repetido «Listos para escribir» (tarjeta y panel) y botón «Escribir los 0 listos…» deshabilitado | se corrige | ruido |
| «Editar cuadraturas» + `QuadratureEditor` y su modo edición | **se borra** | apagado para siempre (`QUADRATURE_INSPECTOR_VISIBLE = false`) y habla del código viejo (Armonía/Voz/Ritmo, Melodía) |
| Pestaña «Tema por tema» | decidir (P4) | repite Analizar, Escribir y el estado que ya dan las 3 zonas |
| «Secciones para «Planificar una mezcla»» (editor aparte) | decidir (P2) | segundo editor de secciones, en medias cuadraturas |
| Ese editor muestra «PLAYER 00, TRACK 00, TEMPO ±0.00%, MASTER 0.0, QUANTIZE, KEY» | se corrige | datos de adorno que no dicen nada del tema |
| «Eliminar» arriba de cada tema | decidir (P5) | acción destructiva al lado de «Siguiente» |

### Descubrir

| Elemento | Veredicto | Por qué |
|---|---|---|
| Para vos / Buscar / Descartados / importar | queda | |
| Campo «Pegá un link de álbum o EP» y «Avanzado: mirar un link puntual» | se corrige: queda uno | dos formas de pegar un link |
| 26 de 29 controles sin recorrido | falta prueba | la copia de pruebas no tiene red: hacen falta respuestas simuladas |

### Entrenamiento

| Elemento | Veredicto | Por qué |
|---|---|---|
| Juegos 5 y 6 | **se quedan** (decisión de mate, 2026-12-16) | estuvieron fuera del menú desde el 12/12 (commit `d6ebbfd`, P0: «ocultar», porque enseñaban el código M/V/R). Actualizados al código de arcos y otra vez en el menú |
| Juegos 1–3 | queda | se corrigen textos: «Mix Trainer — Game 1», EASY/HARD, «±4 pulso», «Launch», «Autosync ON» |
| «Planificar una mezcla» | decidir (P2) | pinta los memory cues del plan actual; su prueba de memoria y sus secciones son aparte de las secciones A–E. «Resume Memory Test» en inglés |
| 0 de 75 controles en el recorrido | falta prueba | la lógica tiene pruebas unitarias; los botones no |

### Ajustes

| Elemento | Veredicto | Por qué |
|---|---|---|
| Carpeta de biblioteca, playlist de Rekordbox, Revisar el sistema | queda / falta prueba | |
| «Credenciales de Subsonic» con un «Guardar» debajo | se corrige | las credenciales no se editan ahí |
| «Importar librería vieja al Mix Trainer» | decidir (P7) | alimenta los juegos; ya corrió (230 elegibles, 4 con error) |
| «Discover», «Download Playlist», «Mix Trainer» | se corrige (textos) | |

### Barras (análisis y envío) y menú

| Elemento | Veredicto | Por qué |
|---|---|---|
| Barras de análisis y de envío | queda / falta prueba | |
| «Mata el proceso de envío…», «workers de Melodía/Voz» | se corrige (textos) | Melodía ya no existe como concepto |

### Código sin pantalla (no se ve, pero está)

| Elemento | Veredicto |
|---|---|
| Gestión de librerías: 5 rutas `library-*`, comandos en `review_api.py`, `track_libraries.py`, 4 esquemas | decidir (P3) |
| `reviewApi.status`, `reviewApi.waveform` y ruta `/waveform`, `apiPost`, `apiDelete`, pausar/reanudar envío | se borra (sin llamador) |
| `dj-ui/mockData.ts`: restos de datos de ejemplo (`makeDeckState`, `SKIN_LABELS`, `skinModeFromLabel`) | se borran |
| Funciones de `reviewLogic.ts` / `vocalLogic.ts` / `editModeLogic.ts` que solo usan sus propias pruebas (~30) | se borran junto con sus pruebas, clasificando una por una |
| ~50 funciones Python sin llamador en la app (`vocal_questions.py` concentra 15) | clasificar una por una |
| `compute_phrase_kick_support` (rebaja de «frase incierta» por kicks) | **nada la llama**, aunque `CLAUDE.md` la da por aplicada; corregir el documento o borrar |
| Scripts de migración de una sola vez (`fix_*`, `backfill_*`, `migrate_*`, `merge_*`) | se borran (quedan en Git) |
| `hmm_resolve_v1`, `blind_test_v1`, `loop_repetition_grouping_v1`, `src/` | queda: `CLAUDE.md` los conserva a propósito |

## 3. Qué es mecánico y qué decide mate

**Mecánico (lo ejecuto):** borrar lo sin llamador, el editor de cuadraturas apagado y las migraciones viejas; el bug de
la zona vacía; textos; pruebas que faltan.

**Decisiones de mate:**

| # | Pregunta | Mi recomendación |
|---|---|---|
| P1 | ¿Borro el código de los juegos 5 y 6? | Respondida: **no**, se actualizan (hecho) |
| P2 | «Planificar una mezcla» y su editor de secciones: ¿se quedan, se actualizan a las secciones A–E o se sacan? | Respondida: **se actualizan**, no se sacan (hecho) |
| P3 | ¿Borro el código de gestión de librerías? | sí |
| P4 | ¿Saco «Tema por tema»? Lo propio es volver a analizar temas ya analizados (y desde ahí se abre el editor de P2) | sí, si el re-análisis no lo usás |
| P5 | Para sacar un tema hay «Quitar de PHA», «Eliminar» y «Olvidar». ¿Qué querés poder hacer desde dónde? | un solo «Sacar tema», en Biblioteca, que pregunte si también de Rekordbox |
| P6 | ¿Usás el filtro de secciones en Biblioteca? | si no, sacarlo |
| P7 | ¿Vas a importar más librería vieja a los juegos? | si no, sacar el panel de Ajustes |

## 4. Orden y cuidados

1. Borrar, en commits chicos. 2. Textos. 3. Pruebas de efecto y chequeos permanentes. 4. Visual.

- Borrar algo de `build_harm_plan_v1.py`, `kick_anchor_review_v1.py` u otro archivo de la huella de código deja los 203
  planes desactualizados: esos borrados van juntos en un solo commit con un solo re-estampado, y **con tu OK antes de
  tocar datos reales**.
- Chequeos permanentes: `knip` y `vulture` no están instalados; necesito permiso para bajarlos (son dependencias de
  desarrollo chicas).
- Las capturas salen de la copia de pruebas: ahí todos los temas figuran «Recalculando… / 0 cues» porque sus planes
  quedaron viejos a propósito; no es el estado real.

## Paso 2: textos y zona de Preparar (hecho)

- **Zona vacía / tema de otra zona:** el tema abierto pertenece a la zona donde se abrió; las otras no lo muestran.
  Prueba: `walk.spec` «the open track belongs to its zone».
- **Vocabulario:** «tema» (no «track»), «beat» y «compases» (no «pulsos»; los saltos dicen 4 y 8 compases), «forma de
  onda», juegos 1–4 en castellano. «Sin analizar» de Avisos pasó a «Falta análisis»; «Buscar tracks nuevos» a
  «Volver a buscar en Rekordbox» y «Volver a buscar archivos nuevos» a «Volver a revisar la carpeta».
- **Marcas de secciones sin guardar:** cambiar de zona, de pestaña, de sección de la app o terminar la sesión de
  marcado las perdía sin avisar. Ahora los cuatro preguntan, igual que cambiar de tema.
- **Guardián:** `frontend/devserver/__tests__/uiTerms.test.ts` falla si vuelve un término prohibido en `src/`.
- **Pendiente:** el catálogo único de textos (hoy solo `app/texts.ts` para el destino al importar) va con los chequeos
  permanentes; los mensajes de Python y del servidor no los mira el guardián; los dos campos para pegar un link en
  Descubrir; el editor de «Planificar una mezcla» (decisión 2).

## Juegos 5 y 6 al código de arcos (hecho)

- **5, «Qué significa el color»:** una respuesta entre ocho: los seis arcos (tonos y Camelot), Neutro y Voz.
- **6, «Colores compatibles»:** solo los seis arcos; compatibles son el mismo y sus dos vecinos. La regla no está
  escrita de nuevo: `games/game6/arcWheel.generated.ts` sale de `pair_risk_v1.pair_state` / `cue_budget_v1.ring_dist`, y
  `tests/test_color_games_match_pha.py` falla si difiere o si otra pantalla lo lee.
- Se mantienen tiempo, vidas, racha, récord y fin del juego. Prueba en navegador: `walk.spec` «Entrenamiento · …».
- **Se borró:** el código M/V/R (letras, sus combinaciones, los tres niveles «Compatible / Atención / Muy cargado»),
  `shared/LetterGlossary.tsx`, sus pruebas y la excepción de estos juegos en el guardián de términos.

## «Planificar una mezcla» y su editor (hecho)

- El juego y el editor no tenían el código de colores viejo: los marcadores salen del plan actual. Ahora los dos usan la
  única tabla de colores (`shared/colorSystem.ts`) y muestran qué significa cada color (`shared/CueLegend.tsx`).
- El editor dibujaba una onda inventada dentro de un reproductor de adorno; ahora es la onda de Rekordbox con los cues
  del plan. Textos del juego en castellano.
- Las secciones de ese editor (medias cuadraturas, sin nombre) **siguen aparte** de las marcas A–E de Preparar.
- Prueba en navegador: `walk.spec` «Planificar una mezcla» y «section editor».
- **Se borró:** la tabla de colores duplicada (`MEMORY_CUE_COLOR_HEX`) y la onda y el reproductor inventados del editor.

## Qué se borró

- **Paso 2:** «Biblioteca vieja / nueva» y «Track de desarrollo» bajo el nombre del tema; el título repetido de
  «Listos para escribir» y «Avisos»; el botón «Escribir los 0 listos…» y su renglón; la promesa de «cambiar la fase o
  el corrimiento» (esos controles ya no existen); `removeEntry`, que no llamaba nadie.

Todo en `design-v1`, sin push y sin tocar datos reales (los archivos de `data/` quedan como estaban).

- **Editor de cuadraturas apagado**, con sus rutas y fixtures.
- **Vocales viejo**: la lógica y las rutas sin llamador (queda solo el filtro de «un reproductor a la vez»).
- **Pantallas y código del frontend inalcanzables**: edición vieja de cues en Review, tandas `.m3u8` de Ajustes, envoltorios de plugins, puntajes sin uso de «Planificar una mezcla».
- **Pestaña «Tema por tema»** (decisión 4). El botón de secciones para «Planificar una mezcla» pasó al detalle de Biblioteca. Se perdió volver a analizar un tema ya analizado.
- **Python**: scripts de una sola vez y funciones sin llamador.
- **Gestión de librerías propias de PHA** (decisión 3).
- **Registro automático de las descargas en un `.m3u8`** y la «playlist de descarga activa» que todavía decidía qué pestaña abría Review. Los `.m3u8` existentes quedan y siguen agrupando sus temas.
- **Panel «Importar librería vieja»** con su trabajo de importación y los scripts que solo usaba él (decisión 7).
- **«Quitar de PHA», «Eliminar» y «Olvidar»**, reemplazados por **«Sacar tema»** (decisión 5): dos diálogos, el panel de Biblioteca y los comandos de borrar/olvidar de a uno. Arregla de paso que «Quitar de PHA» movía el archivo de audio de un tema que seguía en Rekordbox.

- **Destino fijo de Ajustes** («Playlist de Rekordbox»: playlist y carpeta) con su ruta de carpetas y el archivo de configuración que leía el envío a Rekordbox. Ahora la playlist se elige al importar (Descubrir y «Agregar archivos»), sin opción por defecto: tus fases, otra playlist, una nueva o «Decidir después» (queda en «Sin playlist»).


## Cobertura de controles (hecho, 2026-12-21)

- 271 de 271 controles de la app tocados por una prueba de navegador con efecto verificado
  (`npm run coverage:controls` falla si queda uno sin tocar). La corrida completa se confirmó estable en 4 corridas
  seguidas: las fallas que aparecieron fueron siempre de las pruebas (orden, estado, esperas), nunca de la app.
- **Un error real que apareció:** «Dudas · compás» daba dos colores distintos al contestar y al recalcular. Causa:
  `cue_plan_v1._segment_costs` recorría un `set` de etiquetas, así que un empate exacto de costo lo resolvía el orden
  interno del proceso (`PYTHONHASHSEED`). Ahora el empate lo gana la etiqueta que aparece primero en la sección. Pruebas:
  `tests/test_cue_plan_tiebreak_v1.py` y `tests/test_plan_determinism_lint_v1.py` (el lint falla si un módulo del plan
  recorre un `set` o usa `min`/`max` sin desempate explícito).
- `cue_plan_v1` y `cue_plan_adapter_v1` entraron a `HARM_CODE_FILES`: si cambian, los planes guardados quedan
  desactualizados. Se re-estamparon 201 planes sin recalcular (`restamp_harm_plans_v1.py --stamp-only --cue-plan`) y se
  recalcularon 2 (`220139152`: un cue pasó de `200` a `100`; `46876478` quedó igual). Backup en `C:\phc\backup_harm_plans_20261221`.

## Catálogo único de textos (hecho, 2026-12-21)

- **Dónde:** `frontend/src/texts/` (`T.<pantalla>.<archivo>.<texto>`; `index.ts` junta todo). Una frase con valores es
  una función (`T.library.libraryView.seleccionados(n)`); singular/plural en `T.common.elegir`.
- **Reglas permanentes:** `devserver/__tests__/looseTexts.test.ts` falla si un componente trae un texto propio
  (detector: `tools/text-scan.cjs`); `uiTerms.test.ts` falla si el catálogo o el código traen un término prohibido
  (lista ampliada: aprobación, vigente, HARM, «Bloque X», melodía/ritmo como código de color, nombres de constantes).
- **Cómo se movió:** `tools/texts-codemod.cjs` (mecánico: el valor del catálogo es exactamente lo que la pantalla mostraba).
  Para un texto nuevo que el detector marca: `node tools/texts-codemod.cjs --file=<archivo> --apply`.
- **Se borró:** `src/app/texts.ts` (sus textos pasaron al catálogo), «(root)» y «(untitled)» en inglés (ahora «(raíz)» y
  «(sin título)»), «MIN_POOL=4» en un mensaje al usuario.
- **Pendiente:** mensajes de Python y del servidor (no los mira el detector); palabras inglesas del juego de
  mezcla (Pivot, Play, Close, «DECK A») y del decorado de `CDJScreen` (PLAYER, TRACK, TEMPO, MASTER, KEY): decide mate.

## Pulido visual (2026-12-21)

- Subtítulos grises de las pantallas: de `textFaint` a `textDim` (más contraste).
- Leyenda de colores de Biblioteca: letra 11→12,5 y cuadritos 9→11.
- «Sin analizar» y los otros botones de pestaña van dentro de la fila de las tarjetas de zona (`ZonesBar` recibe `extra`).
- Árbol de listas: el texto cortado muestra el nombre completo al pasar el mouse.
- Panel de detalle de Biblioteca: altura máxima 48vh→42vh, para tapar menos filas.
- Ajustes: «✓» y «✗» (glifos de texto dentro del catálogo) reemplazados por íconos de lucide-react (`CheckCircle2`, `TriangleAlert`).
- **Se borró:** los glifos «✓ »/«✗ » de dos textos del catálogo; el bloque aparte de botones de pestaña en `PrepareView`.
- Verificación: `npm run check` (53/53), 31 pruebas de navegador (prepare, library, walk) sin fallas.
- Biblioteca: degradado de 24 px sobre el panel de detalle, para que una fila cortada se lea como borde de scroll. No se hizo scroll interno a filas enteras (deshace la decisión del 2026-10-14: Ctrl+F y scroll normal de la página).
