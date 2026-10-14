// Fixed bar showing the automatic "Enviar a Rekordbox" queue (2026-10-14, point 3 of the import-automation
// design) - a sibling to AnalysisRunsBar.tsx, not a section inside it: this queue is about a different subprocess
// (send_to_rekordbox_v1.py --apply, one registryTrackId at a time) with its own states, and keeping it separate
// means neither bar's logic risks the other (AnalysisRunsBar's own bug history this round - "Cerrar"/stuck states -
// stays scoped to the queue it was actually about). Polled from the server queue (GET /api/tracks/send-queue) -
// same "a real page refresh loses nothing" property the analyze queue already has.
import { useEffect, useState } from 'react'
import { colors, motion } from './theme'

type SendQueueItemStatus = 'queued' | 'running' | 'blocked_rekordbox_open' | 'done' | 'failed'
interface SendQueueItem {
  id: string
  label: string
  status: SendQueueItemStatus
  error?: string | null
  contentId?: string | null
  registryUpdateWarning?: string | null
}
interface SendQueueStatus {
  paused: boolean
  items: SendQueueItem[]
}

const POLL_MS = 2000

export default function SendToRekordboxBar({ sidebarWidth }: { sidebarWidth: number }) {
  const [queue, setQueue] = useState<SendQueueStatus | null>(null)
  const [clearing, setClearing] = useState(false)
  const [stopMessage, setStopMessage] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    const poll = () => {
      fetch('/api/tracks/send-queue')
        .then((r) => r.json())
        .then((body: SendQueueStatus) => { if (!cancelled) setQueue(body) })
        .catch(() => {})
    }
    poll()
    const id = setInterval(poll, POLL_MS)
    return () => { cancelled = true; clearInterval(id) }
  }, [])

  if (!queue || queue.items.length === 0) return null

  const doneItems = queue.items.filter((i) => i.status === 'done')
  const done = doneItems.length
  const total = queue.items.length
  const running = queue.items.find((i) => i.status === 'running')
  const queuedCount = queue.items.filter((i) => i.status === 'queued').length
  const blocked = queue.items.filter((i) => i.status === 'blocked_rekordbox_open')
  const failed = queue.items.filter((i) => i.status === 'failed')
  const pendingExists = !!running || queuedCount > 0 || blocked.length > 0
  // Same reasoning as AnalysisRunsBar's own "completed" (2026-10-14 fix): about the DONE items specifically, never
  // blocked by something else in the queue still needing attention (a track pending Rekordbox being closed, or a
  // genuinely failed one) - "Cerrar" must always be able to clear what's actually finished.
  const completed = !pendingExists && done > 0

  const retry = (id: string) => {
    void fetch('/api/tracks/send-queue/retry', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) })
      .then((r) => r.json()).then(setQueue).catch(() => {})
  }
  // "Cancelar" (point 3): only ever a queued/blocked/finished item - the server refuses (removed:false, queue
  // unchanged) for the one currently 'running', since there is no "stop" for an in-flight Rekordbox write (see
  // sendToRekordboxQueueStore.removeItem's own docstring).
  const cancelItem = (id: string) => {
    void fetch('/api/tracks/send-queue/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) })
      .then((r) => r.json()).then(setQueue).catch(() => {})
  }
  // "Detener" (2026-10-14, added after a real incident - see sendToRekordboxQueueWorker.stop()'s own docstring):
  // only shown while something is actually 'running'. A kill this late is a race against send_to_rekordbox_v1.py's
  // own commit() - the server reports back honestly (stopMessage) rather than pretending the outcome is certain.
  const stopRunning = () => {
    setStopMessage(null)
    void fetch('/api/tracks/send-queue/stop', { method: 'POST' })
      .then((r) => r.json())
      .then((body: SendQueueStatus & { ok: boolean; message: string | null }) => {
        setQueue(body)
        if (!body.ok && body.message) setStopMessage(body.message)
      })
      .catch(() => {})
  }
  const clearDone = async () => {
    setClearing(true)
    try {
      for (const item of doneItems) {
        const res = await fetch('/api/tracks/send-queue/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: item.id }) })
        setQueue(await res.json())
      }
    } finally {
      setClearing(false)
    }
  }

  return (
    <div
      className="pha-enter"
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 1,
        maxHeight: 200,
        overflowY: 'auto',
        borderTop: `1px solid ${colors.cardBorder}`,
        borderLeft: sidebarWidth > 0 ? `1px solid ${colors.cardBorder}` : undefined,
        background: colors.sidebar,
        transition: `left ${motion.base} ${motion.ease}`,
      }}
    >
      <div style={{ padding: '7px 16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 11.5 }}>
          <span className={running ? 'pha-pulse' : undefined} style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: running ? colors.accent : completed ? colors.good : colors.textFaint }} />
          <span style={{ fontWeight: 700, color: colors.text }}>
            {completed ? `Enviado a Rekordbox (${done})` : `Enviando a Rekordbox: ${done} de ${total}`}
          </span>
          {running && <span style={{ color: colors.textFaint, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 260 }}>{running.label}</span>}
          {running && (
            <button
              onClick={stopRunning}
              title="Mata el proceso de envío si todavía no confirmó en Rekordbox - si ya había escrito, esto llega tarde y no deshace nada"
              style={{ marginLeft: 'auto', background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.danger, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}
            >
              Detener
            </button>
          )}
          {completed && (
            <button
              onClick={() => void clearDone()}
              disabled={clearing}
              style={{ marginLeft: 'auto', background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: clearing ? 'default' : 'pointer', fontSize: 11, opacity: clearing ? 0.6 : 1 }}
            >
              Cerrar
            </button>
          )}
        </div>
        {stopMessage && <div style={{ fontSize: 10.5, color: colors.danger, marginTop: 4 }}>{stopMessage}</div>}
      </div>
      {queue.items.filter((i) => i.status === 'queued').map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: colors.textFaint }} />
          <span style={{ color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.label}</span>
          <span style={{ color: colors.textFaint }}>en cola</span>
          <button onClick={() => cancelItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            Cancelar
          </button>
        </div>
      ))}
      {blocked.map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: colors.warn }} />
          <span style={{ color: colors.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.label}</span>
          <span style={{ color: colors.warn }}>Pendiente de que cierres Rekordbox</span>
          <button onClick={() => cancelItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            Cancelar
          </button>
        </div>
      ))}
      {failed.map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: colors.danger }} />
          <span style={{ color: colors.text, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 220 }}>{item.label}</span>
          <span style={{ color: colors.danger, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.error}</span>
          <button onClick={() => retry(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            Reintentar
          </button>
          <button onClick={() => cancelItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            Cancelar
          </button>
        </div>
      ))}
      {doneItems.filter((i) => i.registryUpdateWarning).map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', fontSize: 10.5, color: colors.warn }}>
          {item.label}: {item.registryUpdateWarning}
        </div>
      ))}
    </div>
  )
}
