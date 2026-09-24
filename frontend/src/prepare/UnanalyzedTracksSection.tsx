// "Tracks sin analizar" - detecta tracks de Rekordbox que todavía no pasaron por ningún pipeline de análisis
// de PHA (ni la biblioteca vieja congelada, ni los fixtures de dev, ni la biblioteca nueva - ver
// scripts/rekordbox_writers/unanalyzed_tracks.py), y deja correr el análisis real (el mismo pipeline por-track
// que ya usa el botón "Analyze" de New Official Library, vía phaAnalysis.runPhaAnalysis) desde acá, sin que
// haga falta correr nada a mano. Se corre en cola, uno por vez: no hay ningún lock del lado del servidor que
// evite dos análisis en paralelo, y todo el pipeline corre 100% CPU en esta máquina (sin GPU disponible), así
// que lanzar varios a la vez competiría por el mismo recurso.
import { useCallback, useState } from 'react'
import { colors, buttonPrimary, buttonDisabled, buttonSecondary } from '../app/theme'
import { runPhaAnalysis } from './phaAnalysis'

const smallBtn = { ...buttonSecondary, padding: '3px 8px', fontSize: 11 } as const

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

interface QueueResult {
  title: string
  ok: boolean
  error?: string
}

function trackLabel(t: UnanalyzedTrack): string {
  return t.artist ? `${t.artist} — ${t.title}` : t.title
}

export default function UnanalyzedTracksSection({ onAnalyzed }: { onAnalyzed?: () => void }) {
  const [tracks, setTracks] = useState<UnanalyzedTrack[] | null>(null)
  const [rekordboxOpen, setRekordboxOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Queue state while "Analizar todos" is running - null when idle.
  const [queue, setQueue] = useState<{ current: number; total: number; title: string; stage: string | null } | null>(null)
  const [results, setResults] = useState<QueueResult[]>([])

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
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  const analyzeAll = async () => {
    if (!tracks || tracks.length === 0) return
    setResults([])
    const collected: QueueResult[] = []
    for (let i = 0; i < tracks.length; i++) {
      const t = tracks[i]
      const label = trackLabel(t)
      setQueue({ current: i + 1, total: tracks.length, title: label, stage: 'starting' })
      try {
        const summary = await runPhaAnalysis({ audioPath: t.path }, (stage) => setQueue((q) => (q ? { ...q, stage } : q)))
        collected.push({ title: label, ok: summary.final_status !== 'FAILED', error: summary.final_status === 'FAILED' ? summary.error : undefined })
      } catch (err) {
        collected.push({ title: label, ok: false, error: err instanceof Error ? err.message : String(err) })
      }
      setResults([...collected])
      onAnalyzed?.()
    }
    setQueue(null)
    void search() // re-buscar: los que salieron bien ya no deberían figurar
  }

  return (
    <div style={{ marginBottom: 24, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 16, background: colors.bg }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Tracks sin analizar{tracks ? ` (${tracks.length})` : ''}</div>
        <button style={smallBtn} onClick={() => void search()} disabled={loading}>
          {loading ? 'Buscando…' : 'Buscar tracks nuevos'}
        </button>
        {tracks && tracks.length > 0 && (
          <button style={queue ? buttonDisabled : { ...buttonPrimary, padding: '3px 10px', fontSize: 11 }} disabled={!!queue} onClick={() => void analyzeAll()}>
            Analizar todos ({tracks.length})
          </button>
        )}
      </div>
      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 8 }}>
        Compara tu biblioteca real de Rekordbox contra lo que PHA ya analizó, y deja correr el análisis real (el mismo de "Analyze") sobre lo que falte.
      </div>
      {error && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{error}</div>}
      {tracks === null && !loading && !error && rekordboxOpen && (
        <div style={{ fontSize: 11.5, color: colors.textFaint }}>Cerrá Rekordbox para buscar tracks nuevos.</div>
      )}
      {tracks !== null && tracks.length === 0 && !queue && (
        <div style={{ fontSize: 11.5, color: colors.good }}>Todos tus tracks de Rekordbox ya pasaron por PHA.</div>
      )}
      {tracks !== null && tracks.length > 0 && !queue && (
        <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, lineHeight: 1.7, color: colors.textDim }}>
          {tracks.map((t) => <li key={t.content_id}>{trackLabel(t)}</li>)}
        </ul>
      )}
      {queue && (
        <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 8 }}>
          Analizando {queue.current} de {queue.total}: <b>{queue.title}</b> ({queue.stage ?? 'starting'})
        </div>
      )}
      {results.length > 0 && (
        <ul style={{ margin: 0, paddingLeft: 18, fontSize: 11.5, lineHeight: 1.7 }}>
          {results.map((r, i) => (
            <li key={i} style={{ color: r.ok ? colors.good : colors.danger }}>
              {r.title}: {r.ok ? 'listo' : `error${r.error ? ` (${r.error})` : ''}`}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
