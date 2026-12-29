// «Nueva playlist», a window in the middle: name and where it goes (no folder or an existing one), with the tracks chosen in the list when it
// was opened from them. One press of «Crear en Rekordbox» writes it (reviewApi.playlistCreate: all-or-nothing, with a
// backup, read back in Python). The rules are in newPlaylistLogic.ts.
import { useMemo, useState } from 'react'
import { colors, inputStyle } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { folderOptions, nameProblem } from './newPlaylistLogic'
import { loopsIds } from './playlistView'
import { writeFailure, type WriteFailure } from './writeFailure'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Select } from '../app/ui/Select'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'
import { Dialog } from '../app/ui/Dialog'

type Phase = 'editing' | 'saving' | 'saved'

export default function NewPlaylistPanel({ view, contentIds, initialParentId = null, onClose, onCreated }: {
  view: PlaylistView
  /** the tracks it is created with, in this order; empty = an empty playlist */
  contentIds: string[]
  /** the folder it was opened from */
  initialParentId?: string | null
  onClose: () => void
  /** a playlist was written: the screen reads Rekordbox again and shows it */
  onCreated: (playlistId: string) => void
}) {
  const t = T.library.biblio
  const n = T.library.newPlaylistPanel
  const [name, setName] = useState('')
  const [parentId, setParentId] = useState<string | null>(initialParentId)
  const [phase, setPhase] = useState<Phase>('editing')
  const [failure, setFailure] = useState<WriteFailure | null>(null)
  const [created, setCreated] = useState('')
  // PHA's «Loops» holds only what PHA writes there
  const folders = useMemo(() => {
    const loops = loopsIds(view)
    return folderOptions(view.tree.filter((f) => !loops.has(f.id)), n.alPrincipio)
  }, [view, n.alPrincipio])
  const problem = nameProblem(name, parentId, view.tree)
  const canCreate = problem === null
  const problemText = problem === 'invalid' ? n.nombreInvalido : problem === 'repeated' ? n.nombreRepetido : name.trim() === '' && name !== '' ? n.nombreVacio : ''
  const editing = phase === 'editing'

  const create = async () => {
    if (!canCreate) return
    setPhase('saving')
    setFailure(null)
    const res = await reviewApi.playlistCreate(name.trim(), parentId, contentIds)
    if (!res.ok) {
      setFailure(writeFailure(res, t.noSeCreo, t.noSeCambio))
      setPhase('editing')
      return
    }
    setCreated(res.data.name)
    setPhase('saved')
    onCreated(res.data.playlistId)
  }

  return (
    <Dialog label={t.nuevaPlaylist} locked={phase === 'saving'} onClose={onClose}>
      <div data-new-playlist style={{ fontSize: 13 }}>
        <h2 style={{ margin: '0 0 16px', fontSize: 17 }}>{t.nuevaPlaylist}</h2>
        {phase === 'saved' ? (
          <>
            <Notice kind="ok" role="status" data-new-playlist-saved style={{ marginBottom: 16 }}>{t.creada(created)}</Notice>
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}><Button autoFocus onClick={onClose}>{t.cerrar}</Button></div>
          </>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); void create() }} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, color: colors.textDim }}>
              {t.nombre}
              <input autoFocus style={inputStyle} value={name} disabled={!editing} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, color: colors.textDim }}>
              {t.dondeVa}
              <Select style={inputStyle} value={parentId ?? ''} disabled={!editing} onChange={(e) => setParentId(e.target.value === '' ? null : e.target.value)}>
                {folders.map((f) => <option key={f.id ?? 'root'} value={f.id ?? ''}>{`${'  '.repeat(Math.max(0, f.depth - 1))}${f.label}`}</option>)}
              </Select>
            </label>
            {problemText && <Notice kind="warn" role="alert" data-new-playlist-problem style={{ fontSize: 12 }}>{problemText}</Notice>}
            <div data-new-playlist-note style={{ color: colors.textDim }}>
              {contentIds.length > 0 && <div>{t.conEstos(contentIds.length)}</div>}
              {T.library.playlists.notaEscritura}
            </div>
            {failure && <ErrorBox {...failure} data-new-playlist-error onRetry={() => void create()} />}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <Button onClick={onClose} disabled={!editing}>{t.cancelar}</Button>
              <Button type="submit" kind="primary" disabled={!canCreate || !editing}>{editing ? t.crearEnRekordbox : t.creando}</Button>
            </div>
          </form>
        )}
      </div>
    </Dialog>
  )
}
