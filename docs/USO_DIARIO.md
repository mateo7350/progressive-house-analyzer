# Uso diario: cues de PHA en Rekordbox

**Regla de oro: Rekordbox manda sobre dónde están los beats; vos mandás sobre dónde empieza el compás cuando hay duda. La app nunca pisa una corrección tuya.**

## Flujo de cada día
1. **Abrí la app** con doble clic en `iniciar_pha.bat` (se abre solo el navegador; cerrar la ventana negra la apaga).
2. **Importá** (con Rekordbox cerrado): **Biblioteca → + Agregar archivos** (o **Descubrir → Descargar de tu colección**): título, artista, estrellas, color y **Playlist de destino** (o *Decidir después*) → **Confirmar**. PHA lo manda **solo** a Rekordbox; si está abierto queda «Pendiente de que cierres Rekordbox» y reintenta.
3. **Abrí Rekordbox** y esperá a que analice el track (aparece la onda y el BPM). Después **cerralo**.
4. **Preparar → Sin analizar → Analizar todos** (o tildá y **Analizar seleccionados**). No escribe en Rekordbox. El plan de cues se arma solo, de a un track (unos 2 minutos cada uno), con la app abierta.
5. En **Preparar** hay **tres zonas**; cada una es un número y se toca para abrirla:
   - **Para revisar**: las *preguntas* que solo vos podés responder. El número cuenta preguntas, no tracks.
   - **Listos para escribir**: los tracks cuya escritura *cambiaría algo en Rekordbox*. Un track ya escrito y al día no aparece.
   - **Avisos**: tracks que PHA no puede escribir así (cambiado en Rekordbox, sin grilla, sin importar, error). No hay preguntas ahí.
6. **Respondé las preguntas** (Para revisar). Se muestran **de a una**; **Espacio** escucha el tramo.
   - Voz: **S** = sí hay voz, **N** = no hay voz. Si hay varios tramos seguidos, una tarjeta los responde juntos; **U** (*Uno por uno*) los separa.
   - Compás / frase: elegí un candidato (**1–9**). Si no podés saberlo: *Usá la grilla de Rekordbox* (compás) o *Dejá las frases como están* (frase).
   - Conflicto de cue: **M** = *Mantener mi borrado*, **A** = *Aceptar el cue nuevo*. **Grilla corrida**: corregí la grilla en Rekordbox, volvé y tocá **Corregí la grilla en Rekordbox**.
   - **→ Saltear** deja la pregunta abierta. **Deshacer** (o **Ctrl+Z**) quita tu última respuesta y vuelve a preguntarla.
   Cada respuesta **recalcula el track**. **Qué decidió PHA** lista lo que PHA resolvió solo y por qué; no hay nada que responder ahí.
7. **Secciones** (por track; sin las 4 no entra en las playlists de loops): **Marcar secciones** → **Marcar acá** en las 4 transiciones (**1–4**) o **No la tiene** (**N**) → **Guardar secciones** (hasta ahí son borrador). Van a **hot cues**: A Intro, B Build Up, C Main, D Build Down, E Outro.
8. **Cerrá Rekordbox** (y su Agent, junto al reloj). **Listos para escribir → Escribir los N listos…**: con varios, primero *Solo uno (para probar)*, después *Unos diez*, después todos; tildá la copia de seguridad. Es todo o nada. Debe decir **«Escrito en Rekordbox»**. Para volver atrás: **Deshacer la última escritura**.
9. **Playlists de loops** (**Biblioteca → Playlists de loops**): al abrir, PHA evalúa solo los tracks nuevos o recalculados (unos segundos). Revisá y tocá **Actualizar en Rekordbox** (cerrado). Si PHA no puede evaluar un track que ya estaba (faltan datos o secciones), lo **deja donde está** y lo avisa.

## Avisos: qué significa cada uno
- **Sin importar**: el track no está en Rekordbox. Importalo (o *Sacar* si no lo querés en PHA). **Falta análisis**: está en Rekordbox pero PHA todavía no lo calculó: Preparar → Sin analizar. **Sin grilla** (gris/naranja): Rekordbox todavía no analizó el track. Esperá a que termine (aparece la onda y el BPM).
- **Error del sistema** (rojo): algo falló al calcular ese track. Si el detalle dice que el plan «se calcula solo», esperá (unos 2 minutos por track pendiente, con la app abierta). Si sigue ahí, anotá el mensaje.
- Más de 10 cues: si PHA logra comprimir, lo cuenta en *Qué decidió PHA*; si no puede, es una **pregunta** (qué cues quitar), no un aviso.
- **Sacar track** (en el track abierto, en Biblioteca o con *Seleccionar* para varios) es la única forma de sacar algo. Antes de hacer nada muestra qué le va a pasar a cada track. Si el track está en Rekordbox pregunta si **también** sale de ahí: por defecto **No** (PHA deja de mostrarlo; Rekordbox y el archivo quedan como están). Con **Sí** se borra de Rekordbox (cerrado) y el audio va a la carpeta «Eliminados». Si no está en Rekordbox y PHA tiene su archivo, el audio va a «Eliminados» y se borran sus datos de PHA. No se deshace desde la app; un track sacado solo de PHA puede seguir en *Sin analizar*, y analizarlo no lo trae de vuelta.

## Qué significan los chips de cada track
- **Sin grilla**: Rekordbox todavía no analizó el track; no se puede escribir hasta que lo haga.
- **Compás/frase**: PHA no pudo decidir solo dónde empieza el compás o la frase y te lo pregunta en *Para revisar*.
- **Grilla corrida**: la grilla de Rekordbox no coincide con los golpes de kick. **Se arregla en Rekordbox**, no acá: corregí la grilla allá y volvé a analizar el track.
- **Más de 10 cues**: no entran todos los cues en el límite de Rekordbox; si PHA no logra comprimir, te pregunta cuáles quitar.
- **Color por banda grave**: el color de una cuadratura se decidió solo con la banda grave porque el resto no alcanzaba; miralo antes de escribir.

## Voz
Cuando el sistema no está seguro de si una cuadratura tiene voz, te lo pregunta en **Para revisar**. La definición vale siempre: voz = una persona que *canta o habla con palabras*; no cuentan sintetizadores ni fragmentos sin palabras. Tu Sí o No manda siempre.

## Copias de seguridad y cómo volver atrás
Antes de cada escritura se guarda `master.db.pha_sync_…bak` en `%APPDATA%\Pioneer\rekordbox\`. Para restaurar: **cerrá Rekordbox** y, en PowerShell, copiá esa copia encima de `master.db` (cada escritura deja un `RESTORE.txt` con el comando exacto en `output\rekordbox_sync_ui_v1\<fecha>\`). Las copias **nunca se borran solas**: podés borrar a mano las más viejas cuando confirmes que todo anda.

## Modo rápido de Preparar (PHA_PYTHON_WORKERS)
La app puede dejar **un proceso de Python siempre abierto** para las consultas de Para revisar (listas, vistas previas, formas de onda): no tiene que arrancar Python en cada clic, así que casi todo responde mucho más rápido. Las escrituras (en Rekordbox, decisiones, respuestas de voz, librerías) siguen **exactamente como antes**, una por una.
- **Dónde se prende**: en `frontend\.env.local`, la línea `PHA_PYTHON_WORKERS=on`. Cambios en ese archivo se aplican al reiniciar la app (cerrá la ventana negra y abrí `iniciar_pha.bat` de nuevo). **Cómo volver atrás**: cambiá esa línea a `PHA_PYTHON_WORKERS=off` (o borrala) y reiniciá la app. Todo vuelve a funcionar como antes.
- **Memoria**: ese proceso usa **alrededor de 1 GB** mientras la app está abierta (guarda cargados los datos de voz). Se reinicia solo si pasa de 2 GB o después de 5000 consultas, y también si cambia el código de Python.
- **Protección automática**: si ese proceso falla **3 veces en 5 minutos** (se cuelga, se cae o responde algo inválido), la app vuelve sola al modo de antes hasta que la reinicies, y lo avisa en la ventana negra («se desactiva el proceso permanente por el resto de la sesión»). Cada consulta que falla se repite automáticamente por el camino de antes: la pantalla recibe la respuesta correcta, con algo más de demora. Al cerrar la app, ese proceso se cierra solo.

## Dónde está cada cosa
- Tus respuestas (voz, compás, frase, cues, secciones): `data\human_decisions\` (una por track; sobreviven a los re-análisis; *Deshacer* marca la respuesta como revocada, nunca la borra).
- Decisiones y respuestas de la versión vieja: `data\review_decisions\` y `data\vocal_answers\` (solo historia).
- Resultados de cada escritura: `output\rekordbox_sync_ui_v1\`.
- Chequeo del sistema: **Configuración → Revisar el sistema** (venv, ffmpeg, master.db, Rekordbox cerrado, espacio, copias acumuladas).

## Qué NO hacer
- **No escribas con Rekordbox abierto** (ni con su Agent): la app lo bloquea, pero si lo fuerzan otros medios se puede corromper la biblioteca.
- No borres ni muevas `master.db` ni las copias `.bak` mientras no estés segura/o.
- No cambies cues a mano en Rekordbox y después escribas desde la app sin mirar la vista previa: la escritura reemplaza los cues «PHA …» de ese track (los tuyos se respetan). Si movés o borrás un cue o un hot cue puesto por PHA, ese track queda frenado como «edición manual».
- Si algo sale raro, **no sigas escribiendo**: mirá el mensaje, corré el chequeo del sistema y pedí ayuda con el mensaje a mano.
- Si aparece «Tipo de decisión desconocido»: la app abierta es más vieja que el código (no hay datos dañados). Cerrá la ventana negra y abrí `iniciar_pha.bat` de nuevo; las preguntas siguen donde estaban.
