# Punto 5: «Listos para escribir» y el escritor nuevo

**Estado:** construido y probado sobre copias. El escritor nuevo **no está en uso**: la app lo usa solo dentro de una
copia de prueba. Reemplaza al actual recién con el OK de mate. Nada se escribió en el Rekordbox real.

## Tiempos (sobre una copia, antes → después)

| Qué | Antes | Después | Meta |
|---|---|---|---|
| «Listos»: aparece la lista | con la comparación | 0,1 s | 1 s |
| «Listos»: botón listo, 9 / 50 / 152 tracks | 8 / 31 / 86 s | unos 4 s | 5 s |
| «Escribir», 9 tracks | 37 s | 5 s | 20 s |
| «Escribir», 50 tracks | 155 s | 14 s | 60 s |
| «Deshacer», 9 / 50 tracks | 9 / 30 s | 3 / 5 s | 5 s |

La mejora de «Listos» no depende del escritor nuevo; la de «Escribir» y «Deshacer», sí.

**Por qué tardaba:** la app abría y leía Rekordbox varias veces por cada track, y antes de escribir hacía dos repasos
completos de la tanda. El nuevo lo lee una sola vez, con la base bloqueada para otros desde que lee hasta que confirma.

## Cada revisión de hoy y quién la cubre

| Revisión de hoy | Qué error detecta | En el escritor nuevo |
|---|---|---|
| Rekordbox cerrado al empezar | escribir con Rekordbox abierto | igual |
| Rekordbox cerrado antes de confirmar (solo el programa) | que se abra en el medio | igual, y además mira el Agent |
| Repaso de la tanda antes de escribir | un track con dudas o cambiado a mano | la misma revisión, dentro de la escritura |
| Resumen antes de escribir | el plan cambió; primera escritura de la historia; nada para escribir | las mismas tres, dentro de la escritura |
| Huella del plan | escribir un plan distinto del mostrado | igual |
| (nueva) Cues mostrados | cualquier diferencia entre lo mostrado y lo que se va a escribir | frena toda la tanda |
| Audio leído entero | audio cambiado con mismo tamaño y fecha | igual |
| Grilla medida y revisada | grilla sin revisar o corrida | igual |
| Cue de PHA cambiado a mano | pisar un cambio de mate | igual |
| Relecturas de cada track antes de escribir | que algo cambie mientras se prepara | se sacan: con la base bloqueada no puede cambiar |
| Backup verificado | backup incompleto | igual, y además sin nada pendiente de volcar |
| Releer lo escrito antes de confirmar | un cue mal escrito | igual, leyendo de la base y no de memoria |
| Los otros cues de esos tracks, sin cambios | tocar un cue que no correspondía | **toda la base**, fila por fila |
| Releer con conexión nueva después de confirmar (solo lo agregado) | que no haya quedado en disco | **toda la base** igual a lo que se iba a confirmar, y cada track igual al plan |
| «No se escribió nada», comprobado | decirlo sin que sea cierto | comprobado contra toda la base |
| Registro de una escritura cortada | un corte en el medio | igual, y además se completa antes de mostrar la pantalla |

## Fallas provocadas (3 tracks, en copias)

| Falla | Escritor actual | Escritor nuevo |
|---|---|---|
| Rekordbox se abre en el medio | frena, no cambia nada | frena, no cambia nada |
| Se abre solo el Agent en el medio | **escribe igual** | frena |
| El proceso muere antes de confirmar | no cambia nada; después escribe | igual |
| El proceso muere después de confirmar | **los tracks quedan como «cambiados a mano» y no se destraban solos** | los reconoce como escritos |
| Un cue cambiado a mano después de mostrar | saltea ese track y escribe el resto | frena todo y vuelve a mostrar |
| Alguien cambia un cue mientras escribe | frena | no deja que lo cambie |
| El plan cambia después de mostrarse | frena | frena |
| Cambia solo el primer cue del plan | **escribe lo nuevo sin avisar** | frena |
| Audio cambiado, mismo tamaño y fecha | frena | frena |
| Disco lleno (en el backup y al confirmar) | frena, no cambia nada | igual |
| Un cue mal escrito | se da cuenta **después**: queda mal escrito | frena antes, no cambia nada |
| Otro track alterado | **no lo ve** | frena |
| Otra parte de la base alterada | **no lo ve** | frena |
| Un cue mal escrito al deshacer | queda mal | frena, no cambia nada |
| Otro track alterado al deshacer | **no lo ve** | frena |

Rekordbox o el Agent abriéndose, el disco lleno y el audio cambiado son simulados; los cortes del proceso, los cambios
a mano y las alteraciones de la base se provocaron de verdad sobre la copia.

## Mismo resultado

48 tracks (con hot cues) escritos con cada escritor en dos copias iguales: mismo contenido en toda la base salvo fechas e
identificadores, mismos registros guardados, y al deshacer las dos vuelven a lo que había.

## Lo que no está verificado

- Abrir en Rekordbox, o en el XDJ-AZ, una copia escrita por el escritor nuevo.
- El tiempo de las playlists de loops cuando además hay que escribirlas (ese código no cambió).
- «Deshacer» de 50 tracks queda en el borde de la meta (5 s).

## Con el OK

El escritor nuevo pasa a ser el único: se borra el camino viejo (la escritura, los dos repasos previos y la variable
`PHA_NEW_WRITER`). Archivo nuevo: `scripts/product/harm_write_v2.py`; pruebas: `tests/test_harm_write_v2.py`.
