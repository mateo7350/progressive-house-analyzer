# Inventario de «Para revisar» — descripción completa, sin rediseño

Fecha: 9/12/2026. Escrito para mate y para Opus; ninguno de los dos necesita ver el código. Es **solo descriptivo**: no propone
cómo rediseñar nada (eso lo hace Opus). Todo lo que sigue lo leí en el código actual (`design-v1`, commit `908323a`) y lo cotejé con
los datos reales de la biblioteca (213 tracks). Donde no lo pude verificar, lo digo.

Vocabulario mínimo: un **track** es una canción de la biblioteca; un **cue** es una marca de color que PHA escribe en Rekordbox;
una **cuadratura** es un bloque de 32 pulsos (8 compases, ~16 segundos) al que PHA le asigna un color armónico o «voz».

---

## 1 — Mapa de la pantalla «Para revisar»

La sección «Prepare» tiene **dos pantallas hermanas**: **«Para revisar»** (lo que me pedís describir) y **«Escribir en Rekordbox»**
(aprobar y escribir). Comparten la lista de tracks pero no los filtros.

### 1.1 Encabezado
| Elemento | Qué significa | Qué espera de vos |
|---|---|---|
| «Para revisar (N)» | N = cantidad de **tracks** con dudas (no de preguntas). Muestra «…» mientras carga | Nada; es un contador |
| «Rekordbox está abierto / cerrado» | Si Rekordbox está abierto no se puede escribir | Cerrarlo solo cuando vayas a escribir |
| «Actualizar» | Vuelve a leer todo | Opcional: la lista se actualiza sola tras cada respuesta |
| «Seleccionar» | Modo para marcar varios tracks y «Eliminar/olvidar seleccionados» | Solo si querés sacar tracks de PHA |
| Banner naranja «No se pudo leer el análisis de N temas» / «Falló el análisis automático de Melodía…» | Avisos globales | Hoy no aparecen (0 casos reales) |

### 1.2 «Filtros ▾» (¡plegado por defecto!)
Al abrir la pantalla se ve solo un botón **«Filtros (Con dudas)»**, un buscador y la lista. **Todos los filtros de abajo están escondidos
hasta que se abre ese botón.** Dentro hay, de arriba abajo:

1. **Librería PHA** (solo si hay librerías creadas): Todas / cada librería / «Sin librería». Filtra la lista **y también los conteos** de todo lo demás.
2. **Playlist de Rekordbox**: Todas / cada playlist con su cantidad. Si Rekordbox está abierto no se pueden leer: dice «Cerrá Rekordbox para ver las playlists».
3. **Motivo** (los 8 botones, cada uno con su número):

| Botón | Qué significa para un DJ | Qué hacer | Cuántos hoy (reales) |
|---|---|---|---|
| **Con dudas** | Tracks donde PHA te hace al menos una pregunta (de cualquier tipo) | Abrir cada uno y responder | 47 |
| **Compás** | Dudas sobre dónde cae el «1» del compás (el track está bloqueado hasta que respondas) | Responder en «Dudas» | 0 |
| **Frase** | Dudas sobre dónde empieza cada frase de 4 compases | Responder en «Dudas» | 7 |
| **Voz** | Dudas sobre si un tramo tiene algo cantado | Responder en «Dudas» | 35 |
| **Conflicto de cue** | Un cue que habías tocado a mano choca con el plan nuevo | Nada se puede responder acá (ver 2.4) | 12 |
| **Para procesar** | El track no está listo para PHA: falta importarlo/analizarlo en Rekordbox, o se está recalculando | Hacer eso en Rekordbox, o «Olvidar» el track | 12 |
| **Errores del sistema** | Algo falló dentro de PHA (no es tu culpa ni tu decisión) | Nada; avisar | 0 |
| **Al día** | No hay nada pendiente | Nada | 154 |

**Cómo se relacionan:**
- «Con dudas» es la suma (sin repetir) de Compás + Frase + Voz + Conflicto de cue. Un track puede estar en **varios** de esos a la vez (un track con una duda de frase y tres de voz cuenta en «Frase» y en «Voz», una sola vez en «Con dudas»).
- Cada track está en **exactamente una** de las cuatro categorías grandes: Con dudas / Para procesar / Errores / Al día (47 + 12 + 0 + 154 = 213).
- Librería y playlist **achican la lista y todos los números**; el motivo elige qué parte de esa lista ver. Los tres actúan a la vez.
- Los números de los botones se calculan con las preguntas; mientras cargan muestran «…».

### 1.3 La lista (columna izquierda)
Cada fila es un track:
- **Nombre** (artista — título).
- **Chips de color** (etiquetas chicas) con lo que PHA encontró. Hoy, en la práctica, casi nunca hay chips: el único que aparece en datos reales es **«Compás/frase»** (7 tracks, naranja), que es la misma duda que ya se ve como pregunta de «Frase». Para los tracks que no están listos hay un chip de estado: «Compás sin resolver» (naranja), «Importá o analizá en Rekordbox» / «No está en Rekordbox» / «Recalculando…» (gris), «Error del sistema» (rojo).
- **«N cues»**: cuántos cues propone PHA para ese track (máximo 10, que es el límite de Rekordbox).
- En «Para procesar» aparece además un botón **«Olvidar»** (saca el track de PHA; pide confirmación).
- Una barra de color a la izquierda marca el track abierto.

### 1.4 El panel de detalle (columna derecha)
Arriba: nombre, de qué biblioteca viene («vieja»/«nueva»), estado de la decisión («Sin aprobar», «Aprobado», «Corregido» o **«Decisión vieja»**) y cuántos cues propone; un botón para borrar el track.

Debajo hay **dos pestañas**:

**«Dudas (N)»** — las preguntas de ese track, una tarjeta por pregunta, ordenadas por posición en el track (detalle en la sección 2). Arriba hay un reproductor de audio. Se abre sola si el track tiene preguntas.

**«Corregir cues»** — lo que se ve si no hay preguntas (o si la elegís): el reproductor + una línea de tiempo con las cuadraturas coloreadas, un botón **«Editar cuadraturas»** (cambiar el color de una cuadratura a mano), la pregunta fija **«¿Está bien así?»** con el botón de aprobar (**«Guardar cambios»**) y **«Siguiente track ▶»**, y un botón **«⋯ Cues»** que abre un panel lateral para quitar un cue concreto o «volver a la propuesta». Si el track tiene «Decisión vieja» aparece un aviso amarillo («Tu decisión quedó vieja porque cambió el análisis o la grilla…»). Si cambiaste respuestas de voz hay un desplegable «Ver cambios (N) — por tus respuestas de voz».

Las dos pestañas se **desactivan** (y aparece «Este track no tiene correcciones pendientes») solo cuando el track está aprobado, sin preguntas y sin decisión vieja.

### 1.5 La otra pantalla: «Escribir en Rekordbox»
Filtros propios: **Pendientes de escribir** (aprobados que Rekordbox todavía no tiene), **Aprobados**, **Todos los escribibles**. Botón grande **«Escribir los N pendientes de …»** (pide confirmación con los nombres; no funciona con Rekordbox abierto). Cada fila muestra «Escrito ✓» o «Pendiente». Es el único lugar desde donde se escribe.

---

## 2 — Las preguntas de «Dudas», una por una

Cómo responder funciona igual para las tres que se contestan: al hacer clic aparece «Guardando y recalculando el tema…», el servidor guarda tu respuesta **y recalcula el track en el mismo momento**, la pregunta desaparece, se muestra arriba una línea de resultado, y la lista y los contadores se actualizan solos (no hay que apretar «Actualizar»). Tarda **de 1 a unos pocos segundos**; la primera vez que se calcula un track puede llevar **un par de minutos** (lo dice el mismo cartel). Dentro de cada tarjeta, «Escuchar» salta el reproductor a ese momento del track.

La línea de resultado dice, textualmente: **«Guardado y recalculado - ahora está: vigente.»** (el estado interno, sin traducir; ver fricciones).

### 2.1 Compás
- **Qué pregunta:** PHA no logra decidir dónde cae el «1» del compás (las fuentes de evidencia —la grilla de Rekordbox y los «golpes de bombo»— se contradicen). Mientras no respondas, **el track no genera cues** («Compás sin resolver»).
- **Opciones:** (a) **Candidatos**, uno por cada posición posible, rotulados por su origen («Rekordbox + 1 ancla», «2 anclas (en 1:34)») para que los escuches; (b) **«Corregí la grilla en Rekordbox»** — explica que quizás la grilla está corrida y que ningún candidato sirve; si la corregís en Rekordbox, el track se recalcula solo y la pregunta se cierra; (c) **«No se puede saber»** — cierra la pregunta y se queda con el valor que ya tenía Rekordbox.
- **Después:** el track pasa de «Compás sin resolver» a «Al día» y le aparecen cues.
- **Hoy:** 0 preguntas de compás abiertas en datos reales.

### 2.2 Frase (la que viste con el reproductor y las anclas)
- **Qué es una «frase»:** en esta música, un bloque de **4 compases** (16 pulsos) donde suelen entrar y salir los elementos. PHA ya sabe dónde está el compás «1»; acá duda de **en cuál de los compases cae el comienzo de cada frase** (hay 4 formas posibles de agrupar).
- **Qué es un «ancla»:** un momento del track donde el **bombo vuelve a entrar después de un silencio** y arranca una racha regular de golpes, y además otro elemento (un bajo, un crash, un cambio armónico) marca ese mismo punto. Cada ancla «vota» por la agrupación en frases que le parece correcta.
- **Por qué «1 ancla» o «2 anclas»:** el rótulo de cada candidato cuenta **cuántas anclas votan por él**. Hay un candidato por cada agrupación distinta que alguna ancla defiende. Si dos anclas discrepan, ves dos candidatos (por ejemplo «1 ancla (en 2:10)» y «1 ancla (en 4:32)»); si hay conflicto es porque las anclas, tomadas por separado, no coinciden. **«1 ancla» es la evidencia más débil posible** (un solo punto); el rótulo no dice cuánta confianza tiene el voto, solo cuántos lo respaldan. No hay un candidato de «Rekordbox» como en compás: la grilla de Rekordbox no opina sobre frases.
- **Elegir un candidato:** tu elección pasa a ser la agrupación en frases del track; los cues se recalculan alineados a ese comienzo de frase (pueden correrse de lugar) y la duda desaparece.
- **«No se puede saber»:** cierra la pregunta **sin mover nada**: el track se queda con la agrupación que ya tenía. No es una respuesta equivalente a ninguno de los candidatos; es «no cambies nada y no me lo vuelvas a preguntar».
- **Hoy:** 7 preguntas (7 tracks).

### 2.3 Voz
- **Qué pregunta (texto actual):** «¿Hay algo cantado que chocaría con otra voz? (Los recortes cortos no cuentan.)»
- **Definición oficial (decidida el 7/12):** «voz» es algo cantado que chocaría con otra vocal en una mezcla; los recortes cortos no cuentan.
- **Qué tramo:** una cuadratura (~16 s), mostrada con su posición («Compás 41 · pulso 1») y «Escuchar».
- **Opciones:** **«Sí hay voz»**, **«No hay voz»**, **«No se puede saber»** (cierra y se queda con lo que dice el detector automático).
- **Si es una respuesta vieja que PHA re-pregunta**, la tarjeta suma una línea gris: «el 28/9 dijiste «hay voz» en 2:10–2:26». Hoy 61 de las 84 preguntas de voz son de este tipo; las otras 23 son tramos donde el detector está justo en duda.
- **Después de responder:** el tramo queda coloreado (si dijiste «no hay voz») o como «voz» (rosa), los cues se recalculan, y tu respuesta **siempre gana** sobre cualquier regla automática.
- **Hoy:** 84 preguntas en 35 tracks.

### 2.4 Conflicto de cue
- **Qué es:** habías **borrado o movido a mano un cue** de un track; PHA volvió a calcular y su plan nuevo pone un cue justo ahí (o no logra reconciliar tu cambio con el plan nuevo). Mensajes: «El plan nuevo pone un cue donde habías borrado uno antes», «Habías movido/fijado un cue a mano - todavía no reconciliado con el plan nuevo».
- **Opciones:** **ninguna** (solo informativa). El texto dice: «Sin acción acá - escuchá y, si no estás de acuerdo con el plan nuevo, corregí el cue directamente en Rekordbox.»
- **Después:** no cambia nada al ver la tarjeta. **No encontré en el código ninguna forma de «cerrarla» desde la pantalla**; qué pasa si corregís el cue en Rekordbox y recalculás no lo verifiqué.
- **Hoy:** 17 avisos en 12 tracks. Esos 12 tracks cuentan como «Con dudas» aunque no haya nada que responder.

---

## 3 — Inventario de TODOS los estados y banderas posibles

### 3.1 Estado de un track (lo produce el almacén de planes HARM; seis valores)
| Estado interno | Cómo se ve | Categoría | Origen | ¿Le llega al usuario? |
|---|---|---|---|---|
| `vigente` | «Al día» (sin chip) | Con dudas o Al día | El plan se calculó con el código, el audio, la grilla y tus respuestas actuales | Sí |
| `bloqueado` | «Compás sin resolver» | Con dudas | El compás no se pudo resolver | Sí (pregunta de compás) |
| `desactualizado` | «Recalculando…» | Para procesar | Cambió el código, la grilla o una respuesta desde que se calculó | Sí |
| `pendiente_de_reanalisis` | «Importá o analizá en Rekordbox» | Para procesar | Todavía no hay plan HARM | Sí |
| `no_importado_a_rekordbox` | «No está en Rekordbox» | Para procesar | El track no tiene ID de Rekordbox | Sí (con «Olvidar») |
| `fallo` | «Error del sistema» | Errores | El cálculo falló o el plan no pasó el validador HARM | Sí |

### 3.2 Banderas («chips») que el backend sabe producir sobre un track vigente
Revisé una por una si **hoy puede** dispararse. La palabra clave es «hoy»: varias existen en el código y en las etiquetas de pantalla pero **ya nada las produce**.

| Bandera | Qué diría | ¿Se dispara hoy? | Llega al usuario |
|---|---|---|---|
| `UNIFIED_PHASE` «Compás/frase» | Conflicto de compás o frase sin resolver | Sí: 7 tracks | Chip + pregunta de Frase (o de Compás) |
| `OVER_LIMIT` «Más de 10 cues» | El plan propone más de 10 cues y no se pudo comprimir | No (los 27 planes que superan 10 se comprimen) | Chip si ocurriera |
| `ARC_LOW_BAND_FALLBACK` «Color por banda grave» | El color salió de los graves porque los medios/agudos no tenían energía | Programada, **0 casos reales** | Chip si ocurriera |
| `ARC_LOW_CONFIDENCE` «Confianza baja en el color» | Ajuste de escala dudoso | **No:** el cálculo ya no genera su insumo (esas ventanas pasan a color neutro) | No |
| `LARGE_OFFSET` «Desfase grande» | La grilla de Rekordbox está corrida respecto del audio | **No** en el flujo HARM actual (su insumo no se calcula) | No |
| `VOCAL_ANSWER_CHANGED`, `QUESTION_ANSWER_CHANGED` | «Cambió por tu respuesta de voz / de melodía-ritmo» | **No** (el marcador que las enciende ya no se genera; hay un desplegable «Ver cambios» aparte) | No |
| `CONTEXT_UNREADABLE` | No se pudo leer el análisis | **No** en HARM | No |
| `NOT_IN_REKORDBOX`, `NO_GRID` | Falta importar / falta la grilla | Solo en tracks no listos; en la práctica los cubre el estado (3.1) | Vía el estado |
| `SHIFT_AMBIGUOUS`, `SNAP_FAILED`, `MELODY_*`, `KICK_FILTER_POSSIBLE`, `RHYTHM_EDGE`, `MELODY_PENDING`, `RHYTHM_BANDS_PENDING`, `VOCAL_QUESTIONS_PENDING`, `ARC_COMPRESSED`, `ARC_NONADJACENT_TIE` | (esquema H/V/R anterior) | **Eliminadas del backend**; sus textos siguen definidos en pantalla | No (etiquetas huérfanas) |

### 3.3 Cosas que PHA calcula y guarda en el plan pero **no llegan a ninguna pantalla** (o llegan por canales indirectos)
| Qué es | Tamaño real | Qué significa | ¿Llega? |
|---|---|---|---|
| **Empates entre arcos no vecinos** (`nonadjacent_tie`) | 177 ventanas en 84 tracks | En esa cuadratura el análisis armónico no puede decidir entre dos colores que no son vecinos en el círculo de quintas | **No.** Su bandera se eliminó; no hay pregunta ni chip. *(Corrección: más arriba, en una conversación anterior, dije que aparecerían como preguntas nuevas; no es así.)* |
| **Planes comprimidos** (`harm_compressed` / `cue_plan_detail`) | 27 planes | PHA tuvo que ocultar cambios de color para no pasar de 10 cues; guarda qué ocultó, con la distancia y los «puentes de voz» | Solo por el número de cues; la lista de lo ocultado no se muestra |
| **Respuestas de voz reemplazadas** (`human_vocal_replaced`) | 210 ventanas, 63 tracks | Respuestas viejas «hay voz» que PHA dejó de usar (cobertura < 0,30), con el motivo | Solo el desplegable «Ver cambios»; no hay lista de «lo que reemplacé» |
| **Fase automática «informativa»** (`unified_phase` con severidad `informativa`) | 11 tracks | PHA corrigió la fase sola, sin pedir nada | No verifiqué dónde se muestra; en el listado el campo viene vacío |
| **Frase «insuficiente»** | 112 tracks | No hay anclas suficientes para decidir frases (no es un conflicto) | No |
| **Frase / compás confirmado, autocorregido, sin verificar, no evaluada** | 74 / 3 / 5 / 5 tracks | Distintos grados de seguridad de la fase | No (solo el conflicto) |
| **Orden inválido de límites de sección** (`section_plan.order_conflict`) | 0 (nunca hubo marcas) | Marcaste los límites en orden imposible | No |

### 3.4 Estados de una **decisión** tuya (las respuestas que PHA guarda)
- **Nivel («kind»):** `voz`, `frase`, `compas`, `cue`, `seccion`. Hoy hay guardadas 406 de voz, 3 de frase, 26 de cue y **0 de sección**.
- **Respuesta que cierra:** «No se puede saber» (`no_se_puede`) cierra la pregunta y adopta el valor conservador.
- **Qué hizo PHA con ella (`consumed_status`):** `unconsumed` (nadie la usó todavía; si queda así, es un error del sistema que PHA registra), `respetada` (entró en el plan) o `conflicto` (el plan no pudo respetarla tal cual). **Regla nueva (7/12): toda decisión en «conflicto» debe tener un destino visible** (una pregunta en Dudas, una nota «retenida» o un registro «reemplazada» con motivo). Hoy hay 290: 45 de voz hacia pregunta, 223 de voz «reemplazada» (visibles solo en el plan guardado), 22 de cue hacia pregunta; 0 mudas.

### 3.5 Estados de **aprobación y escritura** de un track
- **Decisión de aprobación:** `pending` («Sin aprobar»), `approved` («Aprobado»), `corrected` («Corregido»). Hay además **«Decisión vieja»** (`stale`): la aprobación se hizo contra un plan que ya cambió. Hoy hay **173** aprobaciones viejas de ese tipo (todas de antes del cambio a HARM del 2/11) y solo 3 aprobaciones vigentes.
- **¿Se puede escribir? (`eligible`):** sí si no tiene dudas y nadie editó cues a mano en Rekordbox. Razones por las que no: «Tiene dudas: revisalas», «Edición manual detectada en Rekordbox…».
- **Marca de escritura:** «Escrito ✓» / «Pendiente».
- **Resultado del chequeo previo a escribir:** `WOULD_WRITE`, `NOOP_ALREADY_CURRENT` («Ya está al día»), `REVIEW_MANUAL_EDIT_DETECTED`, `REVIEW_TOO_MANY_CUES`, `PENDIENTE_DE_ANALISIS`.
- **Razones por las que el botón «Escribir» está apagado** (cada una con su texto): Rekordbox abierto; escribiendo; aprobación sin guardar; vista previa vieja; decisión vieja; sin cambios sin confirmar; no conectado a Rekordbox.
- Hay además un **aviso persistente rojo** si falló el guardado de una aprobación, y un diálogo de confirmación con los nombres antes de escribir.

### 3.6 Alarmas internas (no son pantalla)
Al terminar cada corrida de recálculo, PHA cuenta: decisiones sin consumir (error), **conflictos mudos** (error, y la corrida falla), tracks fallidos y un resumen por tipo. Esto va a archivos de registro, no a la app.

---

## 4 — Estado de «Secciones de energía» (intro / build-up / main / build-down / outro)

**Confirmado: el backend sigue como se sabía y no cambió desde el 11/11.** El frontend **sigue sin cablearse**.

Lo que existe y funciona (con tests):
- **Las cuatro transiciones**: `intro→build-up`, `build-up→main`, `main→build-down`, `build-down→outro`. Cada una se guarda como una decisión de tipo «sección», con la respuesta «marcado» (con el segundo exacto que elegís) o «no existe» (ese track no tiene esa transición).
- **Ajuste a la grilla:** cada marca se lleva al **comienzo del bloque de 8 compases más cercano**, y la pantalla debería mostrar «quedó en el bloque que empieza en 3:12».
- **Orden:** si marcás las transiciones en un orden imposible (p. ej. el build-down antes del main), **ninguna se usa** y se avisa; nunca se aplica media marca.
- **Efecto en los cues:** las marcas válidas son **cortes obligatorios**: la compresión a 10 cues no puede fusionar cuadraturas a través de un límite de sección. **Prioridad al comprimir: voz > límites de sección > cambios armónicos** (la voz nunca se oculta; luego se respetan los límites; lo armónico se sacrifica primero). Si hay demasiadas restricciones, el track queda «irresoluble por secciones» y se informa.
- **Bonus de frase:** si las cuatro marcas coinciden en la misma posición de frase, eso sirve como respuesta a la duda de frase sin preguntarla aparte.
- **Lista de pendientes:** existe una función que devuelve, por track vigente, cuáles de las cuatro transiciones faltan marcar (pensada como pantalla opcional de «a medida que bajo música nueva», **no** como alarma).
- **Registro por API:** el servidor ya acepta guardar una marca de sección; hay una puerta de entrada (con validaciones y tests), solo que **nadie la llama**. Esa entrada guarda la marca pero, a diferencia de compás/frase/voz, **no recalcula el track al instante**: el mensaje dice «se recalcula… en la próxima corrida del Bloque D».

Lo que **no** existe: ninguna pantalla, botón, lista ni pregunta en la app para marcar o ver estas transiciones. No hay marcas guardadas en la biblioteca real (0). El texto de código dice que se dejó fuera de «Dudas» a propósito hasta que mate probara las marcas en una sesión real.

**Qué haría falta, en términos simples, para que mate pueda marcar las 4 transiciones desde la pantalla** (sin diseñar la solución):
1. Un lugar en la pantalla donde elegir un track y ver, para cada una de las cuatro transiciones, su estado: sin marcar / marcada en tal segundo / «este track no la tiene».
2. Una forma de **indicar el momento** en el audio (por ejemplo, tomar la posición actual del reproductor) y de decir «no existe».
3. Mostrar, después de marcar, **dónde quedó realmente** (el bloque de 8 compases al que se ajustó) y avisar si el orden es imposible.
4. Que al guardar se **recalcule el track** (hoy esta entrada no lo hace) para que los cortes se vean en el mismo momento, igual que con las otras respuestas.
5. Una lista de tracks con transiciones pendientes (la función existe; falta una ruta que la entregue al navegador y su pantalla), distinta de «Con dudas».
6. Decidir qué hacer con la palabra «Bloque D» y con los números de pendientes (que no se mezclen con los de dudas).

---

## 5 — Fricciones que noté mientras lo construía y probaba

Honestas, sin ordenar por importancia. Son insumo para Opus.

1. **Los filtros más importantes están escondidos.** «Con dudas / Compás / Frase / Voz / …» están dentro de «Filtros ▾», plegado al abrir la pantalla. Lo primero que se ve es una lista sin explicación de qué es cada cosa.
2. **Tres vocabularios para lo mismo.** La pantalla se llama «Para revisar», el filtro principal «Con dudas», las preguntas «Dudas», y el chip «Compás/frase». «Con dudas» y «Dudas» se leen casi igual pero uno es tracks y el otro preguntas.
3. **Se cuentan tracks, no preguntas.** «Para revisar (47)» son 47 tracks, pero hay 84 preguntas de voz + 17 de cue + 7 de frase = 108. Quien responde no sabe cuánto trabajo tiene realmente. Un solo track puede tener decenas de preguntas de voz.
4. **Dos pestañas dentro del track que no se explican.** «Corregir cues» y «Dudas»: para el DJ no es obvio cuál usar ni en qué orden. La pestaña se elige sola según si hay preguntas, y se desactivan las dos cuando el track está completo.
5. **«Conflicto de cue» es una pregunta sin respuesta.** Cuenta como «Con dudas», pero la tarjeta solo dice que corrijas en Rekordbox. 12 tracks están en «Con dudas» sin nada para hacer acá.
6. **Jerga técnica en los textos.** «Ancla», «frase», «cuadratura», «compás sin resolver», «residuo», «Bloque D» (aparece en mensajes), «plan», «HARM» (en «Decisión vieja / aprobación anterior al cambio a HARM»). Un DJ no sabe qué es un «ancla» ni qué pasa si elige «1 ancla (en 2:10)» contra «1 ancla (en 4:32)».
7. **El mensaje de éxito dice «ahora está: vigente».** Es el nombre interno del estado, no una frase para una persona. En otros casos dice «Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D».
8. **«No se puede saber» no se entiende qué hace.** En voz significa «me quedo con el detector»; en frase, «no muevas nada»; en compás, «uso lo que dice Rekordbox». La explicación está solo en un tooltip.
9. **Una respuesta puede cambiar mucho sin que se vea.** Las respuestas de voz viejas que PHA reemplazó (210 ventanas) y los 177 empates armónicos no tienen ninguna lista; solo el desplegable «Ver cambios». El DJ no sabe qué decidió PHA por su cuenta.
10. **Hay etiquetas y chips fantasma.** Las pantallas definen textos para banderas que ya no existen (Melodía, Ritmo, «Cues comprimidos», «Empate entre arcos no vecinos»), y otras banderas existen pero el código que las enciende ya no corre. Es difícil saber qué puede aparecer de verdad.
11. **«Decisión vieja» es ruido.** 173 tracks tienen una aprobación del 28/9 que quedó vieja por el cambio a HARM. Aparece en la lista de «Escribir» y en la pestaña, pero no dice qué hacer (volver a aprobar) ni por qué importa.
12. **Aprobar y escribir están en pantallas distintas.** El botón «Guardar cambios» está en «Para revisar», pero escribir en Rekordbox está en otra pantalla, y hay un tercer «Escribir en Rekordbox» suelto en un panel lateral de Prepare. Tres lugares con casi el mismo nombre.
13. **Lentitud y contadores «…».** La primera carga de la lista tarda (mucho antes de la optimización; hoy unos segundos), y los números muestran «…» hasta que llegan las preguntas. En las pruebas automáticas esto causó carreras (la lista y los números llegan en momentos distintos).
14. **Las preguntas de voz que se repiten.** Una respuesta vieja de 16 s se re-pregunta tramo por tramo, con la misma fraseología que la pregunta original; sin contexto de «ya te lo pregunté antes» más que la línea gris. Lo mismo para cualquier ventana donde el detector duda.
15. **Cambios de reglas sin aviso en la pantalla.** Esta semana cambió la definición de «voz» y 210 ventanas pasaron de rosa a color: la app no muestra un historial de «qué cambió PHA y por qué». Solo mate lo sabe porque lo decidió.
16. **Frases que parecen pregunta y son informativas.** El chip «Compás/frase» en la lista y la pregunta de «Frase» dentro del track son la misma cosa vista dos veces, con dos nombres.
17. **Error mío a corregir:** dije que 44 empates armónicos se verían como preguntas nuevas; en realidad no tienen ninguna salida a pantalla (3.3). Lo marco acá para que Opus no lo dé por sentado.

---

*Para Opus:* esta descripción no incluye propuestas. Los números salen de la biblioteca real al 9/12/2026, después de aplicar la política de voz (backup `data_2026-12-07_before_voice_policy`).
