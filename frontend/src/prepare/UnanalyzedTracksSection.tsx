// "Tracks sin analizar" - detecta tracks de Rekordbox que todavía no pasaron por ningún pipeline de análisis
// de PHA (ni la biblioteca vieja congelada, ni los fixtures de dev, ni la biblioteca nueva - ver
// scripts/rekordbox_writers/unanalyzed_tracks.py).
//
// 2026-10-07 (server-side ANALYZE queue): "Analizar todos" now POSTs the whole batch to the shared server-side
// queue (analysisQueueWorker.ts) in one call and stops - it no longer loops client-side calling runPhaAnalysis
// per track (that loop ran with no server-side lock at all; the same queue now also serves the lone "Analyze"
// button, so the two can never race each other into running Melody/Vocal twice at once, which alone uses ~4GB).
// Progress is shown by the shared AnalysisRunsBar.tsx (bottom of the app, visible from any section) - not here.
import { useCallback, useEffect, useRef, useState } from 'react'
import { colors, buttonPrimary, buttonDisabled, buttonSmall } from '../app/theme'
import LoadingIndicator, { LoadingErrorNotice } from '../app/LoadingIndicator'

const smallBtn = buttonSmall

interface UnanalyzedTrack {
  content_id: string
  path: string
  title: string
  artist: string | null
}

interface UnanalyzedResponse {
  ok: boolean
  rekordboxOpen: boolean
  available: boolean
  tracks: UnanalyzedTrack[]
  message?: string
}

function trackLabel(t: UnanalyzedTrack): string {
  return t.artist ? `${t.artist} — ${t.title}` : t.title
}

export default function UnanalyzedTracksSection() {
  const [tracks, setTracks] = useState<UnanalyzedTrack[] | null>(null)
  const [rekordboxOpen, setRekordboxOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [enqueuing, setEnqueuing] = useState(false)
  const [enqueuedCount, setEnqueuedCount] = useState<number | null>(null)
  // "Analizar UN tema o los que yo elija" (2026-10-08): a checkbox per row, independent of "Analizar todos" -
  // both end up calling the same /queue/add with whichever subset of `tracks` is relevant, never a separate code path.
  const [selected, setSelected] = useState<Set<string>>(new Set())

  const search = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetch('/api/rekordbox-review/unanalyzed-tracks')
      const body = (await res.json()) as UnanalyzedResponse
      if (!body.ok) {
        setError(body.message ?? 'No pude buscar tracks sin analizar.')
        setTracks(null)
      } else {
        setRekordboxOpen(body.rekordboxOpen)
        setTracks(body.available ? body.tracks : null)
        setSelected(new Set())
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  const toggleSelected = (contentId: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(contentId)) next.delete(contentId)
      else next.add(contentId)
      return next
    })
  }

  const enqueue = async (toEnqueue: UnanalyzedTrack[]) => {
    if (toEnqueue.length === 0) return
    setEnqueuing(true)
    setError(null)
    setEnqueuedCount(null)
    try {
      const items = toEnqueue.map((t) => ({ audioPath: t.path, label: trackLabel(t) }))
      const res = await fetch('/api/pha-analysis/queue/add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items }),
      })
      const body = await res.json()
      if (res.status !== 202) throw new Error(body.error || `HTTP ${res.status}`)
      setEnqueuedCount(items.length)
      setSelected(new Set())
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setEnqueuing(false)
    }
  }
  const enqueueAll = () => void enqueue(tracks ?? [])
  const enqueueSelected = () => void enqueue((tracks ?? []).filter((t) => selected.has(t.content_id)))

  // 2026-10-14 (import-automation, point 7: "aparece solo en Finder, sin acción manual"): previously this list
  // only ever (re)loaded on an explicit "Buscar tracks nuevos" click - correct for a track Rekordbox already had,
  // but a track that just went through the automatic "Enviar a Rekordbox" + poll-until-analyzed flow needs this
  // list to notice it ON ITS OWN. Two triggers, neither one requires the user to do anything: (a) load once right
  // when this section mounts (most of the time the user opens Prepare well after the track became ready), and
  // (b) a light poll of the analyzed-poller's own cumulative counter (rekordboxAnalyzedPoller.ts) while mounted -
  // re-searches only when that counter actually grows, never on a fixed timer regardless of anything changing.
  useEffect(() => {
    void search()
  }, [search])

  const seenAdvancedCount = useRef<number | null>(null)
  useEffect(() => {
    let cancelled = false
    const poll = () => {
      fetch('/api/tracks/analyzed-poll-status')
        .then((r) => r.json())
        .then((body: { advancedCount: number }) => {
          if (cancelled) return
          if (seenAdvancedCount.current === null) {
            seenAdvancedCount.current = body.advancedCount // baseline on first read - never re-search for history
            return
          }
          if (body.advancedCount > seenAdvancedCount.current) {
            seenAdvancedCount.current = body.advancedCount
            void search()
          }
        })
        .catch(() => {})
    }
    poll()
    const id = setInterval(poll, 20000)
    return () => { cancelled = true; clearInterval(id) }
  }, [search])

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Tracks sin analizar{tracks ? ` (${tracks.length})` : ''}</div>
        <button style={loading ? buttonDisabled : smallBtn} onClick={() => void search()} disabled={loading}>
          Buscar tracks nuevos
        </button>
        {loading && <LoadingIndicator label="Buscando tracks sin analizar…" />}
        {tracks && tracks.length > 0 && (
          <button style={enqueuing ? buttonDisabled : { ...buttonPrimary, padding: '3px 10px', fontSize: 11 }} disabled={enqueuing} onClick={enqueueAll}>
            Analizar todos ({tracks.length})
          </button>
        )}
        {tracks && tracks.length > 0 && selected.size > 0 && (
          <button style={enqueuing ? buttonDisabled : { ...smallBtn, fontWeight: 700 }} disabled={enqueuing} onClick={enqueueSelected}>
            Analizar seleccionados ({selected.size})
          </button>
        )}
        {enqueuing && <LoadingIndicator label="Encolando…" />}
      </div>
      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 8 }}>
        Compara tu biblioteca real de Rekordbox contra lo que PHA ya analizó, y encola el análisis real (el mismo de "Analyze", en la cola compartida del servidor - ver el progreso abajo) sobre lo que falte.
      </div>
      {error && <div style={{ marginBottom: 8 }}><LoadingErrorNotice message={error} /></div>}
      {enqueuedCount !== null && (
        <div style={{ fontSize: 11.5, color: colors.good, marginBottom: 8 }}>
          {enqueuedCount} track{enqueuedCount === 1 ? '' : 's'} encolado{enqueuedCount === 1 ? '' : 's'} - mirá el progreso abajo.
        </div>
      )}
      {tracks === null && !loading && !error && rekordboxOpen && (
        <div style={{ fontSize: 11.5, color: colors.textFaint }}>Cerrá Rekordbox para buscar tracks nuevos.</div>
      )}
      {tracks !== null && tracks.length === 0 && (
        <div style={{ fontSize: 11.5, color: colors.good }}>Todos tus tracks de Rekordbox ya pasaron por PHA.</div>
      )}
      {tracks !== null && tracks.length > 0 && (
        <ul style={{ margin: 0, paddingLeft: 0, fontSize: 12, lineHeight: 1.7, color: colors.textDim, listStyle: 'none' }}>
          {tracks.map((t) => (
            <li key={t.content_id} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                <input type="checkbox" checked={selected.has(t.content_id)} onChange={() => toggleSelected(t.content_id)} />
                {trackLabel(t)}
              </label>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
