import { colors } from '../app/theme'
import { writeMark, type ReviewEntry } from './reviewLogic'
import { T } from '../texts'

/** "Escrito ✓" / "Pendiente" on a track row (Review list and Library): same data as the «Pendientes de escribir» filter. */
export default function WriteMarkPill({ entry }: { entry: ReviewEntry }) {
  const mark = writeMark(entry)
  if (!mark) return null
  const written = mark === 'written'
  return (
    <span
      data-write-mark={mark}
      title={written ? T.prepare.writeMarkPill.rekordboxYaTieneEstosCues : T.prepare.writeMarkPill.todaviaSinEscribirEnRekordbox}
      style={{ flex: 'none', fontSize: 9.5, fontWeight: 700, padding: '1px 7px', borderRadius: 999, whiteSpace: 'nowrap',
        background: written ? colors.goodWash : colors.inputBg, color: written ? colors.good : colors.warn }}
    >
      {written ? T.prepare.writeMarkPill.escrito : T.prepare.writeMarkPill.pendiente}
    </span>
  )
}
