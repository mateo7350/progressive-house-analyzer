// What Discover must not forget when its screen is left: what was chosen for each release, and what was imported or
// downloaded from it (an import goes on by itself, and a release must not be offered again as if nothing happened).
// In memory only: it lasts as long as the app is open.
import { useSyncExternalStore } from 'react'
import { apiFetchJson, apiUpload } from '../api/client'
import { ImportResultSchema } from '../api/discoverSchemas'
import { isMissingArtist } from '../app/trackLabel'
import type { RekordboxColor } from '../app/types/track'
import { destinationValue, NO_DESTINATION, type DestinationDraft } from '../library/destinationLogic'
import { T } from '../texts'
import type { BandcampSubsonicCollectionProvider } from './bandcampCollectionProvider'
import type { DiscoveryResult } from './discoveryProvider'

export interface Choice {
  rating?: number
  color?: RekordboxColor
  comment: string
  destination?: DestinationDraft
}

export type Fetching =
  | { stage: 'uploading'; percent: number }
  | { stage: 'saving' }
  | { stage: 'downloading' }
  | { stage: 'done'; how: 'imported' | 'downloaded'; paths: string[] }
  | { stage: 'error'; how: 'imported' | 'downloaded'; message: string | null; detail: string }

export interface ImportOutcome {
  kind: 'success' | 'error'
  artist: string
  title: string
  message?: string
  /** The Registry id of a clean one-file import: the caller sends it on to Rekordbox by itself. */
  registryTrackId?: string
}

interface State {
  choices: Record<string, Choice>
  fetching: Record<string, Fetching>
  /** releases whose Bandcamp page was opened from here */
  opened: Record<string, true>
  /** releases turned down with the cross, by card id: the address, for «Deshacer» */
  hidden: Record<string, string>
}

let state: State = { choices: {}, fetching: {}, opened: {}, hidden: {} }
const listeners = new Set<() => void>()
const subscribe = (fn: () => void): (() => void) => { listeners.add(fn); return () => listeners.delete(fn) }
const set = (patch: Partial<State>): void => { state = { ...state, ...patch }; for (const l of listeners) l() }

export const useDiscoverStore = (): State => useSyncExternalStore(subscribe, () => state)

export function choose(id: string, patch: Partial<Choice>): void {
  set({ choices: { ...state.choices, [id]: { comment: '', ...state.choices[id], ...patch } } })
}

export function markOpened(id: string): void {
  set({ opened: { ...state.opened, [id]: true } })
}

const fetching = (id: string, value: Fetching): void => set({ fetching: { ...state.fetching, [id]: value } })
const words = (err: unknown): string => (err instanceof Error ? err.message : String(err))
/** A refusal the server explained in the user's words, with its code apart. */
class Refused extends Error {
  readonly told: string | null
  constructor(told: string | null, detail: string) { super(detail); this.told = told }
}

/** Copies the file the user downloaded by hand into PHA, with what was chosen for its release. */
export async function importFile(result: DiscoveryResult, file: File, report: (outcome: ImportOutcome) => void): Promise<void> {
  const c = state.choices[result.id] ?? { comment: '' }
  fetching(result.id, { stage: 'uploading', percent: 0 })
  try {
    const res = await apiUpload('/api/bandcamp-proxy/import', file, {
      'Content-Type': 'application/octet-stream',
      'X-PHA-Filename': encodeURIComponent(file.name),
      'X-PHA-Title': encodeURIComponent(result.title),
      'X-PHA-Artist': encodeURIComponent(isMissingArtist(result.artist) ? '' : result.artist), // never the text "undefined"
      'X-PHA-Release': encodeURIComponent(result.release ?? ''),
      'X-PHA-Source-Url': encodeURIComponent(result.sourceUrl),
      'X-PHA-Pricing-Status': result.pricing.status,
      'X-PHA-Rating': encodeURIComponent(String(c.rating ?? '')),
      'X-PHA-Color': encodeURIComponent(c.color ?? ''),
      'X-PHA-Comment': encodeURIComponent(c.comment),
      'X-PHA-Destination': encodeURIComponent(destinationValue(c.destination ?? NO_DESTINATION) ?? ''),
    }, (sent) => fetching(result.id, sent < 1 ? { stage: 'uploading', percent: Math.floor(sent * 100) } : { stage: 'saving' }))
    const body = ImportResultSchema.parse(res.json ?? {})
    if (!res.ok) throw new Refused(body.message || null, body.error || T.discover.discoverView.laImportacionFallo(res.status))
    const paths = body.files.map((f) => f.audioPath)
    fetching(result.id, { stage: 'done', how: 'imported', paths })
    // only a clean single-file import with a Registry entry is sent on by itself: several files are not one track
    const only = body.files.length === 1 ? body.files[0]?.registry : undefined
    report({ kind: 'success', artist: result.artist, title: result.title, ...(only?.registryTrackId ? { registryTrackId: only.registryTrackId } : {}) })
  } catch (err) {
    const told = err instanceof Refused ? err.told : null
    fetching(result.id, { stage: 'error', how: 'imported', message: told, detail: words(err) })
    report({ kind: 'error', artist: result.artist, title: result.title, message: told ?? words(err) })
  }
}

/** Downloads a release that is already in the user's own Bandcamp collection. */
export async function downloadOwned(result: DiscoveryResult, albumId: string | undefined, collection: BandcampSubsonicCollectionProvider): Promise<void> {
  fetching(result.id, { stage: 'downloading' })
  try {
    if (!albumId) throw new Error(T.discover.discoverView.noSeQueAlbumDe)
    const songs = await collection.getAlbumSongs(albumId)
    if (songs.length === 0) throw new Error(T.discover.discoverView.elAlbumNoTieneTemas)
    const paths: string[] = []
    for (const song of songs) {
      const outcome = await collection.downloadTrack(song)
      if (!outcome.ok || !outcome.audioPath) throw new Error(outcome.error || T.discover.discoverView.laDescargaFallo)
      paths.push(outcome.audioPath)
    }
    fetching(result.id, { stage: 'done', how: 'downloaded', paths })
  } catch (err) {
    fetching(result.id, { stage: 'error', how: 'downloaded', message: null, detail: words(err) })
  }
}

/** «No me interesa»: the card leaves at once; the server keeps the address so it is not offered again. */
export function discardRelease(r: DiscoveryResult): Promise<unknown> {
  set({ hidden: { ...state.hidden, [r.id]: r.sourceUrl } })
  return apiFetchJson('/api/discover/discard', { method: 'POST', body: { url: r.sourceUrl, title: r.title, artist: r.artist } }).catch(() => undefined)
}

export function undiscardRelease(url: string): Promise<unknown> {
  set({ hidden: Object.fromEntries(Object.entries(state.hidden).filter(([, at]) => at !== url)) })
  return apiFetchJson('/api/discover/undiscard', { method: 'DELETE', body: { url } }).catch(() => undefined)
}
