import { useEffect, useState } from 'react'
import { inputStyle } from '../app/theme'
import { T } from '../texts'
import { apiTry } from '../api/client'
import { PlaylistDestinationsSchema, type PlaylistDestinations } from '../api/phaSchemas'
import { LATER, NEW_PLAYLIST, PLAYLIST_CHOICE, splitDestinations, type DestinationDraft } from './destinationLogic'
import { Notice } from '../app/Notice'
import { Select } from '../app/ui/Select'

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
      <Select aria-label={T.library.destinationPicker.label} value={value.choice} onChange={(e) => onChange({ ...value, choice: e.target.value })} style={style}>
        <option value="" disabled>{T.library.destinationPicker.placeholder}</option>
        {phases.length > 0 && <optgroup label={T.library.destinationPicker.phases}>{phases.map(option)}</optgroup>}
        {others.length > 0 && <optgroup label={T.library.destinationPicker.others}>{others.map(option)}</optgroup>}
        <option value={NEW_PLAYLIST}>{T.library.destinationPicker.createNew}</option>
        <option value={LATER}>{T.library.destinationPicker.later}</option>
      </Select>
      {value.choice === NEW_PLAYLIST && (
        <>
          <input aria-label={T.library.destinationPicker.newName} placeholder={T.library.destinationPicker.newName} value={value.newName} onChange={(e) => onChange({ ...value, newName: e.target.value })} style={style} />
          <Select aria-label={T.library.destinationPicker.newFolder} value={value.newFolder} onChange={(e) => onChange({ ...value, newFolder: e.target.value })} style={style}>
            <option value="">{T.library.destinationPicker.root}</option>
            {destinations.folders.map((f) => <option key={f.id} value={f.path}>{f.path}</option>)}
          </Select>
          {value.newName.includes('>') && <Notice kind="warn" style={{ fontSize: 10.5 }}>{T.library.destinationPicker.badName}</Notice>}
        </>
      )}
      {destinations.failed && <Notice kind="warn" style={{ fontSize: 10.5 }}>{T.library.destinationPicker.unreadable}</Notice>}
    </div>
  )
}
