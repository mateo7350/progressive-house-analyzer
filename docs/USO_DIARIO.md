# Uso diario: cues de PHA en Rekordbox

**Regla de oro: Rekordbox manda sobre dónde están los pulsos; vos mandás sobre dónde empieza el compás cuando hay duda. La app nunca pisa una corrección tuya.**

## Flujo de cada día
1. **Descargá** el track y dejalo en tu carpeta de música.
2. **Importalo en Rekordbox** y esperá a que termine de analizar (aparece la onda y el BPM).
3. **Abrí la app** con doble clic en `iniciar_pha.bat` (se abre solo el navegador; cerrar la ventana negra la apaga).
4. Entrá a **Prepare → Para revisar**. Si el track es nuevo, analizalo primero con *Analyze*.
5. **Revisá**: los tracks sin dudas se aprueban juntos con *Aprobar todos los que no tienen dudas*. Los que tienen dudas se abren uno por uno: mirá «Compás · pulso» de cada cue y corregí si hace falta (fase del compás, correr todos, mover o quitar un cue). Tocá **Aprobar**.
6. **Cerrá Rekordbox** (y fijate que no quede su Agent en el área de notificaciones, junto al reloj).
7. Tocá **Escribir en Rekordbox** (uno solo o *Escribir todos los aprobados*). Es todo o nada y hace una copia de seguridad antes.
8. **Verificá**: debe decir «Guardado en disco: confirmado». Abrí Rekordbox y mirá los cues del track.

## Qué significa cada bandera
- **Compás corrido / ambiguo**: los cues del análisis no caen en el pulso 1 de Rekordbox. Elegí en qué pulso empieza el compás de verdad o corré los cues.
- **Intro vacío**: el audio empieza después del primer pulso de la grilla. Suele resolverse solo con la regla de frase; revisá que los cues caigan en un inicio de compás.
- **Alineado a la frase** (no es problema): la app movió todos los cues juntos a inicios de frase (cada 8 compases desde el primer sonido). Es de confianza alta; igual mirá el resultado.
- **Frase incierta / Sin ancla de frase**: la app no pudo decidir sola; decidilo vos mirando la tabla por fase.
- **Desfase grande**: los cues están lejos del pulso de Rekordbox. Revisá que la grilla de Rekordbox sea correcta.
- **Pocos cues / Sin cues / Más de 10 cues**: revisá que no falte ninguno; con más de 10 tenés que quitar algunos (Rekordbox admite 10).
- **No está en Rekordbox / Sin grilla** (bloquean): importá el track y esperá a que Rekordbox termine de analizar.
- **Decisión vieja**: cambió el análisis o la grilla desde que aprobaste. No se borra: revisala y aprobala de nuevo.
- **Cambió por tu respuesta de voz**: contestaste una pregunta en Vocales y le cambió los cues a un track ya escrito; vuelve a Para revisar, nunca se reescribe solo.

## Vocales
Cuando el sistema no está seguro de si una cuadratura tiene voz, te pregunta en **Prepare → Vocales**: escuchá el fragmento, mirá el mini gráfico y contestá Sí / No / No sé (ayuda: voz cantada o hablada, no sintetizadores ni fragmentos sin palabras). "No sé" deja el resultado automático; Sí/No manda siempre. Para revisar y Vocales se pueden filtrar por playlist (pestañas arriba); el filtro elegido se recuerda.

## Copias de seguridad y cómo volver atrás
Antes de cada escritura se guarda `master.db.pha_sync_…bak` en `%APPDATA%\Pioneer\rekordbox\`. Para restaurar: **cerrá Rekordbox** y, en PowerShell, copiá esa copia encima de `master.db` (cada escritura deja un `RESTORE.txt` con el comando exacto en `output\rekordbox_sync_ui_v1\<fecha>\`). Las copias **nunca se borran solas**: podés borrar a mano las más viejas cuando confirmes que todo anda.

## Modo rápido de Prepare (PHA_PYTHON_WORKERS)
La app puede dejar **un proceso de Python siempre abierto** para las consultas de Para revisar y Vocales (listas, vistas previas, formas de onda): no tiene que arrancar Python en cada clic, así que casi todo responde mucho más rápido. Las escrituras (en Rekordbox, decisiones, respuestas de voz, librerías) siguen **exactamente como antes**, una por una.
- **Dónde se prende**: en `frontend\.env.local`, la línea `PHA_PYTHON_WORKERS=on`. Cambios en ese archivo se aplican al reiniciar la app (cerrá la ventana negra y abrí `iniciar_pha.bat` de nuevo).
- **Cómo volver atrás**: cambiá esa línea a `PHA_PYTHON_WORKERS=off` (o borrala) y reiniciá la app. Todo vuelve a funcionar como antes.
- **Memoria**: ese proceso usa **alrededor de 1 GB** mientras la app está abierta (guarda cargados los datos de voz). Se reinicia solo si pasa de 2 GB o después de 5000 consultas, y también si cambia el código de Python.
- **Protección automática**: si ese proceso falla **3 veces en 5 minutos** (se cuelga, se cae o responde algo inválido), la app vuelve sola al modo de antes hasta que la reinicies, y lo avisa en la ventana negra («se desactiva el proceso permanente por el resto de la sesión»). Cada consulta que falla se repite automáticamente por el camino de antes: la pantalla recibe la respuesta correcta, con algo más de demora.
- Al cerrar la app, ese proceso se cierra solo.

## Dónde está cada cosa
- Tus decisiones: `data\review_decisions\` (una por track; sobreviven a los re-análisis).
- Tus respuestas de voz: `data\vocal_answers\` (una por track, más `labels_export.csv` con todas juntas).
- Resultados de cada escritura: `output\rekordbox_sync_ui_v1\`.
- Chequeo del sistema: **Configuración → Revisar el sistema** (venv, ffmpeg, master.db, Rekordbox cerrado, espacio, copias acumuladas).

## Qué NO hacer
- **No escribas con Rekordbox abierto** (ni con su Agent): la app lo bloquea, pero si lo fuerzan otros medios se puede corromper la biblioteca.
- No borres ni muevas `master.db` ni las copias `.bak` mientras no estés segura/o.
- No cambies cues a mano en Rekordbox y después escribas desde la app sin mirar la vista previa: la escritura reemplaza los cues «PHA …» de ese track (los manuales y los hot cues se respetan).
- Si algo sale raro, **no sigas escribiendo**: mirá el mensaje, corré el chequeo del sistema y pedí ayuda con el mensaje a mano.
