# Guía corta: escritura real de cues PHA a Rekordbox (F20, 2026-11-11)

Esta es la guía operativa del escritor NUEVO (`harm_write_v1`/`review_api.cmd_write`), el único que hoy
escribe cues HARM reales a `master.db`. Desde 2026-12-09 también tiene pantalla: **Prepare → Listos para escribir**
(no hay paso de «aprobar»: «listo» = escribirlo cambiaría algo en Rekordbox), con escritura **escalonada** (un tema que tenga
cues tuyos → unos diez → el resto), lista por nombre y casilla obligatoria del backup. La misma guía de abajo vale para ambos
caminos (pantalla o funciones, por Claude Code a pedido de mate). Escrita después de
haber hecho la primera escritura real completa (Guy J, 139291053) y de haber pasado por un incidente real
de reversión por USB - el procedimiento de abajo incorpora esa lección.

## Antes de escribir, siempre

1. **Rekordbox cerrado.** `cmd_write()` lo chequea solo y rechaza si está abierto (`_need_closed_for_write`)
   - pero confirmalo vos también a simple vista (su ícono no debe estar en el área de notificaciones).
2. **Backup independiente desde Rekordbox mismo**, no solo el automático de PHA: *Library > Backup Library*.
   PHA hace su propio backup antes de cada escritura (`master.db.PHA-antes-de-escribir-<fecha>-<N temas>.bak`,
   en `%APPDATA%\Pioneer\rekordbox\`) - sirve para deshacer rápido, pero no reemplaza el backup real de
   Rekordbox para un desastre mayor.

## Cómo escribir

1. **Previsualizar** (nunca escribe nada): `api.cmd_write({"keys": [...]})`. Devuelve, por track: cuántos
   cues de PHA se reemplazan, cuántos nuevos se insertan, cuántos cues del usuario se conservan intactos
   (nunca se borran), y la razón de cada track que se salta (sin plan vigente, conflicto detectado, etc).
2. **Repasar el resumen.** Nada se escribió todavía en este paso.
3. **Confirmar.** `api.cmd_write({"keys": [...], "confirm": true, "literalConfirmation": "escribir",
   "confirmedRekordboxBackup": true})`. `literalConfirmation`/`confirmedRekordboxBackup` solo son
   obligatorios mientras la primera escritura real no esté revisada (ver más abajo) - esa misma llamada
   además limita a un track por vez hasta ese punto.
4. **Verificar con el motor fresco**: abrí una conexión nueva a `master.db` (nunca reusar la sesión que
   acaba de escribir) y confirmá los cues reales, antes de abrir Rekordbox a mirar.

## Cómo deshacer

`harm_write_v1.undo_last_write(db_path, content_ids, confirm=True)` restaura **solo** los cues de PHA de
los tracks dados, desde el backup más reciente (`latest_backup()`, que ya revisa ambos formatos de nombre
y elige por fecha real de modificación, nunca por orden alfabético). Nunca toca hot cues ni cues del
usuario, nunca toca otro track. Sin `confirm=True` solo informa qué haría, no restaura nada - usalo así
primero para confirmar que apunta al backup correcto antes de confirmar de verdad.

## Cómo exportar a un USB sin que se revierta nada (la causa real del incidente)

El incidente real: un USB que YA tenía ese mismo track exportado con cues viejos revirtió el cambio al
sincronizar, porque Rekordbox compara/sincroniza contra lo que el USB ya tiene. La causa no fue ningún
botón puntual de Rekordbox - fue el estado previo del USB.

- **Usá un USB limpio** para ese track, o uno que nunca haya exportado ese track con cues viejos antes de
  la escritura real de hoy.
- Si el USB ya tiene una exportación vieja del mismo track: **borrá esa pista del USB primero** (o
  reformateá/usá otro USB) antes de volver a exportar.
- Después de exportar, **verificá en el CDJ/XDJ mismo** (no solo en la pantalla de Rekordbox) que los
  cues que se ven son los nuevos.
- Si después de sincronizar algo no coincide: **no asumas qué botón lo causó** - diagnosticá primero
  (identidad de la base, cues vivos, timestamps de backups) y recién después, si el diagnóstico confirma
  el estado esperado, volvé a escribir con el mismo mecanismo ya validado arriba. Nunca reescribas a
  ciegas sin ese diagnóstico.

## Primera escritura real revisada (gate de una sola vez)

`api.cmd_confirm_write_reviewed({"note": "..."})` se llama una sola vez, a mano, después de que mate
confirmó a simple vista en Rekordbox que una escritura real quedó bien. Antes de eso, toda escritura real
exige literalConfirmation="escribir" + confirmedRekordboxBackup + un solo track por llamada. Después,
esas tres exigencias se levantan (una escritura normal ya no las pide) - pero el resto del procedimiento
de arriba (preview, backup, verificar con motor fresco, cuidado con el USB) se aplica siempre, no solo la
primera vez.
