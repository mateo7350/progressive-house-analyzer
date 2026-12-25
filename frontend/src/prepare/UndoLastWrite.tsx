// "Deshacer la última escritura": puts back what PHA's last write replaced, on the tracks it touched. Asks before doing
// it, since it writes Rekordbox. Everything it decides lives in harm_write_v1.undo_recorded_write().
import { useEffect, useState } from 'react'
import { reviewApi, type LastWrite } from './reviewApi'
import { Dialog } from '../app/ui/Dialog'
import { Button } from '../app/ui/Button'
import { T } from '../texts'

/** The last write that can be undone. `marker` changes after every write or undo from the screen, so it is read again. */
export function useLastWrite(marker: unknown): LastWrite | null {
  const [last, setLast] = useState<LastWrite | null>(null)
  useEffect(() => {
    let alive = true
    void reviewApi.lastWrite().then((r) => { if (alive) setLast(r.ok ? r.data.lastWrite : null) })
    return () => { alive = false }
  }, [marker])
  return last
}

export function UndoDialog({ last, rekordboxOpen, onClose, onDone }: {
  last: LastWrite
  rekordboxOpen: boolean
  onClose: () => void
  /** `message`: what happened, as the writer says it. */
  onDone: (ok: boolean, message: string) => void
}) {
  const [busy, setBusy] = useState(false)
  const t = T.prepare.undoLastWrite
  const n = last.tracks.length

  async function undo() {
    setBusy(true)
    const res = await reviewApi.undoWrite(last.writtenAt)
    setBusy(false)
    onDone(res.ok, res.ok ? res.data.message : res.message)
  }

  return (
    <Dialog label={t.deshacerLaUltimaEscritura} locked={busy} onClose={onClose}>
      <div data-undo-write style={{ display: 'flex', flexDirection: 'column', gap: 12, fontSize: 14, lineHeight: 1.6 }}>
        <div>{t.en}{n === 1 ? t.esteTema : t.estosTemas}{t.losCuesYHotCues}</div>
        <ul style={{ margin: 0, paddingLeft: 18, maxHeight: 160, overflowY: 'auto' }}>
          {last.tracks.map((x) => <li key={x.contentId}>{x.name}</li>)}
        </ul>
        {rekordboxOpen && <div>{t.cerraRekordboxParaDeshacer}</div>}
        <div style={{ display: 'flex', gap: 8 }}>
          <Button data-undo-write-confirm kind="primary" disabled={busy || rekordboxOpen} onClick={() => void undo()}>{busy ? t.deshaciendo : t.siDeshacer}</Button>
          <Button disabled={busy} onClick={onClose}>{t.cancelar}</Button>
        </div>
      </div>
    </Dialog>
  )
}
