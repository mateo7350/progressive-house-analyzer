// «Nueva playlist»: name and where it goes (the start or an existing folder), with the tracks chosen in the list when it
// was opened from them. One press of «Crear en Rekordbox» writes it (reviewApi.playlistCreate: all-or-nothing, with a
// backup, read back in Python). The rules are in newPlaylistLogic.ts.
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { colors, inputStyle } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { folderOptions, nameProblem } from './newPlaylistLogic'
import { writeFailure, type WriteFailure } from './writeFailure'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Select } from '../app/ui/Select'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'

type Phase = 'editing' | 'saving' | 'saved'

export default function NewPlaylistPanel({ view, contentIds, initialParentId = null, onClose, onCreated, style }: {
  view: PlaylistView
  /** the tracks it is created with, in this order; empty = an empty playlist */
  contentIds: string[]
  /** the folder it was opened from */
  initialParentId?: string | null
  onClose: () => void
  /** a playlist was written: the screen reads Rekordbox again and shows it */
  onCreated: (playlistId: string) => void
  /** where it opens */
  style: CSSProperties
}) {
  const t = T.library.biblio
  const n = T.library.newPlaylistPanel
  const [name, setName] = useState('')
  const [parentId, setParentId] = useState<string | null>(initialParentId)
  const [phase, setPhase] = useState<Phase>('editing')
  const [failure, setFailure] = useState<WriteFailure | null>(null)
  const [created, setCreated] = useState('')
  // PHA's «Loops» holds only what PHA writes there
  const folders = useMemo(() => folderOptions(view.tree.filter((f) => f.id !== view.loopsFolderId), n.alPrincipio), [view.tree, view.loopsFolderId, n.alPrincipio])
  // closed, the keyboard goes back to the button that opened it
  const [opener] = useState(() => document.activeElement as HTMLElement | null)
  const close = () => { onClose(); opener?.focus() }
  const problem = nameProblem(name, parentId, view.tree)
  const canCreate = problem === null
  const problemText = problem === 'invalid' ? n.nombreInvalido : problem === 'repeated' ? n.nombreRepetido : name.trim() === '' && name !== '' ? n.nombreVacio : ''
  const editing = phase === 'editing'
  const note = !name.trim() ? t.crearSinNombre : contentIds.length ? t.crearCon(name.trim(), contentIds.length) : t.crearVacia(name.trim())

  // under a long list of playlists it opens below the window: the page moves so that its buttons are seen
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => { panel.current?.scrollIntoView({ block: 'nearest' }) }, [phase, failure, note])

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
    <div ref={panel} role="dialog" aria-label={t.nuevaPlaylist} data-new-playlist
      onKeyDown={(e) => { if (e.key === 'Escape' && phase !== 'saving') close() }}
      style={{ position: 'absolute', zIndex: 30, width: 320, boxSizing: 'border-box', scrollMarginBottom: 'calc(var(--pha-status-h, 0px) + 16px)', padding: 16, borderRadius: 12, border: `1px solid ${colors.buttonBorder}`, background: colors.overlay, boxShadow: `0 14px 36px ${colors.shadow}`, textAlign: 'left', ...style }}>
      {phase === 'saved' ? (
        <>
          <Notice kind="ok" role="status" data-new-playlist-saved style={{ fontSize: 13, marginBottom: 12 }}>{t.creada(created)}</Notice>
          <Button autoFocus onClick={close}>{t.cerrar}</Button>
        </>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void create() }} style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: 13 }}>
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
          <div data-new-playlist-note style={{ color: colors.textDim }}>{note}</div>
          {failure && <ErrorBox {...failure} data-new-playlist-error onRetry={() => void create()} />}
          <div style={{ display: 'flex', gap: 8 }}>
            <Button type="submit" kind="primary" disabled={!canCreate || !editing}>{editing ? t.crearEnRekordbox : t.creando}</Button>
            <Button onClick={close} disabled={!editing}>{t.cancelar}</Button>
          </div>
        </form>
      )}
    </div>
  )
}
