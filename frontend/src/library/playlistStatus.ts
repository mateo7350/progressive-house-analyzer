// Whether a playlist is up to date with Rekordbox, and if not, why. Pure (no rendering, no network). PHA's own changes to
// a playlist are written as they are pressed, so what can be behind is what PHA sends later: tracks imported for it that
// are still waiting. Never says «up to date» about something it could not check: then it says nothing. (The loop
// playlists are not opened from the list: their screen says how they stand.)
import type { SendQueueStatus, TrackSummary } from '../api/phaSchemas'
import { T } from '../texts'

export type StatusKind = 'ok' | 'sync' | 'pending' | 'error'
export type SendItem = SendQueueStatus['items'][number]

export interface PlaylistStatus {
  kind: StatusKind
  word: string
  detail: string
  /** the sends that can be tried again */
  retryIds: string[]
}

/** «Folder > Playlist»: how PHA keeps the destination chosen when a track was imported. */
export function playlistPath(tree: Array<{ id: string; name: string; parentId: string | null }>, id: string): string {
  const byId = new Map(tree.map((n) => [n.id, n]))
  const names: string[] = []
  for (let n = byId.get(id), guard = 0; n && guard < 20; n = n.parentId ? byId.get(n.parentId) : undefined, guard++) names.unshift(n.name)
  return names.join(' > ')
}

const status = (kind: StatusKind, word: string, detail = '', retryIds: string[] = []): PlaylistStatus => ({ kind, word, detail, retryIds })

/** The sender's own words, without the name of the Python error in front. */
const plain = (error: string): string => error.replace(/^[\w.]*(Error|Exception):\s*/, '')

export function playlistStatus(input: {
  path: string
  /** null while PHA's queue or its list of tracks has not arrived */
  queue: SendItem[] | null
  tracks: TrackSummary[] | null
  /** PHA is writing into Rekordbox right now */
  writing?: boolean
  /** why the last change asked of this playlist was not made */
  failed?: string | undefined
}): PlaylistStatus | null {
  const { path, queue, tracks } = input
  const t = T.library.playlists
  if (input.writing) return status('sync', t.sincronizando)
  if (input.failed) return status('error', t.conError, input.failed)
  if (!queue || !tracks) return null
  const mine = queue.filter((i) => i.playlist === path)
  const failed = mine.filter((i) => i.status === 'failed')
  const first = failed[0]
  if (first) {
    const detail = (first.fileMissing ? t.sinArchivo(first.label) : t.noSeMando(first.label, plain(first.error ?? '')))
      + (failed.length > 1 ? t.yMas(failed.length - 1) : '')
    return status('error', t.conError, detail, failed.map((i) => i.id))
  }
  const waiting = mine.filter((i) => i.status === 'queued' || i.status === 'running' || i.status === 'blocked_rekordbox_open')
  if (mine.some((i) => i.status === 'blocked_rekordbox_open')) return status('pending', t.pendiente, t.esperanCierres(waiting.length))
  if (waiting.length) {
    const sent = mine.length - waiting.length
    return status('sync', t.sincronizando, t.mandando(sent + 1, mine.length))
  }
  // imported for this playlist and in no queue: the send was cancelled, so nothing will move it on its own
  const queued = new Set(queue.map((i) => i.registryTrackId))
  const unsent = tracks.filter((s) => s.rekordboxStatus === 'imported' && !s.isForgotten && s.playlistName === path && !queued.has(s.registryTrackId))
  if (unsent.length) return status('pending', t.pendiente, t.sinMandar(unsent.length))
  return status('ok', t.sincronizada)
}
