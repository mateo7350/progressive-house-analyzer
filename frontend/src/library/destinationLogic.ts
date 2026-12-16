// Where an imported track goes in Rekordbox, chosen at import time (Descubrir and "Agregar archivos"). There is no
// default: until something is chosen the import button stays off. The value sent to the server is 'later' (no
// playlist) or 'playlist:<folder > name>'; the send to Rekordbox appends the track there, creating the playlist if
// it does not exist yet.
import { PHASES } from './playlistView'

export interface DestinationDraft {
  choice: string
  newName: string
  newFolder: string
}

export const NO_DESTINATION: DestinationDraft = { choice: '', newName: '', newFolder: '' }
export const LATER = 'later'
export const NEW_PLAYLIST = 'new'
export const PLAYLIST_CHOICE = 'playlist:'
const PATH_SEPARATOR = ' > '

/** null while the choice is incomplete: nothing picked, or a new playlist without a usable name. */
export function destinationValue(d: DestinationDraft): string | null {
  if (d.choice === LATER || d.choice.startsWith(PLAYLIST_CHOICE)) return d.choice
  if (d.choice !== NEW_PLAYLIST) return null
  const name = d.newName.trim()
  if (!name || name.includes('>')) return null
  return PLAYLIST_CHOICE + (d.newFolder ? d.newFolder + PATH_SEPARATOR + name : name)
}

/** The four phase playlists first, in their own order; every other one as it came. */
export function splitDestinations<T extends { path: string }>(playlists: T[]): { phases: T[]; others: T[] } {
  const rank = (p: T) => {
    const name = (p.path.split(PATH_SEPARATOR).pop() ?? '').trim().toLowerCase()
    return PHASES.findIndex((phase) => phase.toLowerCase() === name)
  }
  return {
    phases: playlists.filter((p) => rank(p) >= 0).sort((a, b) => rank(a) - rank(b)),
    others: playlists.filter((p) => rank(p) < 0),
  }
}
