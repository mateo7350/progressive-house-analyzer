// The line under a playlist's name: up to date, being sent, waiting (and why) or failed (and what to do). The rules are
// in playlistStatus.ts.
import { useEffect, useState } from 'react'
import { apiTry } from '../api/client'
import { SendQueueSchema, type SendQueueStatus, type TrackSummary } from '../api/phaSchemas'
import { Button } from '../app/ui/Button'
import { playlistStatus } from './playlistStatus'
import StatusMark from './StatusMark'
import { T } from '../texts'

const POLL_MS = 2000

export default function PlaylistStatusLine({ path, tracks, onSent }: {
  path: string
  tracks: TrackSummary[] | null
  /** a track reached Rekordbox: the screen reads it again */
  onSent: () => void
}) {
  const [queue, setQueue] = useState<SendQueueStatus | null>(null)
  useEffect(() => {
    let cancelled = false
    const poll = () => { void apiTry('/api/tracks/send-queue', SendQueueSchema).then((r) => { if (!cancelled && r.ok) setQueue(r.data) }) }
    poll()
    const id = setInterval(poll, POLL_MS)
    return () => { cancelled = true; clearInterval(id) }
  }, [])
  // what had already been sent when the line appeared is already on screen
  const sent = queue ? queue.items.filter((i) => i.status === 'done').map((i) => i.id).join() : null
  const [seen, setSeen] = useState<string | null>(null)
  useEffect(() => {
    if (sent === null || sent === seen) return
    setSeen(sent)
    if (seen !== null && sent) onSent()
  }, [sent, seen, onSent])

  const status = playlistStatus({ path, queue: queue?.items ?? null, tracks })
  if (!status) return null
  const retry = async () => {
    for (const id of status.retryIds) {
      const res = await apiTry('/api/tracks/send-queue/retry', SendQueueSchema, { method: 'POST', body: { id } })
      // the answer to a retry does not say which playlist each one goes to: the next look does
      if (res.ok) setQueue((now) => (now ? { ...now, items: now.items.map((i) => (i.id === id ? { ...i, status: 'queued', error: null } : i)) } : now))
    }
  }
  return (
    <div data-playlist-status={status.kind} role="status" style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 12, fontSize: 13 }}>
      <StatusMark kind={status.kind} word={status.word}>{status.detail}</StatusMark>
      {status.retryIds.length > 0 && <Button small onClick={() => void retry()}>{T.library.playlists.reintentar}</Button>}
    </div>
  )
}
