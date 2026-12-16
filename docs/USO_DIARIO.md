# Uso diario: cues de PHA en Rekordbox

**Regla de oro: Rekordbox manda sobre dónde están los pulsos; vos mandás sobre dónde empieza el compás cuando hay duda. La app nunca pisa una corrección tuya.**

## Flujo de cada día
1. **Descargá** el track. Desde **Descubrir** o **Biblioteca → Agregar archivos** elegís al importarlo a qué playlist de Rekordbox va (o *Decidir después*: queda en «Sin playlist»).
2. **Importalo en Rekordbox** y esperá a que termine de analizar (aparece la onda y el BPM).
3. **Abrí la app** con doble clic en `iniciar_pha.bat` (se abre solo el navegador; cerrar la ventana negra la apaga).
4. Entrá a **Preparar**. Arriba hay **tres zonas**; cada una es un número y se toca para abrirla:
   - **Para revisar**: las *preguntas* que solo vos podés responder (compás, frase, voz, conflicto de cue). El número cuenta preguntas, no temas.
   - **Listos para escribir**: los temas cuya escritura *cambiaría algo en Rekordbox*. **No hay que aprobar nada.** Un tema ya escrito y al día no aparece.
   - **Avisos**: temas que necesitan algo *fuera de PHA* (importarlos o analizarlos en Rekordbox, un error del sistema). No hay nada que responder acá.
   Si el track es nuevo, analizalo primero (Preparar → Sin analizar).
5. **Respondé las preguntas** (Para revisar → *Empezar a responder*). Se muestran **de a una**, con «Pregunta 2 de 3 de este tema · 12 de 34».
   - Voz: **S** = sí hay voz, **N** = no hay voz, **U** = *Que decida PHA*. Si hay varios tramos de voz seguidos, una tarjeta los responde juntos; **Uno por uno** los separa.
   - Compás / frase: elegí un candidato (**1–9**) y escuchá con **Espacio**. Si no podés saberlo: *Usá la grilla de Rekordbox* (compás) o *Dejá las frases como están* (frase). El compás es «¿dónde cae el primer tiempo fuerte?»; la frase es «¿dónde arranca un bloque de 4 compases?».
   - Conflicto de cue: **M** = *Mantener mi borrado*, **A** = *Aceptar el cue nuevo*.
   - **→ Saltear** deja la pregunta abierta y pasa a la siguiente. **Deshacer** (botón en el aviso de resultado, o **Ctrl+Z**) quita tu última respuesta, recalcula el tema y vuelve a preguntarla.
   Cada respuesta **recalcula el tema en el momento**. Debajo de cada tema, **Qué decidió PHA** lista lo que PHA resolvió por su cuenta y por qué (un cue fijado a mano que reemplazó, respuestas de voz viejas que quedaron fuera, qué ocultó la compresión de cues). No hay nada que responder ahí.
6. **Secciones de energía** (opcional, por tema): *Marcar secciones* abre las 4 transiciones sobre la misma onda. Se marcan desde la posición del reproductor (**1–4**), **N** = «este tema no la tiene». Las marcas son un **borrador** hasta tocar **Guardar secciones**; si salís del tema con marcas sin guardar, te avisa. Marcarlas puede cerrar solo la pregunta de frase de ese tema (el aviso de resultado lo dice). Al **Escribir en Rekordbox** van a **hot cues**: A Intro (principio del tema), B Build Up, C Main, D Build Down, E Outro. Si algo salió mal, **Deshacer la última escritura** (en «Listos para escribir», con Rekordbox cerrado).
7. **Cerrá Rekordbox** (y fijate que no quede su Agent en el área de notificaciones, junto al reloj).
8. Entrá a **Listos para escribir**. Abrí cualquier tema para ver su vista previa y tocá **Escribir los N listos…**. La escritura es **escalonada**: primero *Solo uno (para probar)* —elegí uno que tenga cues tuyos—, después *Unos diez*, después *Todos*. El cuadro lista los temas por nombre y exige tildar que entendés que PHA hace una copia de seguridad de Rekordbox antes de escribir. Es todo o nada. **Verificá**: debe decir «Guardado en disco: confirmado». Abrí Rekordbox y mirá los cues del track.

## Avisos: qué significa cada uno
- **Sin importar**: el track no está en Rekordbox. Importalo (o *Sacar* si no lo querés en PHA). **Sin analizar**: está en Rekordbox pero PHA todavía no lo calculó: Preparar → Sin analizar. **Sin grilla** (gris/naranja): Rekordbox todavía no analizó el track. Esperá a que termine (aparece la onda y el BPM).
- **Error del sistema** (rojo, solo errores reales): algo falló al calcular ese tema. Anotá el mensaje y no sigas escribiendo ese tema.
- Más de 10 cues: si PHA logra comprimir, lo cuenta en *Qué decidió PHA*; si no puede, es una **pregunta** (qué cues quitar), no un aviso.
- **Sacar tema** (en el tema abierto, en Biblioteca o con *Seleccionar* para varios) es la única forma de sacar algo. Antes de hacer nada muestra qué le va a pasar a cada tema. Si el tema está en Rekordbox pregunta si **también** sale de ahí: por defecto **No** (PHA deja de mostrarlo; Rekordbox y el archivo quedan como están). Con **Sí** se borra de Rekordbox (cerrado) y el audio va a la carpeta «Eliminados». Si no está en Rekordbox y PHA tiene su archivo, el audio va a «Eliminados» y se borran sus datos de PHA. No se deshace desde la app.

## Qué significan los chips de cada tema
- **Compás corrido / ambiguo**: los cues del análisis no caen en el pulso 1 de Rekordbox. Elegí en qué pulso empieza el compás de verdad.
- **Intro vacío**: el audio empieza después del primer pulso de la grilla. Suele resolverse solo con la regla de frase.
- **Alineado a la frase** (no es problema): la app movió todos los cues juntos a inicios de frase (cada 8 compases desde el primer sonido). **Frase incierta / Sin ancla de frase**: la app no pudo decidir sola; te la pregunta.
- **Desfase grande**: los cues están lejos del pulso de Rekordbox. Revisá que la grilla de Rekordbox sea correcta. **Pocos cues / Sin cues**: revisá que no falte ninguno.

## Voz
Cuando el sistema no está seguro de si una cuadratura tiene voz, te lo pregunta en **Para revisar**. La definición vale siempre: voz = una persona que *canta o habla con palabras*; no cuentan sintetizadores ni fragmentos sin palabras. «Que decida PHA» deja el resultado automático; Sí/No manda siempre.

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
- No cambies cues a mano en Rekordbox y después escribas desde la app sin mirar la vista previa: la escritura reemplaza los cues «PHA …» de ese track (los tuyos se respetan). Si movés o borrás un cue o un hot cue puesto por PHA, ese tema queda frenado como «edición manual».
- Si algo sale raro, **no sigas escribiendo**: mirá el mensaje, corré el chequeo del sistema y pedí ayuda con el mensaje a mano.
- Si aparece «Tipo de decisión desconocido»: la app abierta es más vieja que el código (no hay datos dañados). Cerrá la ventana negra y abrí `iniciar_pha.bat` de nuevo; las preguntas siguen donde estaban.
