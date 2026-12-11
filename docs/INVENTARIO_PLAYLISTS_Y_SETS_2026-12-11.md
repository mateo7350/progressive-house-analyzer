# Inventario de «playlists / armado de sets»: cómo funciona hoy

Fecha: 11/12/2026. Escrito para mate y para Opus; no hace falta ver el código. Es **solo descriptivo**: no propone cambios.
Sale del código de la rama `design-v1` (commit `0985676`) y de la app corriendo sobre una copia de los datos reales. Las
capturas son de esa copia, que no tiene internet ni la configuración local: por eso Discover aparece vacío y algunos campos de
Settings en blanco.

## Lo esencial

**PHA no tiene hoy ninguna pantalla para armar un set.** No se puede crear una playlist ordenada, poner temas uno detrás de
otro, reordenarlos, ver dos temas lado a lado para decidir si siguen, ni saber cuánto dura una selección. El armado de sets
ocurre fuera de PHA, en Rekordbox.

Lo que PHA hace alrededor de eso:

1. Agrupa temas en «librerías» propias (carpetas, sin orden).
2. Lee las playlists de Rekordbox para filtrar la pantalla Prepare.
3. Agrega los temas **nuevos** a una única playlist de Rekordbox, al importarlos.
4. Escribe en cada tema marcas de color y secciones, que se ven después en Rekordbox y en el equipo.
5. Tiene ejercicios de práctica de mezcla entre dos temas (Mix Trainer).

## Un límite de producto que conviene saber antes de auditar

Es una decisión vigente del proyecto: **PHA describe un mapa en el tiempo; el DJ lo interpreta.** No recomienda mezclas, no
calcula porcentajes de compatibilidad, no mezcla solo y no arma puntajes ocultos.

## Vocabulario

- **Librería (PHA):** carpeta propia de PHA. No existe en Rekordbox.
- **Playlist (Rekordbox):** lista de Rekordbox. PHA la lee; solo le agrega temas nuevos.
- **Cuadratura:** bloque de 8 compases (~16 segundos).
- **Memory cue de PHA:** marca de color en Rekordbox que dice qué suena desde ahí.
- **Hot cue de sección:** marca en un pad fijo (A=Intro, B=Build Up, C=Main, D=Build Down, E=Outro).

---

## 1. Las pantallas que existen

| Pantalla (menú) | Qué tiene que ver con armar un set |
|---|---|
| **Library** | Lista de todos los temas; librerías propias; envío de temas nuevos a Rekordbox |
| **Discover** | Buscar música en Bandcamp, ponerle rating y color, importarla |
| **Prepare** | Revisar y escribir cues de cada tema; filtrar por playlist de Rekordbox; escuchar un tema |
| **Mix Trainer** | Seis juegos de práctica |
| **Settings** | Elegir a qué playlist de Rekordbox van los temas nuevos |

## 2. Cómo está organizada la música hoy

Hay **dos sistemas paralelos** que no se conectan.

**Playlists de Rekordbox** (datos reales):

| Playlist | Temas |
|---|---|
| Todo › Warm | 35 |
| Todo › Groove | 111 |
| Todo › Peak | 33 |
| Todo › Closing | 18 |
| Test Armonía | 23 |
| Nuevos | 12 |
| Lista de reproducción de análisis CUE | 0 |

Warm, Groove, Peak y Closing son momentos de un set: ningún tema está en más de una. PHA no crea ni modifica esa
clasificación.

**Librerías de PHA:** Música actual (151), Test Armonía (50), Nuevos (0) y Sin asignar (16). Cada tema está en **una sola**.

Dos nombres se repiten en los dos sistemas y significan cosas distintas: «Test Armonía» (50 temas como librería, 23 como
playlist) y «Nuevos» (0 como librería, 12 como playlist).

## 3. Elegir temas: desde dónde se parte y qué se ve

### 3.1 Library

![Library](img/inventario_sets_2026-12-11/01_library.png)

- Parte de **toda la biblioteca** que PHA conoce (217 filas).
- Filtros: librería, estado de las secciones (sin marcar / parciales / completas) y buscador por título o artista.
- **No se puede filtrar por playlist de Rekordbox** desde acá.
- **No se puede ordenar por columna.** El orden es fijo: primero los temas con análisis al día y después alfabético.
- Columnas: Título, Artista, Cues, Secciones, Estado y Librería. En los datos de hoy casi todas las filas dicen
  «Decisión vieja · Pendiente».
- **No hay reproductor** en esta pantalla. No hay favoritos.

Con «Select tracks» se marcan varios y las únicas acciones son: mover a otra librería, «Enviar a Rekordbox» (solo temas
recién importados) y «Quitar de PHA».

![Selección múltiple](img/inventario_sets_2026-12-11/02_library_seleccion.png)

### 3.2 Qué datos de un tema existen y cuáles muestra PHA

Rekordbox ya tiene estos datos para casi toda la colección (231 temas), y **PHA no muestra ninguno en las listas**:

| Dato | Temas que lo tienen en Rekordbox | ¿Se ve en PHA? |
|---|---|---|
| Tonalidad | 230 | No |
| BPM | 227 | No (solo dentro de los juegos de Mix Trainer) |
| Color del tema | 211 | Solo en filas importadas que PHA todavía no analizó |
| Rating (estrellas) | 210 | Solo en esas mismas filas |
| Comentario | 141 | No |
| Playlist (momento del set) | 197 en Warm/Groove/Peak/Closing | Solo como filtro en Prepare |
| Duración del tema | — | No aparece en ninguna lista |

### 3.3 Abrir un tema

Al hacer clic en una fila de Library, la app **salta a Prepare**. Ahí se ve la onda, los cues de color, un reproductor y
«Escuchar completo».

![Tema abierto desde Library](img/inventario_sets_2026-12-11/03_tema_abierto_desde_library.png)

En la captura se abrió «Insanity»: el panel de la derecha muestra ese tema, pero la lista de la izquierda es «Para revisar» y
no lo contiene. Para volver a elegir hay que ir otra vez a Library (el filtro y la búsqueda se conservan).

### 3.4 Prepare con filtros

![Filtros de Prepare](img/inventario_sets_2026-12-11/04_prepare_filtro_playlists.png)

Detrás del botón «Filtros» (plegado) se puede acotar por librería de PHA, por **playlist de Rekordbox** y por estado de
secciones. Es el único lugar de la app donde se ve «los temas de Warm», por ejemplo. Dos condiciones:

- Esos filtros actúan sobre las zonas de trabajo («Para revisar», «Listos para escribir», «Avisos»), que muestran temas con
  algo pendiente. Un tema ya escrito y sin preguntas no figura en ninguna, así que **la lista no es la playlist completa**.
- Con Rekordbox abierto, las playlists no se pueden leer.

## 4. Ordenar y reordenar

**No existe.** PHA no permite ordenar a mano ninguna lista ni guarda un orden. Cuando agrega un tema nuevo a una playlist de
Rekordbox, lo agrega y nada más. Todo reordenamiento se hace en Rekordbox.

## 5. Ayuda para ver si dos temas combinan

### 5.1 Lo que PHA escribe en cada tema

Es la ayuda principal, y **se consume fuera de PHA** (Rekordbox y XDJ-AZ), tema por tema:

| Color del memory cue | Significa |
|---|---|
| Verde | Neutro (sin arco armónico claro) |
| Rosa | Voz |
| Rojo | Fa/Do |
| Naranja | Sol/Re |
| Amarillo | La/Mi |
| Aqua | Si/Fa# |
| Azul | Reb/Lab |
| Violeta | Mib/Sib |

- El comentario del cue puede decir el arco en cifrado americano, por ejemplo `G/D · Em/Bm`, o `Voz`. Es una función de
  hoy: los temas escritos antes todavía no lo tienen.
- Los hot cues A–E marcan las secciones, solo en los temas donde mate las marcó (hoy casi ninguno: 200 sin marcar).
- El «arco» resume qué notas suenan juntas en ese tramo. No dice qué instrumento las toca ni es la tonalidad del tema.

### 5.2 Dentro de PHA

- Los colores se ven sobre la onda, **de un tema por vez**.
- No hay comparación entre dos temas, ni filtro «temas con este arco», ni resumen armónico por tema en las listas.
- **No hay leyenda de colores en Prepare.** El botón «?» de la onda explica la grilla y las líneas, no qué significa cada
  color.

![Ayuda de la onda](img/inventario_sets_2026-12-11/10_ayuda_de_la_onda.png)

- No hay nada sobre energía de un tema respecto de otro, ni duración total de una selección.

### 5.3 Mix Trainer

Son juegos de práctica, no herramientas de preparación. Los que usan dos temas reales (218 disponibles):

- **Pivot Match** y **Free Pivot / Energy Continuity:** elegir dónde lanzar el segundo tema; el segundo compara el nivel de
  energía antes y después.
- **Full Mix Planning:** planificar la transición completa entre un tema A y uno B. Los temas se eligen de dos listas
  desplegables. **El plan no se guarda**: se pierde al salir (solo se recuerdan las preferencias de ayuda).

![Full Mix Planning](img/inventario_sets_2026-12-11/09_full_mix_planning.png)

**Los juegos de colores enseñan un código distinto al que PHA escribe hoy.** «Color Meaning» y «Color Compatibility» usan
Melodía / Voz / Ritmo (por ejemplo, naranja = melodía + voz), y su regla de compatibilidad cuenta letras compartidas. Los
cues actuales significan arcos armónicos (naranja = Sol/Re).

![Color Compatibility](img/inventario_sets_2026-12-11/08_color_compatibility.png)

## 6. Guardar, exportar y sincronizar

| Qué | Dónde queda | ¿Llega a Rekordbox? |
|---|---|---|
| Librerías de PHA | Solo en PHA | No |
| Tema nuevo importado | PHA + playlist elegida en Settings | Sí, se agrega a esa playlist |
| Memory cues y hot cues | PHA y, al apretar escribir, Rekordbox | Sí |
| Playlists existentes de Rekordbox | Rekordbox | PHA solo las lee |
| Plan de mezcla de Full Mix Planning | No se guarda | No |

La playlist de destino se configura en Settings (carpeta + nombre; hoy «Nuevos», en la raíz). Es **una sola para todo**: no se
elige tema por tema al importar.

![Settings](img/inventario_sets_2026-12-11/05_settings.png)

En esa misma pantalla, «Importar librería vieja al Mix Trainer» deja elegir playlists de Rekordbox para registrar sus temas.

Quedan además unos archivos de playlist `.m3u8` de una versión anterior, que ya no tienen pantalla.

## 7. El recorrido real de un tema nuevo, paso a paso

Descrito a partir del código (la copia no tiene internet, así que Discover no se pudo capturar con resultados).

| Paso | Dónde | Quién |
|---|---|---|
| 1. Encontrar el tema y escucharlo | Discover | mate |
| 2. Comprarlo o bajarlo | Bandcamp, en el navegador | mate, fuera de PHA |
| 3. Ponerle estrellas y color (obligatorio) | Discover | mate |
| 4. Elegir el archivo descargado («Import Downloaded File») | Discover | mate |
| 5. Se crea en Rekordbox, en la playlist de Settings | Automático; espera a que Rekordbox esté cerrado | PHA |
| 6. Abrir Rekordbox y analizarlo | Rekordbox | mate, fuera de PHA |
| 7. PHA detecta que ya está analizado | Automático | PHA |
| 8. Lanzar el análisis de PHA | Prepare | mate |
| 9. Responder preguntas y, si quiere, marcar secciones | Prepare | mate |
| 10. Cerrar Rekordbox y escribir | Prepare | mate |
| 11. **Moverlo a Warm / Groove / Peak / Closing** | Rekordbox | mate, fuera de PHA |
| 12. **Armar y ordenar el set** | Rekordbox | mate, fuera de PHA |

Los archivos propios (WAV/AIFF) entran por «Agregar archivos» en Library y siguen desde el paso 3.

## 8. Pasos manuales, repetidos o de ida y vuelta

- Abrir y cerrar Rekordbox varias veces: cerrado para agregar temas, leer playlists en Prepare y escribir; abierto para
  analizar, clasificar y ordenar.
- Para mirar varios temas: Library → clic → Prepare → volver a Library → clic.
- Para saber el momento del set de un tema hay que filtrar en Prepare o mirar Rekordbox.
- Para saber tonalidad, BPM, estrellas o color de un tema ya analizado hay que mirar Rekordbox.
- Para comparar dos temas hay que abrirlos de a uno y recordar lo que se vio en el anterior.
- Clasificar en momentos del set y ordenar se hace entero en Rekordbox.

## 9. Cosas que no cierran, encontradas al hacer el inventario

No se cambió nada; quedan anotadas.

1. **12 temas figuraban como «Sin importar» y ya estaban en Rekordbox** (los de la playlist «Nuevos», analizados).
   **Corregido el 11/12:** PHA ahora los busca en Rekordbox por ruta, igual que a cualquier otro tema, y figuran en
   «Avisos ▸ Sin analizar» con un mensaje que dice lo que falta. Detrás apareció un problema más grande, descrito en el
   punto 4 de esta lista.
2. Los juegos de colores de Mix Trainer enseñan el código anterior (sección 5.3).
3. En la lista de Prepare hay al menos un nombre de artista con los acentos rotos («AdriÃ FalcÃ³»).
4. **Los temas que entran por Discover no llegan a tener plan de cues.** Los 201 temas con plan al día son de la
   biblioteca vieja; los 12 que entraron por Discover quedan sin plan. El cálculo del plan armónico saca la evidencia de voz
   solo de la biblioteca vieja, y el análisis de los temas nuevos guarda la suya en otro archivo (`vocal_native.json`) que ese
   cálculo nunca lee. Probado en la copia: al calcularlos, 11 de los 12 fallan con «sin evidencia de voz». Por eso los pasos
   8 a 10 de la sección 7 hoy no se completan para un tema recién importado. No se tocó.

---

## 10. Playlists de Rekordbox: ¿puede PHA leerlas, reordenarlas y escribirlas?

Investigación del 11/12, solo lectura sobre una copia de `master.db`. No se escribió nada y no se implementó nada.

### 10.1 Cómo están guardadas

Dos tablas, más un archivo:

| Qué | Dónde | Contenido |
|---|---|---|
| Las playlists y carpetas | tabla `DjmdPlaylist` | nombre, carpeta que la contiene (`ParentID`), posición entre hermanas (`Seq`), si es carpeta (`Attribute`), lista inteligente |
| Qué tema está en cada playlist y en qué orden | tabla `DjmdSongPlaylist` | una fila por cada tema en cada playlist: `PlaylistID`, `ContentID`, **`TrackNo`** (el orden), más un ID y un UUID propios |
| El árbol de carpetas y playlists | archivo `masterPlaylists6.xml`, al lado de `master.db` | un nodo por playlist con su carpeta y una marca de tiempo |

En tu biblioteca hay 8 entradas (una carpeta, «Todo», y 7 playlists), 232 filas de temas y ninguna lista inteligente. Hay 23
temas que están en más de una playlist.

### 10.2 ¿Se pueden leer?

**Sí, y PHA ya lo hace** (`playlists_readonly.py`): lee nombre, carpeta y qué temas tiene cada una, sin escribir nada y
también con Rekordbox abierto. Hoy:

- No usa el **orden** (`TrackNo`): para filtrar solo le sirve saber si un tema está o no.
- Prepare se niega a mostrarlas con Rekordbox abierto aunque técnicamente se podrían leer (Settings sí las lee abierto).

Mostrar una playlist con su orden real es lectura pura de datos que PHA ya tiene a mano.

### 10.3 ¿Se pueden escribir? Qué existe y qué no

**Agregar un tema al final de una playlist: ya existe y se usó en serio.** El envío a Rekordbox (`send_to_rekordbox_v1.py`)
crea o reutiliza una playlist y agrega temas, con estas garantías:

- copia de seguridad de `master.db` y de `masterPlaylists6.xml`, verificada con huella;
- una sola operación de todo o nada;
- relectura con una conexión nueva después de escribir, chequeo de integridad y archivo `RESTORE.txt`;
- exige Rekordbox y su Agent cerrados.

**Reordenar, sacar y mover entre playlists: no existe en PHA.** La librería que usa PHA (`pyrekordbox` 0.4.4) tiene funciones
para eso, pero:

- **El orden de tus playlists tiene huecos.** Warm, Groove, Peak y Closing tienen en total 32 saltos en la numeración
  (por ejemplo, temas 1…10 y después 12…18; seguramente quedan de temas que sacaste en Rekordbox, pero eso lo deduzco, no lo comprobé). La función de mover temas
  supone numeración sin huecos, así que con tus playlists reales puede dejar el orden mal. Habría que escribir una propia que
  renumere la playlist entera, 1…N, en una sola operación (Groove tiene 111 temas).
- La función de sacar un tema guarda los cambios por su cuenta apenas la llamás, así que no sirve para una operación de todo o
  nada con varios cambios.
- Mover un tema de una playlist a otra es borrar una fila y crear otra con ID y UUID nuevos.

**Las garantías que PHA ya tiene para los cues se podrían repetir con la misma idea:** una foto de lo que PHA dejó (ID, UUID y
posición de cada fila), reconocer lo suyo por ID y no por texto, detectar si mate cambió algo a mano en Rekordbox después, y
deshacer desde el respaldo de esa escritura. **Nada de eso existe todavía para playlists**; el deshacer en particular sería
código nuevo.

Dicho en palabras: el esqueleto seguro (respaldo, todo o nada, relectura, deshacer) se reutiliza, pero la parte de reordenar
y sacar es un camino de escritura nuevo.

### 10.4 Riesgos

Comprobados en tus datos:

- **Los huecos de tus playlists siguen ahí:** Rekordbox no los renumeró por su cuenta en todo este tiempo. Es un indicio
  de que no reordena solo, no una prueba de que respete lo que escriba PHA.
- **No hay filas marcadas como borradas** (`rb_local_deleted` = 0 en las 240 filas): Rekordbox borra de verdad.
- **No usa contadores de sincronización en la nube** (`usn` vacío en todas las filas) y `masterPlaylists6.xml` dice
  `AutomaticSync="0"`.
- **Rekordbox y su Agent tienen que estar cerrados** para escribir; la librería se niega si no.
- El archivo `masterPlaylists6.xml` hay que mantenerlo en sincronía: la librería lo actualiza al crear, borrar o mover
  playlists, y copia las marcas de tiempo al guardar. Reordenar temas dentro de una playlist no cambia el árbol, pero sí la
  marca de tiempo de la playlist.

**No comprobados (hacen falta pruebas con Rekordbox real):**

- Si Rekordbox, al abrirse, **reescribe o reordena** una playlist que PHA tocó, o rehace el XML. En el repo no encontré
  registro del caso de los cues que mencionás; si tenés el detalle de qué pasó exactamente, sirve para diseñar esta prueba.
- Si una playlist reordenada por PHA se ve igual en Rekordbox y, después de exportar, en el XDJ-AZ. El equipo lee el pendrive
  exportado, no `master.db`: cualquier cambio hay que volver a exportarlo.
- Cómo reacciona Rekordbox a filas creadas por PHA, que llevan sus propios contadores internos (`rb_local_usn`).

### 10.5 Cómo se probaría sin riesgo, si se decide avanzar

Con el mismo método que ya se usó para los colores de hot cue: escribir sobre una playlist de prueba (por ejemplo, una copia
de una real, creada para eso), con copia de seguridad y con vos mirando el resultado en Rekordbox y en el pendrive, antes de
tocar Warm, Groove, Peak o Closing. Toda escritura real necesita tu aprobación aparte.

## Qué no se pudo verificar

- La pantalla de Discover con resultados (la copia no tiene internet).
- Cómo arma mate hoy sus sets dentro de Rekordbox y en el equipo: eso no se ve desde PHA.
