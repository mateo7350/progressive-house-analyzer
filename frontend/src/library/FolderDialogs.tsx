// The windows that change folders and playlists: a new folder, another name, and deleting one, which says first what is
// inside and what is not deleted. One press writes it (reviewApi.playlistFolders).
import { useEffect, useState, type ReactNode } from 'react'
import { colors, inputStyle } from '../app/theme'
import { reviewApi, type FolderChange } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { apiTry } from '../api/client'
import { TrackListSchema, type TrackSummary } from '../api/phaSchemas'
import { useSendQueue } from '../app/sendQueue'
import { trackLabel } from '../app/trackLabel'
import { nameProblem } from './newPlaylistLogic'
import { writeFailure, type WriteFailure } from './writeFailure'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Dialog } from '../app/ui/Dialog'
import { ErrorBox } from '../app/ui/ErrorBox'

type Node = PlaylistView['tree'][number]
export type FolderAction = { kind: 'new' } | { kind: 'rename'; node: Node } | { kind: 'delete'; node: Node }

/** The write of one change: whether it is under way, and what went wrong. */
export function useFolderWrite(onDone: () => void) {
  const [saving, setSaving] = useState(false)
  const [failure, setFailure] = useState<WriteFailure | null>(null)
  const write = async (change: FolderChange): Promise<boolean> => {
    setSaving(true)
    setFailure(null)
    const res = await reviewApi.playlistFolders(change)
    setSaving(false)
    if (!res.ok) {
      setFailure(writeFailure(res, change.op === 'delete_playlist' ? T.library.playlists.noSeBorro : T.library.playlists.noSeCambio, T.library.biblio.noSeCambio))
      // written and then found different: what is on screen is old either way
      if (res.error === 'READBACK_MISMATCH') onDone()
      return false
    }
    onDone()
    return true
  }
  return { saving, failure, write, clear: () => setFailure(null) }
}

function Shell({ title, saving, failure, onClose, onSubmit, confirm, busy, disabled, children }: {
  title: string; saving: boolean; failure: WriteFailure | null; onClose: () => void; onSubmit: () => void
  confirm: string; busy: string; disabled: boolean; children: ReactNode
}) {
  const t = T.library.playlists
  return (
    <Dialog label={title} locked={saving} onClose={onClose}>
      <h2 style={{ margin: '0 0 12px', fontSize: 16 }}>{title}</h2>
      <form data-folder-dialog onSubmit={(e) => { e.preventDefault(); if (!disabled && !saving) onSubmit() }} style={{ fontSize: 13 }}>
        {children}
        <div style={{ color: colors.textDim, margin: '10px 0' }}>{t.notaEscritura}</div>
        {failure && <ErrorBox {...failure} onRetry={onSubmit} style={{ marginBottom: 10 }} />}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <Button onClick={onClose} disabled={saving}>{t.cancelar}</Button>
          <Button type="submit" kind="primary" disabled={disabled || saving}>{saving ? busy : confirm}</Button>
        </div>
      </form>
    </Dialog>
  )
}

function NameDialog({ title, initial, tree, parentId, selfId, confirm, change, onClose, onDone }: {
  title: string
  initial: string
  tree: Node[]
  /** where the name has to be free */
  parentId: string | null
  selfId: string | null
  confirm: string
  change: (name: string) => FolderChange
  onClose: () => void
  onDone: () => void
}) {
  const t = T.library.playlists
  const n = T.library.newPlaylistPanel
  const [name, setName] = useState(initial)
  const { saving, failure, write } = useFolderWrite(onDone)
  const problem = nameProblem(name, parentId, tree.filter((node) => node.id !== selfId))
  const said = problem === 'invalid' ? n.nombreInvalido : problem === 'repeated' ? n.nombreRepetido : name !== '' && !name.trim() ? n.nombreVacio : ''
  return (
    <Shell title={title} saving={saving} failure={failure} onClose={onClose} confirm={confirm} busy={t.cambiando}
      disabled={problem !== null || name.trim() === initial}
      onSubmit={() => { void write(change(name.trim())).then((ok) => { if (ok) onClose() }) }}>
      <label style={{ display: 'flex', flexDirection: 'column', gap: 4, color: colors.textDim }}>
        {T.library.biblio.nombre}
        <input autoFocus style={inputStyle} value={name} maxLength={200} disabled={saving} onChange={(e) => setName(e.target.value)} />
      </label>
      {said && <Notice kind="warn" role="alert" style={{ fontSize: 12, marginTop: 8 }}>{said}</Notice>}
    </Shell>
  )
}

function DeleteDialog({ node, tree, onClose, onDone }: { node: Node; tree: Node[]; onClose: () => void; onDone: () => void }) {
  const t = T.library.playlists
  // what is inside, as it was when the window opened: Python refuses when it is something else by now
  const [inside] = useState(() => tree.filter((n) => n.parentId === node.id))
  const { saving, failure, write } = useFolderWrite(onDone)
  return (
    <Shell title={t.borrarTitulo(node.name)} saving={saving} failure={failure} onClose={onClose} confirm={t.borrar} busy={t.borrando} disabled={false}
      onSubmit={() => { void write({ op: 'delete_folder', id: node.id, expected: inside.map((n) => n.id) }).then((ok) => { if (ok) onClose() }) }}>
      <p style={{ margin: 0 }}>{t.borrarExplica(inside.length)}</p>
      {inside.length > 0 && (
        <ul style={{ listStyle: 'none', margin: '10px 0 0', padding: 0, maxHeight: '30vh', overflowY: 'auto' }}>
          {inside.map((n) => (
            <li key={n.id} style={{ display: 'flex', gap: 12, justifyContent: 'space-between', padding: '6px 0', borderTop: `1px solid ${colors.divider}` }}>
              <span>{n.name}</span>
              {n.kind === 'playlist' && <span style={{ color: colors.textFaint }}>{T.library.biblio.tracks(n.contentIds.length)}</span>}
            </li>
          ))}
        </ul>
      )}
    </Shell>
  )
}

/** Deleting a playlist: what is said before it. The window only asks; the screen writes it and tells how it went. */
export function DeletePlaylistDialog({ node, path, onClose, onConfirm }: {
  node: Node
  /** «Folder > Playlist», as tracks waiting for it name it */
  path: string
  onClose: () => void
  onConfirm: (change: FolderChange) => void
}) {
  const t = T.library.playlists
  // what it holds when the window opens: Python refuses when it is something else by then
  const [inside] = useState(() => node.contentIds)
  const [tracks, setTracks] = useState<TrackSummary[] | null | 'unread'>(null)
  useEffect(() => {
    let cancelled = false
    void apiTry('/api/tracks', TrackListSchema).then((r) => { if (!cancelled) setTracks(r.ok ? r.data.tracks : 'unread') })
    return () => { cancelled = true }
  }, [])
  const queue = useSendQueue()
  const sending = !!queue?.items.some((i) => i.status === 'running' && i.playlist === path)
  const waiting = Array.isArray(tracks) ? tracks.filter((s) => s.rekordboxStatus === 'imported' && !s.isForgotten && s.playlistName === path) : []
  return (
    <Shell title={t.borrarPlaylistTitulo(node.name)} saving={false} failure={null} onClose={onClose} confirm={t.borrarPlaylistBoton} busy={t.borrando}
      disabled={!Array.isArray(tracks) || sending} onSubmit={() => { onConfirm({ op: 'delete_playlist', id: node.id, expected: inside }); onClose() }}>
      <p style={{ margin: 0 }}>{t.borrarPlaylistExplica(inside.length)}</p>
      {tracks === null && <div style={{ color: colors.textFaint, marginTop: 10 }}>{t.borrarPlaylistMirando}</div>}
      {tracks === 'unread' && <Notice kind="error" role="alert" style={{ marginTop: 10 }}>{t.borrarPlaylistNoSeSabe}</Notice>}
      {waiting.length > 0 && (
        <div data-delete-waiting style={{ marginTop: 10 }}>
          <Notice kind="warn" role="alert">{t.borrarPlaylistEsperan(waiting.length)}</Notice>
          <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: 0, maxHeight: '22vh', overflowY: 'auto' }}>
            {waiting.map((s) => <li key={s.registryTrackId} style={{ padding: '4px 0', borderTop: `1px solid ${colors.divider}` }}>{trackLabel(s.artist, s.title)}</li>)}
          </ul>
        </div>
      )}
      {sending && <Notice kind="warn" role="alert" style={{ marginTop: 10 }}>{t.borrarPlaylistMandando}</Notice>}
    </Shell>
  )
}

export default function FolderDialog({ action, tree, onClose, onDone }: { action: FolderAction; tree: Node[]; onClose: () => void; onDone: () => void }) {
  const t = T.library.playlists
  if (action.kind === 'delete') return <DeleteDialog node={action.node} tree={tree} onClose={onClose} onDone={onDone} />
  if (action.kind === 'new') {
    return <NameDialog title={t.nuevaCarpeta} initial="" tree={tree} parentId={null} selfId={null} confirm={t.crear}
      change={(name) => ({ op: 'create_folder', name })} onClose={onClose} onDone={onDone} />
  }
  const { node } = action
  return <NameDialog title={t.nombreDe(node.name)} initial={node.name} tree={tree} parentId={node.parentId} selfId={node.id} confirm={t.cambiar}
    change={(name) => ({ op: 'rename', id: node.id, name })} onClose={onClose} onDone={onDone} />
}
