import { useEffect, useState } from 'react'
import { colors, inputStyle } from '../app/theme'
import { DESTINATION_TEXTS as T } from '../app/texts'
import { apiTry } from '../api/client'
import { PlaylistDestinationsSchema, type PlaylistDestinations } from '../api/phaSchemas'
import { LATER, NEW_PLAYLIST, PLAYLIST_CHOICE, splitDestinations, type DestinationDraft } from './destinationLogic'

export interface Destinations extends Pick<PlaylistDestinations, 'playlists' | 'folders'> {
  failed: boolean
}

/** Rekordbox's playlists and folders, read once per screen (read-only, also with Rekordbox open). */
export function useDestinations(): Destinations {
  const [state, setState] = useState<Destinations>({ playlists: [], folders: [], failed: false })
  useEffect(() => {
    void apiTry('/api/rekordbox-review/playlists', PlaylistDestinationsSchema).then((r) => {
      setState(r.ok ? { playlists: r.data.playlists, folders: r.data.folders, failed: false } : { playlists: [], folders: [], failed: true })
    })
  }, [])
  return state
}

const style = { ...inputStyle, fontSize: 12, height: 32 }

export default function DestinationPicker({ value, onChange, destinations }: {
  value: DestinationDraft
  onChange: (next: DestinationDraft) => void
  destinations: Destinations
}) {
  const { phases, others } = splitDestinations(destinations.playlists)
  const option = (p: { id: string; path: string }) => (
    <option key={p.id} value={PLAYLIST_CHOICE + p.path}>{p.path}</option>
  )
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <select aria-label={T.label} value={value.choice} onChange={(e) => onChange({ ...value, choice: e.target.value })} style={style}>
        <option value="" disabled>{T.placeholder}</option>
        {phases.length > 0 && <optgroup label={T.phases}>{phases.map(option)}</optgroup>}
        {others.length > 0 && <optgroup label={T.others}>{others.map(option)}</optgroup>}
        <option value={NEW_PLAYLIST}>{T.createNew}</option>
        <option value={LATER}>{T.later}</option>
      </select>
      {value.choice === NEW_PLAYLIST && (
        <>
          <input aria-label={T.newName} placeholder={T.newName} value={value.newName} onChange={(e) => onChange({ ...value, newName: e.target.value })} style={style} />
          <select aria-label={T.newFolder} value={value.newFolder} onChange={(e) => onChange({ ...value, newFolder: e.target.value })} style={style}>
            <option value="">{T.root}</option>
            {destinations.folders.map((f) => <option key={f.id} value={f.path}>{f.path}</option>)}
          </select>
          {value.newName.includes('>') && <div style={{ fontSize: 10.5, color: colors.warn }}>{T.badName}</div>}
        </>
      )}
      {destinations.failed && <div style={{ fontSize: 10.5, color: colors.warn }}>{T.unreadable}</div>}
    </div>
  )
}
