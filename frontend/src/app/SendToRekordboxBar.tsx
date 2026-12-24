// Fixed bar showing the automatic "Enviar a Rekordbox" queue (2026-10-14, point 3 of the import-automation
// design) - a sibling to AnalysisRunsBar.tsx, not a section inside it: this queue is about a different subprocess
// (send_to_rekordbox_v1.py --apply, one registryTrackId at a time) with its own states, and keeping it separate
// means neither bar's logic risks the other (AnalysisRunsBar's own bug history this round - "Cerrar"/stuck states -
// stays scoped to the queue it was actually about). Polled from the server queue (GET /api/tracks/send-queue) -
// same "a real page refresh loses nothing" property the analyze queue already has.
import { useEffect, useState } from 'react'
import { colors, motion } from './theme'
import { apiTry } from '../api/client'
import { SendQueueSchema, SendQueueStopSchema, type SendQueueStatus } from '../api/phaSchemas'
import { T } from '../texts'
import { Notice } from './Notice'
import { CircleAlert, TriangleAlert } from 'lucide-react'


const POLL_MS = 2000

export default function SendToRekordboxBar({ sidebarWidth }: { sidebarWidth: number }) {
  const [queue, setQueue] = useState<SendQueueStatus | null>(null)
  const [clearing, setClearing] = useState(false)
  const [stopMessage, setStopMessage] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    const poll = () => {
      void apiTry('/api/tracks/send-queue', SendQueueSchema).then((r) => { if (!cancelled && r.ok) setQueue(r.data) })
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
    void apiTry('/api/tracks/send-queue/retry', SendQueueSchema, { method: 'POST', body: { id } }).then((r) => { if (r.ok) setQueue(r.data) })
  }
  // "Cancelar" (point 3): only ever a queued/blocked/finished item - the server refuses (removed:false, queue
  // unchanged) for the one currently 'running', since there is no "stop" for an in-flight Rekordbox write (see
  // sendToRekordboxQueueStore.removeItem's own docstring).
  const cancelItem = (id: string) => {
    void apiTry('/api/tracks/send-queue/remove', SendQueueSchema, { method: 'POST', body: { id } }).then((r) => { if (r.ok) setQueue(r.data) })
  }
  // "Detener" (2026-10-14, added after a real incident - see sendToRekordboxQueueWorker.stop()'s own docstring):
  // only shown while something is actually 'running'. A kill this late is a race against send_to_rekordbox_v1.py's
  // own commit() - the server reports back honestly (stopMessage) rather than pretending the outcome is certain.
  const stopRunning = () => {
    setStopMessage(null)
    void apiTry('/api/tracks/send-queue/stop', SendQueueStopSchema, { method: 'POST' }).then((r) => {
      if (!r.ok) return
      setQueue(r.data)
      if (!r.data.ok && r.data.message) setStopMessage(r.data.message)
    })
  }
  const clearDone = async () => {
    setClearing(true)
    try {
      for (const item of doneItems) {
        const res = await apiTry('/api/tracks/send-queue/remove', SendQueueSchema, { method: 'POST', body: { id: item.id } })
        if (res.ok) setQueue(res.data)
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
        background: colors.bg,
        transition: T.app.sendToRekordboxBar.left(motion.base, motion.ease),
      }}
    >
      <div style={{ padding: '7px 16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 11.5 }}>
          <span className={running ? 'pha-pulse' : undefined} style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: running ? colors.limeEdge : completed ? colors.text : colors.textFaint }} />
          <span style={{ fontWeight: 700, color: colors.text }}>
            {completed ? T.app.sendToRekordboxBar.enviadoARekordbox(done) : T.app.sendToRekordboxBar.enviandoARekordboxDe(done, total)}
          </span>
          {running && <span style={{ color: colors.textFaint, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 260 }}>{running.label}</span>}
          {running && (
            <button
              onClick={stopRunning}
              title={T.app.sendToRekordboxBar.cortaElEnvioSiRekordbox}
              style={{ marginLeft: 'auto', background: 'transparent', border: `1px solid ${colors.buttonBorder}`, color: colors.text, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}
            >
              {T.app.sendToRekordboxBar.detener}
            </button>
          )}
          {completed && (
            <button
              onClick={() => void clearDone()}
              disabled={clearing}
              style={{ marginLeft: 'auto', background: 'transparent', border: `1px solid ${colors.buttonBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: clearing ? 'default' : 'pointer', fontSize: 11, opacity: clearing ? 0.6 : 1 }}
            >
              {T.app.sendToRekordboxBar.cerrar}
            </button>
          )}
        </div>
        {stopMessage && <Notice kind="error" style={{ fontSize: 10.5, marginTop: 4 }}>{stopMessage}</Notice>}
      </div>
      {queue.items.filter((i) => i.status === 'queued').map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: colors.textFaint }} />
          <span style={{ color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.label}</span>
          <span style={{ color: colors.textFaint }}>{T.app.sendToRekordboxBar.enCola}</span>
          <button onClick={() => cancelItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.buttonBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            {T.app.sendToRekordboxBar.cancelar}
          </button>
        </div>
      ))}
      {blocked.map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <TriangleAlert size={13} aria-hidden style={{ flex: 'none' }} />
          <span style={{ color: colors.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.label}</span>
          <span style={{ color: colors.textDim }}>{T.app.sendToRekordboxBar.pendienteDeQueCierresRekordbox}</span>
          <button onClick={() => cancelItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.buttonBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            {T.app.sendToRekordboxBar.cancelar}
          </button>
        </div>
      ))}
      {failed.map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <CircleAlert size={13} aria-hidden style={{ flex: 'none' }} />
          <span style={{ color: colors.text, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 220 }}>{item.label}</span>
          <span style={{ color: colors.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.error}</span>
          <button onClick={() => retry(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.buttonBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            {T.app.sendToRekordboxBar.reintentar}
          </button>
          <button onClick={() => cancelItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.buttonBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            {T.app.sendToRekordboxBar.cancelar}
          </button>
        </div>
      ))}
      {doneItems.filter((i) => i.registryUpdateWarning).map((item) => (
        <Notice kind="warn" key={item.id} style={{ padding: '6px 16px', fontSize: 10.5 }}>
          {item.label}: {item.registryUpdateWarning}
        </Notice>
      ))}
    </div>
  )
}
