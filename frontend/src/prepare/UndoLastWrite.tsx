// "Deshacer la última escritura": puts back what PHA's last write replaced, on the tracks it touched. Asks before
// doing it, since it writes Rekordbox. Everything it decides lives in harm_write_v1.undo_recorded_write().
import { useEffect, useState } from 'react'
import { buttonDisabled, buttonSmall, colors } from '../app/theme'
import { reviewApi, type LastWrite } from './reviewApi'
import { T } from '../texts'

const smallBtn = buttonSmall

export function UndoLastWrite({ rekordboxOpen, writing, writeMarker, onUndone }: {
  rekordboxOpen: boolean
  writing: boolean
  /** changes after every write from this screen, so the button is re-read */
  writeMarker: unknown
  onUndone: (contentIds: string[]) => void
}) {
  const [last, setLast] = useState<LastWrite | null>(null)
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [reads, setReads] = useState(0)

  useEffect(() => {
    let alive = true
    void reviewApi.lastWrite().then((r) => { if (alive) setLast(r.ok ? r.data.lastWrite : null) })
    return () => { alive = false }
  }, [writeMarker, writing, reads])

  async function undo(shown: LastWrite) {
    setBusy(true)
    const res = await reviewApi.undoWrite(shown.writtenAt)
    setBusy(false)
    setAsking(false)
    setMessage(res.ok ? res.data.message : res.message)
    setReads((n) => n + 1)
    if (res.ok) onUndone(shown.tracks.map((t) => t.contentId))
  }

  if (!last && !message) return null
  const blocked = rekordboxOpen || writing || busy
  const n = last?.tracks.length ?? 0
  return (
    <div data-undo-write style={{ marginBottom: 8, fontSize: 11.5, lineHeight: 1.6, color: colors.text }}>
      {last && !asking && (
        <button data-undo-write-open style={blocked ? buttonDisabled : smallBtn} disabled={blocked}
          title={rekordboxOpen ? T.prepare.undoLastWrite.cerraRekordboxParaDeshacer : undefined}
          onClick={() => { setMessage(null); setAsking(true) }}>
          {T.prepare.undoLastWrite.deshacerLaUltimaEscritura2(n, T.common.elegir.temaTemas(n === 1), new Date(last.writtenAt).toLocaleString('es-AR', { hour12: false }))}
        </button>
      )}
      {last && asking && (
        <div role="dialog" aria-label={T.prepare.undoLastWrite.deshacerLaUltimaEscritura} style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 8, padding: '8px 10px' }}>
          <div>{T.prepare.undoLastWrite.en}{n === 1 ? T.prepare.undoLastWrite.esteTema : T.prepare.undoLastWrite.estosTemas}{T.prepare.undoLastWrite.losCuesYHotCues}</div>
          <ul style={{ margin: '4px 0', paddingLeft: 18, maxHeight: 120, overflowY: 'auto' }}>
            {last.tracks.map((t) => <li key={t.contentId}>{t.name}</li>)}
          </ul>
          <div style={{ display: 'flex', gap: 8 }}>
            <button data-undo-write-confirm style={blocked ? buttonDisabled : { ...smallBtn, background: colors.lime, borderColor: colors.limeEdge, color: colors.onLime }} disabled={blocked} onClick={() => void undo(last)}>
              {busy ? T.prepare.undoLastWrite.deshaciendo : T.prepare.undoLastWrite.siDeshacer}
            </button>
            <button style={smallBtn} disabled={busy} onClick={() => setAsking(false)}>{T.prepare.undoLastWrite.cancelar}</button>
          </div>
        </div>
      )}
      {message && <div data-undo-write-result role="status" style={{ marginTop: 4, color: colors.textDim }}>{message}</div>}
    </div>
  )
}
