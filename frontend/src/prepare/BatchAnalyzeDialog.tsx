// "Analizar seleccionados" / "Analizar restantes" (Pipeline bulk analyze) - one dialog for however many tracks
// were targeted (by hand via "Seleccionar", or the "Analizar restantes" shortcut that pre-fills every track still
// missing analysis). Same serial queue as UnanalyzedTracksSection's "Analizar todos" - runPhaAnalysis one track at
// a time (no server-side lock against two analyses running in parallel, and this pipeline is 100% CPU on this
// machine, so running several at once would just compete for the same resource). The only new decision this
// dialog adds is force vs skip-if-already-analyzed, asked once up front for the whole batch.
import { useMemo, useState } from 'react'
import { colors, buttonPrimary, buttonSmall } from '../app/theme'
import { runPhaAnalysis } from './phaAnalysis'
import type { ReviewEntry } from './reviewLogic'

const smallBtn = buttonSmall

type ForceChoice = 'skip' | 'force'

interface QueueResult {
  title: string
  ok: boolean
  error?: string
}

export default function BatchAnalyzeDialog({ keys, entries, onClose, onDone }: {
  keys: string[]
  entries: ReviewEntry[]
  onClose: () => void
  onDone: () => void
}) {
  const targets = useMemo(() => {
    const byKey = new Map(entries.map((e) => [e.key, e]))
    return keys.map((k) => byKey.get(k)).filter((e): e is ReviewEntry => !!e)
  }, [keys, entries])
  const alreadyAnalyzed = targets.filter((e) => e.hasGrid).length

  const [choice, setChoice] = useState<ForceChoice>('skip')
  const [queue, setQueue] = useState<{ current: number; total: number; title: string; stage: string | null } | null>(null)
  const [results, setResults] = useState<QueueResult[] | null>(null)
  const [skippedCount, setSkippedCount] = useState(0)

  const running = queue !== null
  const done = results !== null

  const handleRun = async () => {
    const force = choice === 'force'
    const toRun = force ? targets : targets.filter((e) => !e.hasGrid)
    setSkippedCount(targets.length - toRun.length)
    const collected: QueueResult[] = []
    for (let i = 0; i < toRun.length; i++) {
      const e = toRun[i]
      if (!e) continue
      setQueue({ current: i + 1, total: toRun.length, title: e.name, stage: 'starting' })
      try {
        const summary = await runPhaAnalysis({ audioPath: e.path, force, label: e.name }, (stage) => setQueue((q) => (q ? { ...q, stage } : q)))
        collected.push({ title: e.name, ok: summary.final_status !== 'FAILED', error: summary.final_status === 'FAILED' ? summary.error : undefined })
      } catch (err) {
        collected.push({ title: e.name, ok: false, error: err instanceof Error ? err.message : String(err) })
      }
      setResults([...collected])
    }
    setQueue(null)
    setResults(collected)
    onDone()
  }

  return (
    <div
      onClick={() => !running && onClose()}
      style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}
    >
      <div onClick={(e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 20, maxWidth: 480, width: '90%', maxHeight: '85vh', overflowY: 'auto' }}>
        <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 10 }}>Analizar {targets.length} track{targets.length === 1 ? '' : 's'}</div>

        {!running && !done && (
          <>
            <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 14, lineHeight: 1.6 }}>
              {alreadyAnalyzed > 0
                ? `${alreadyAnalyzed} de estos ${targets.length} ya tiene análisis (grilla). Elegí qué hacer con esos.`
                : 'Ninguno de estos tracks tiene análisis todavía.'}
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 16 }}>
              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, cursor: 'pointer', fontSize: 12.5 }}>
                <input type="radio" name="force-choice" checked={choice === 'skip'} onChange={() => setChoice('skip')} style={{ marginTop: 2 }} />
                <span>
                  Solo los que faltan
                  <div style={{ fontSize: 10.5, color: colors.textFaint }}>
                    Salteá los {alreadyAnalyzed} que ya tienen análisis — corre sobre {targets.length - alreadyAnalyzed}.
                  </div>
                </span>
              </label>
              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, cursor: 'pointer', fontSize: 12.5 }}>
                <input type="radio" name="force-choice" checked={choice === 'force'} onChange={() => setChoice('force')} style={{ marginTop: 2 }} />
                <span>
                  Forzar re-análisis de todos
                  <div style={{ fontSize: 10.5, color: colors.textFaint }}>Vuelve a correr el análisis completo sobre los {targets.length}, incluso los que ya tenían análisis.</div>
                </span>
              </label>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button style={buttonPrimary} onClick={() => void handleRun()}>Empezar</button>
              <button style={smallBtn} onClick={onClose}>Cancelar</button>
            </div>
          </>
        )}

        {running && queue && (
          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 8 }}>
            Analizando {queue.current} de {queue.total}: <b>{queue.title}</b> ({queue.stage ?? 'empezando'})
          </div>
        )}

        {done && results && (
          <>
            {skippedCount > 0 && <div style={{ fontSize: 11.5, color: colors.textFaint, marginBottom: 8 }}>{skippedCount} saltados (ya tenían análisis).</div>}
            <ul style={{ margin: '0 0 14px', paddingLeft: 18, fontSize: 11.5, lineHeight: 1.7 }}>
              {results.map((r, i) => (
                <li key={i} style={{ color: r.ok ? colors.good : colors.danger }}>
                  {r.title}: {r.ok ? 'listo' : `error${r.error ? ` (${r.error})` : ''}`}
                </li>
              ))}
            </ul>
            <button style={smallBtn} onClick={onClose}>Cerrar</button>
          </>
        )}
      </div>
    </div>
  )
}
