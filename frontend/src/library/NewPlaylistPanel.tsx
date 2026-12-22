// «Nueva playlist»: name, where it goes (the start or an existing folder) and, optionally, the tracks. One confirmed write
// (reviewApi.playlistCreate: all-or-nothing, with a backup, in Python). The rules are in newPlaylistLogic.ts.
import { useMemo, useState } from 'react'
import { colors, inputStyle, buttonPrimary, buttonDisabled, buttonSecondary, buttonSmall } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { folderOptions, nameProblem, pickable, toggleTrack } from './newPlaylistLogic'
import { T } from '../texts'

type Phase = 'editing' | 'confirming' | 'saving' | 'saved'
const MAX_LISTED = 120

export default function NewPlaylistPanel({ view, onClose, onCreated }: {
  view: PlaylistView
  onClose: () => void
  /** a playlist was written: the screen reads Rekordbox again and shows it */
  onCreated: (playlistId: string) => void
}) {
  const t = T.library.newPlaylistPanel
  const [name, setName] = useState('')
  const [parentId, setParentId] = useState<string | null>(null)
  const [picked, setPicked] = useState<string[]>([])
  const [query, setQuery] = useState('')
  const [phase, setPhase] = useState<Phase>('editing')
  const [error, setError] = useState('')
  const [createdName, setCreatedName] = useState('')
  const folders = useMemo(() => folderOptions(view.tree, t.alPrincipio), [view.tree, t.alPrincipio])
  const matches = useMemo(() => pickable(view.tracks, query), [view.tracks, query])
  const problem = nameProblem(name, parentId, view.tree)
  const canCreate = problem === null
  const problemText = problem === 'invalid' ? t.nombreInvalido : problem === 'repeated' ? t.nombreRepetido : name.trim() === '' && name !== '' ? t.nombreVacio : ''
  const folderLabel = folders.find((f) => f.id === parentId)?.label ?? ''
  const where = parentId === null ? t.enLaRaiz : t.enLaCarpeta(folderLabel)
  const editing = phase === 'editing'

  const create = async () => {
    setPhase('saving')
    setError('')
    const res = await reviewApi.playlistCreate(name.trim(), parentId, picked)
    if (!res.ok) {
      setError(res.message || t.noSePudoCrear)
      setPhase('editing')
      return
    }
    setCreatedName(res.data.name)
    setPhase('saved')
    onCreated(res.data.playlistId)
  }

  return (
    <div data-new-playlist style={{ flex: 1, minWidth: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.bg, padding: '14px 16px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, marginBottom: 4 }}>
        <div style={{ fontSize: 15, fontWeight: 700, flex: 1 }}>{t.titulo}</div>
        <button style={buttonSecondary} onClick={onClose} disabled={phase === 'saving'}>{phase === 'saved' ? t.cerrar : t.cancelar}</button>
      </div>
      <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 12 }}>{t.explicacion}</div>
      {error && <div role="alert" data-new-playlist-error style={{ fontSize: 12, color: colors.danger, marginBottom: 8 }}>{error}</div>}
      {phase === 'saved' && <div role="status" data-new-playlist-saved style={{ fontSize: 12, color: colors.good, marginBottom: 8 }}>{t.creada(createdName)}</div>}

      {phase !== 'saved' && (
        <>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginBottom: 12 }}>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: colors.textDim, flex: '1 1 260px' }}>
              {t.nombre}
              <input style={inputStyle} value={name} placeholder={t.nombrePlaceholder} disabled={!editing} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: colors.textDim, flex: '1 1 220px' }}>
              {t.dondeVa}
              <select style={inputStyle} value={parentId ?? ''} disabled={!editing} onChange={(e) => setParentId(e.target.value === '' ? null : e.target.value)}>
                {folders.map((f) => <option key={f.id ?? 'root'} value={f.id ?? ''}>{`${'\u00A0\u00A0'.repeat(Math.max(0, f.depth - 1))}${f.label}`}</option>)}
              </select>
            </label>
          </div>
          {problemText && <div role="alert" data-new-playlist-problem style={{ fontSize: 12, color: colors.warn, marginBottom: 8 }}>{problemText}</div>}

          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 4 }}>{t.temas}</div>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 6, flexWrap: 'wrap' }}>
            <input style={{ ...inputStyle, flex: '1 1 260px' }} value={query} placeholder={t.buscar} disabled={!editing} onChange={(e) => setQuery(e.target.value)} />
            <span data-new-playlist-count style={{ fontSize: 12, color: colors.textDim }}>{t.elegidos(picked.length)}</span>
            {picked.length > 0 && <button style={buttonSmall} disabled={!editing} onClick={() => setPicked([])}>{t.quitarTodos}</button>}
          </div>
          <div data-new-playlist-tracks style={{ maxHeight: 280, overflowY: 'auto', border: `1px solid ${colors.cardBorder}`, borderRadius: 8 }}>
            {matches.slice(0, MAX_LISTED).map((m) => (
              <label key={m.id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '5px 10px', fontSize: 12, borderBottom: `1px solid ${colors.rowDivider}`, cursor: editing ? 'pointer' : 'default' }}>
                <input type="checkbox" checked={picked.includes(m.id)} disabled={!editing} onChange={() => setPicked(toggleTrack(picked, m.id))} />
                <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}><b>{m.title || T.library.libraryView.sinTitulo}</b> <span style={{ color: colors.textDim }}>{m.artist}</span></span>
                {picked.includes(m.id) && <span style={{ color: colors.textFaint }}>{picked.indexOf(m.id) + 1}</span>}
              </label>
            ))}
            {matches.length === 0 && <div style={{ padding: 10, fontSize: 12, color: colors.textFaint }}>{t.sinCoincidencias}</div>}
          </div>
          {matches.length > MAX_LISTED && <div style={{ fontSize: 11, color: colors.textFaint, marginTop: 4 }}>{t.mostrando(MAX_LISTED, matches.length)}</div>}

          <div style={{ marginTop: 14 }}>
            {editing && <button style={canCreate ? buttonPrimary : buttonDisabled} disabled={!canCreate} onClick={() => setPhase('confirming')}>{t.crear}</button>}
          </div>
        </>
      )}

      {(phase === 'confirming' || phase === 'saving') && (
        <div role="dialog" aria-label={t.crear} data-new-playlist-confirm style={{ marginTop: 12, border: `1px solid ${colors.cardBorderHover}`, borderRadius: 10, padding: '12px 14px', background: colors.card }}>
          <div style={{ fontWeight: 700, marginBottom: 4 }}>{t.confirmarTitulo(name.trim(), where, picked.length)}</div>
          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 10 }}>{t.confirmarAviso}</div>
          <div style={{ display: 'flex', gap: 10 }}>
            <button style={phase === 'saving' ? buttonDisabled : buttonPrimary} disabled={phase === 'saving'} onClick={() => void create()}>{phase === 'saving' ? t.creando : t.siCrear}</button>
            <button style={buttonSecondary} disabled={phase === 'saving'} onClick={() => setPhase('editing')}>{t.volver}</button>
          </div>
        </div>
      )}
    </div>
  )
}
