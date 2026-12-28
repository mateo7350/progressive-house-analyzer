// «Agregar tracks»: from inside a playlist, search the whole collection and add the chosen ones at its end. One press
// writes it (reviewApi.playlistAdd: all-or-nothing, with a backup, read back in Python).
import { useMemo, useState } from 'react'
import { colors, inputStyle } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { pickable, toggleTrack } from './newPlaylistLogic'
import { writeFailure, type WriteFailure } from './writeFailure'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Dialog } from '../app/ui/Dialog'
import { ErrorBox } from '../app/ui/ErrorBox'

type Phase = 'choosing' | 'saving' | 'saved'
/** rows drawn at once: typing narrows a longer collection */
const MAX_ROWS = 300

export default function AddTracksDialog({ view, playlist, onClose, onAdded }: {
  view: PlaylistView
  playlist: { id: string; name: string; contentIds: string[] }
  onClose: () => void
  /** Rekordbox was written: the screen reads it again */
  onAdded: () => void
}) {
  const t = T.library.playlists
  const [query, setQuery] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [phase, setPhase] = useState<Phase>('choosing')
  const [failure, setFailure] = useState<WriteFailure | null>(null)
  const [added, setAdded] = useState(0)
  const has = useMemo(() => new Set(playlist.contentIds), [playlist.contentIds])
  const found = useMemo(() => pickable(view.tracks, query), [view.tracks, query])
  // a track that has arrived in the playlist meanwhile is not sent again
  const toAdd = picked.filter((id) => !has.has(id))
  const saving = phase === 'saving'

  const add = async () => {
    if (!toAdd.length || saving) return
    setPhase('saving')
    setFailure(null)
    const res = await reviewApi.playlistAdd(playlist.id, toAdd, playlist.contentIds)
    if (!res.ok) {
      setFailure(writeFailure(res, T.library.biblio.noSeAgrego, T.library.biblio.noSeCambio))
      setPhase('choosing')
      return
    }
    setAdded(res.data.added.length)
    setPhase('saved')
    onAdded()
  }

  const title = t.agregarTitulo(playlist.name)
  return (
    <Dialog label={title} locked={saving} onClose={onClose}>
      <h2 style={{ margin: '0 0 12px', fontSize: 16 }}>{title}</h2>
      {phase === 'saved' ? (
        <>
          <Notice kind="ok" role="status" data-add-saved style={{ fontSize: 13, marginBottom: 14 }}>{t.agregados(added, playlist.name)}</Notice>
          <Button autoFocus onClick={onClose}>{t.cerrar}</Button>
        </>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void add() }} data-add-tracks>
          <input autoFocus type="search" aria-label={t.buscarTrack} placeholder={t.buscarTrack} value={query} disabled={saving}
            onChange={(e) => setQuery(e.target.value)} style={{ ...inputStyle, width: '100%', boxSizing: 'border-box', marginBottom: 8 }} />
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, height: 'min(340px, 45vh)', overflowY: 'auto' }}>
            {found.slice(0, MAX_ROWS).map((track) => {
              const data = view.tracks[track.id]!
              const there = has.has(track.id)
              return (
                <li key={track.id} style={{ borderTop: `1px solid ${colors.divider}` }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '8px 4px', fontSize: 13, cursor: there ? 'default' : 'pointer', opacity: there ? 0.55 : 1 }}>
                    <input type="checkbox" className="pha-check" checked={there || picked.includes(track.id)} disabled={there || saving} onChange={() => setPicked((now) => toggleTrack(now, track.id))} />
                    <span style={{ flex: 1, minWidth: 0 }}>
                      <span style={{ display: 'block', fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{track.title || '—'}</span>
                      <span style={{ display: 'block', color: colors.textDim, fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{track.artist}</span>
                    </span>
                    {there ? <span style={{ color: colors.textFaint, fontSize: 12 }}>{t.yaEsta}</span> : (
                      <span style={{ display: 'flex', gap: 12, color: colors.textDim, fontSize: 12 }}>
                        <span>{data.bpm === null ? '—' : Math.round(data.bpm)}</span>
                        <span style={{ minWidth: 30 }}>{data.key ?? '—'}</span>
                      </span>
                    )}
                  </label>
                </li>
              )
            })}
            {found.length === 0 && <li style={{ padding: 16, color: colors.textFaint, fontSize: 13, textAlign: 'center' }}>{t.ningunTrack}</li>}
          </ul>
          <div data-add-note style={{ color: colors.textDim, fontSize: 13, margin: '10px 0' }}>{t.pieAgregar(toAdd.length)}</div>
          {failure && <ErrorBox {...failure} onRetry={() => void add()} style={{ marginBottom: 10 }} />}
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
            <Button onClick={onClose} disabled={saving}>{t.cancelar}</Button>
            <Button type="submit" kind="primary" disabled={!toAdd.length || saving}>{saving ? T.library.biblio.agregando : t.agregarN(toAdd.length, playlist.name)}</Button>
          </div>
        </form>
      )}
    </Dialog>
  )
}
