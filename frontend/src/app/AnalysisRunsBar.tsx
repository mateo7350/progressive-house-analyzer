// Fixed bar at the very bottom of the app, mounted once in AppShell.tsx (which never unmounts), so it survives
// switching sections/tabs. Point 3 (2026-10-07, server-side ANALYZE queue): shows the SHARED queue's own state -
// "N de M", the current track, its stage, pause/resume, and any failed item with its own retry button - polled
// straight from the server (GET /api/pha-analysis/queue), not from a per-tab localStorage store. A real page
// refresh loses nothing: the queue lives in data/analysis_queue.json, independent of any particular tab.
import { useEffect, useRef, useState } from 'react'
import { colors, motion } from './theme'

const STAGE_LABEL: Record<string, string> = {
  starting: 'iniciando',
  beat_anchor: 'beat/anchor',
  quadratures: 'quadratures',
  harmonic: 'armónico',
  rhythm: 'ritmo',
  kick_bars: 'kick',
  melody: 'melodía',
  vocal: 'voz',
  timeline: 'timeline',
  memory_cues: 'memory cues',
  done: 'listo',
}
// Real, fixed stage order analyze_new_library_track_v1.py reports through status.json, in this exact order -
// not a time estimate. The percent below is "how many of these known stages have started", a discrete count.
// 2026-10-08: confirmed against a real run's own status.json/summary.json timestamps - melody is CHAINED AFTER
// the main pipeline (run()'s own call to stage_melody() comes after vocal/timeline/memory_cues, "never fails the
// base analysis" per its own comment), not between kick_bars and vocal as an earlier version of this list had it.
const STAGES = ['beat_anchor', 'quadratures', 'harmonic', 'rhythm', 'kick_bars', 'vocal', 'timeline', 'memory_cues', 'melody']

function stagePercent(stage: string | null): number {
  const idx = stage ? STAGES.indexOf(stage) : -1
  if (idx === -1) return 0
  return Math.round((idx / STAGES.length) * 100)
}

export interface QueueItem {
  id: string
  label: string
  status: 'queued' | 'running' | 'done' | 'failed'
  error?: string | null
}
export interface QueueStatus {
  paused: boolean
  items: QueueItem[]
  currentStage: string | null
}

const POLL_MS = 2000

export default function AnalysisRunsBar({ sidebarWidth, onQueueChanged }: { sidebarWidth: number; onQueueChanged?: (queue: QueueStatus) => void }) {
  const [queue, setQueue] = useState<QueueStatus | null>(null)
  // Closing the bar is purely local/client-side (no server state): the persisted queue itself is never cleared,
  // so a page refresh can show it again, which is fine - "Completado" + Cerrar is about not leaving a stale
  // "2 de 2" sitting on screen forever, not about erasing history. Resets the moment the queue actually grows
  // (a new "Analizar todos"/"Analyze" click) so a closed bar doesn't hide a brand new run.
  const [stopMessage, setStopMessage] = useState<string | null>(null)
  const [clearing, setClearing] = useState(false)

  // Kept in a ref (not a poll() dependency) so a new onQueueChanged identity on every AppShell render never tears
  // down and restarts the interval - only the callback actually invoked changes, never the polling itself.
  const onQueueChangedRef = useRef(onQueueChanged)
  onQueueChangedRef.current = onQueueChanged
  useEffect(() => {
    let cancelled = false
    const poll = () => {
      fetch('/api/pha-analysis/queue')
        .then((r) => r.json())
        .then((body: QueueStatus) => {
          if (cancelled) return
          setQueue(body)
          onQueueChangedRef.current?.(body)
        })
        .catch(() => {})
    }
    poll()
    const id = setInterval(poll, POLL_MS)
    return () => { cancelled = true; clearInterval(id) }
  }, [])

  const total = queue?.items.length ?? 0

  if (!queue || queue.items.length === 0) return null

  const doneItems = queue.items.filter((i) => i.status === 'done')
  const done = doneItems.length
  const running = queue.items.find((i) => i.status === 'running')
  const failed = queue.items.filter((i) => i.status === 'failed')
  const queuedCount = queue.items.filter((i) => i.status === 'queued').length
  const pendingExists = !!running || queuedCount > 0
  // "Completado" + Cerrar is about the DONE items specifically, not about the queue being spotless: a failed item
  // needing a retry must never block clearing the done ones out (point 4, 2026-10-14) - it keeps showing in its
  // own row below regardless, with its own Reintentar.
  const completed = !pendingExists && done > 0

  const togglePause = () => {
    void fetch(`/api/pha-analysis/queue/${queue.paused ? 'resume' : 'pause'}`, { method: 'POST' })
      .then((r) => r.json())
      .then(setQueue)
      .catch(() => {})
  }
  const retry = (id: string) => {
    void fetch('/api/pha-analysis/queue/retry', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) })
      .then((r) => r.json())
      .then(setQueue)
      .catch(() => {})
  }
  const removeItem = (id: string) => {
    void fetch('/api/pha-analysis/queue/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) })
      .then((r) => r.json())
      .then(setQueue)
      .catch(() => {})
  }
  // "Cerrar" (point 4, 2026-10-14): actually clears the done items server-side (via the same /remove each item's
  // own "Quitar" uses) instead of a local-only useState, so a remount/poll never brings them back. Sequential, one
  // request at a time, each applied to the latest queue - a batch endpoint would be one more thing to keep in sync
  // with /remove's own single-item semantics for no real benefit (closing only happens a few times a day).
  const clearDone = async () => {
    setClearing(true)
    try {
      for (const item of doneItems) {
        const res = await fetch('/api/pha-analysis/queue/remove', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: item.id }),
        })
        const body = (await res.json()) as QueueStatus
        setQueue(body)
      }
    } finally {
      setClearing(false)
    }
  }
  const stopRunning = () => {
    setStopMessage(null)
    void fetch('/api/pha-analysis/queue/stop', { method: 'POST' })
      .then((r) => r.json())
      .then((body: QueueStatus & { ok: boolean; message: string | null }) => {
        setQueue(body)
        if (!body.ok && body.message) setStopMessage(body.message)
      })
      .catch(() => {})
  }

  const pct = stagePercent(queue.currentStage)

  return (
    <div
      className="pha-enter"
      style={{
        position: 'fixed',
        left: sidebarWidth,
        right: 0,
        bottom: 0,
        zIndex: 900,
        display: 'flex',
        flexDirection: 'column',
        gap: 1,
        maxHeight: 240,
        overflowY: 'auto',
        borderTop: `1px solid ${colors.cardBorder}`,
        borderLeft: sidebarWidth > 0 ? `1px solid ${colors.cardBorder}` : undefined,
        background: colors.sidebar,
        transition: `left ${motion.base} ${motion.ease}`,
      }}
    >
      <div style={{ padding: '7px 16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 11.5, marginBottom: 4 }}>
          <span className={running ? 'pha-pulse' : undefined} style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: running ? colors.accent : completed ? colors.good : colors.textFaint }} />
          <span style={{ fontWeight: 700, color: colors.text }}>{completed ? `Análisis completado (${done})` : `Análisis: ${done} de ${total}`}</span>
          {running && (
            <span style={{ color: colors.textFaint, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 260 }}>
              {running.label} — {STAGE_LABEL[queue.currentStage ?? ''] ?? queue.currentStage ?? 'iniciando'}
            </span>
          )}
          {running && <span style={{ color: colors.textFaint, fontVariantNumeric: 'tabular-nums', marginLeft: 'auto' }}>{pct}%</span>}
          {running && (
            <button
              onClick={stopRunning}
              title="Corta el proceso de análisis (y sus workers de Melodía/Voz) y lo devuelve a la cola - no se reintenta solo"
              style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.danger, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}
            >
              Detener
            </button>
          )}
          {pendingExists && (
            <button
              onClick={togglePause}
              style={{ marginLeft: running ? 0 : 'auto', background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}
            >
              {queue.paused ? 'Reanudar' : 'Pausar'}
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
        {running && (
          <div style={{ height: 4, borderRadius: 999, background: colors.inputBg, overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${pct}%`, borderRadius: 999, background: colors.accent, transition: `width ${motion.slow} ${motion.ease}` }} />
          </div>
        )}
        {stopMessage && <div style={{ fontSize: 10.5, color: colors.danger, marginTop: 4 }}>{stopMessage}</div>}
      </div>
      {queue.items.filter((i) => i.status === 'queued').map((item) => (
        <div key={item.id} style={{ padding: '6px 16px', display: 'flex', alignItems: 'center', gap: 10, fontSize: 11 }}>
          <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: colors.textFaint }} />
          <span style={{ color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{item.label}</span>
          <span style={{ color: colors.textFaint }}>en cola</span>
          <button onClick={() => removeItem(item.id)} style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>
            Quitar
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
        </div>
      ))}
    </div>
  )
}
