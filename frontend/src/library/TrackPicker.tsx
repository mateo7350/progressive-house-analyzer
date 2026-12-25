// The list of tracks of the collection to tick (search + checkboxes, numbered in the order they were ticked). Shared by
// «Nueva playlist» and «Agregar a una playlist»; the rules (search, order) are in newPlaylistLogic.ts.
import { useMemo, useState } from 'react'
import { colors, inputStyle } from '../app/theme'
import type { PlaylistView } from '../api/reviewSchemas'
import { pickable, toggleTrack } from './newPlaylistLogic'
import { T } from '../texts'
import { Checkbox } from '../app/ui/Checkbox'
import { Button } from '../app/ui/Button'

const MAX_LISTED = 120

export default function TrackPicker({ tracks, picked, onChange, countText, disabled = false, alreadyIn }: {
  tracks: PlaylistView['tracks']
  picked: string[]
  onChange: (picked: string[]) => void
  /** what the line next to the search says about the choice (the parent knows what «nothing picked» means for it) */
  countText: string
  disabled?: boolean
  /** tracks that cannot be ticked because the destination already has them */
  alreadyIn?: ReadonlySet<string>
}) {
  const t = T.library.trackPicker
  const [query, setQuery] = useState('')
  const matches = useMemo(() => pickable(tracks, query), [tracks, query])
  return (
    <div data-track-picker>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 6, flexWrap: 'wrap' }}>
        <input style={{ ...inputStyle, flex: '1 1 260px' }} value={query} placeholder={t.buscar} disabled={disabled} onChange={(e) => setQuery(e.target.value)} />
        <span data-track-picker-count style={{ fontSize: 12, color: colors.textDim }}>{countText}</span>
        {picked.length > 0 && <Button small disabled={disabled} onClick={() => onChange([])}>{t.quitarTodos}</Button>}
      </div>
      <div data-track-picker-list style={{ maxHeight: 280, overflowY: 'auto', border: `1px solid ${colors.cardBorder}`, borderRadius: 8 }}>
        {matches.slice(0, MAX_LISTED).map((m) => {
          const there = alreadyIn?.has(m.id) ?? false
          return (
            <label key={m.id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '5px 10px', fontSize: 12, borderBottom: `1px solid ${colors.divider}`, cursor: disabled || there ? 'default' : 'pointer', opacity: there ? 0.5 : 1 }}>
              <Checkbox checked={picked.includes(m.id)} disabled={disabled || there} onChange={() => onChange(toggleTrack(picked, m.id))} />
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}><b>{m.title || T.library.libraryView.sinTitulo}</b> <span style={{ color: colors.textDim }}>{m.artist}</span></span>
              {there && <span style={{ color: colors.textFaint }}>{t.yaEsta}</span>}
              {!there && picked.includes(m.id) && <span style={{ color: colors.textFaint }}>{picked.indexOf(m.id) + 1}</span>}
            </label>
          )
        })}
        {matches.length === 0 && <div style={{ padding: 10, fontSize: 12, color: colors.textFaint }}>{t.sinCoincidencias}</div>}
      </div>
      {matches.length > MAX_LISTED && <div style={{ fontSize: 11, color: colors.textFaint, marginTop: 4 }}>{t.mostrando(MAX_LISTED, matches.length)}</div>}
    </div>
  )
}
