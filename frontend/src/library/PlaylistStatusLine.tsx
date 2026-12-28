// The one line that says how a playlist stands with Rekordbox: up to date, being sent, waiting (and why) or failed (and
// what to do). It is the only place that says so. The rules are in playlistStatus.ts.
import { useEffect, useState } from 'react'
import { apiTry } from '../api/client'
import { SendQueueSchema, type TrackSummary } from '../api/phaSchemas'
import { useRekordboxWriting } from '../app/rekordboxWrites'
import { setSendQueue, useSendQueue } from '../app/sendQueue'
import { Button } from '../app/ui/Button'
import { playlistStatus } from './playlistStatus'
import StatusMark from './StatusMark'
import type { WriteFailure } from './writeFailure'
import { T } from '../texts'

export default function PlaylistStatusLine({ path, tracks, failure, onRetryChange, onSent }: {
  path: string
  tracks: TrackSummary[] | null
  /** the last change asked of this playlist that was not made */
  failure: WriteFailure | null
  onRetryChange: () => void
  /** a track reached Rekordbox: the screen reads it again */
  onSent: () => void
}) {
  const queue = useSendQueue()
  const writing = useRekordboxWriting()
  const sent = queue ? queue.items.filter((i) => i.status === 'done').map((i) => i.id).join() : ''
  const [seen, setSeen] = useState('')
  useEffect(() => {
    if (sent === seen) return
    setSeen(sent)
    if (sent) onSent()
  }, [sent, seen, onSent])

  const failed = failure ? [failure.what, failure.still].filter(Boolean).join(' ') : undefined
  const status = playlistStatus({ path, queue: queue?.items ?? null, tracks, writing, failed })
  const [copied, setCopied] = useState(false)
  if (!status) return null
  const retry = async () => {
    if (failure) { onRetryChange(); return }
    for (const id of status.retryIds) {
      const res = await apiTry('/api/tracks/send-queue/retry', SendQueueSchema, { method: 'POST', body: { id } })
      if (res.ok) setSendQueue(res.data)
    }
  }
  const failing = status.kind === 'error'
  return (
    <div data-playlist-status={status.kind} role="status" style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 12, fontSize: 13 }}>
      <StatusMark kind={status.kind} word={status.word}>{status.detail}</StatusMark>
      {failing && <Button small onClick={() => void retry()}>{T.library.playlists.reintentar}</Button>}
      {failing && failure && (
        <Button small kind="text" onClick={() => { void navigator.clipboard.writeText(failure.detail).then(() => setCopied(true)) }}>
          {copied ? T.app.errorBox.copiado : T.app.errorBox.copiarDetalle}
        </Button>
      )}
    </div>
  )
}
