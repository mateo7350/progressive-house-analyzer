// Fixed bar at the very bottom of the app, mounted once in AppShell.tsx (which never unmounts - see
// AppShell.tsx's own comment on why data is lifted there instead of inside PrepareView), so it survives
// switching sections/tabs. Backed by analysisRunsStore.ts, which persists in-flight runs to localStorage and
// AppShell.tsx resumes watching them on mount - so a real page refresh doesn't lose track of an analysis that's
// still running server-side either. `sidebarWidth` (passed from AppShell.tsx, tracks collapsed/expanded/hidden)
// keeps the bar from covering the sidebar.
import { useSyncExternalStore } from 'react'
import { X } from 'lucide-react'
import { colors, motion } from './theme'
import { subscribe, getRuns, dismissRun } from './analysisRunsStore'

const STAGE_LABEL: Record<string, string> = {
  starting: 'iniciando',
  beat_anchor: 'beat/anchor',
  quadratures: 'quadratures',
  harmonic: 'armónico',
  rhythm: 'ritmo',
  vocal: 'voz',
  timeline: 'timeline',
  memory_cues: 'memory cues',
  done: 'listo',
}

// The real, fixed stage order analyze_new_library_track_v1.py itself reports through status.json (set_status()
// calls, in this exact order) - not a time estimate. The percent below is "how many of these known stages have
// started", a real discrete count, not a fabricated smooth/time-based number.
const STAGES = ['beat_anchor', 'quadratures', 'harmonic', 'rhythm', 'vocal', 'timeline', 'memory_cues']

function stagePercent(stage: string | null, status: 'running' | 'done' | 'error'): number {
  if (status === 'done') return 100
  const idx = stage ? STAGES.indexOf(stage) : -1
  if (idx === -1) return 0
  return Math.round((idx / STAGES.length) * 100)
}

export default function AnalysisRunsBar({ sidebarWidth }: { sidebarWidth: number }) {
  const runs = useSyncExternalStore(subscribe, getRuns)
  if (runs.length === 0) return null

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
      {runs.map((r) => {
        const pct = stagePercent(r.stage, r.status)
        const barColor = r.status === 'error' ? colors.danger : r.status === 'done' ? colors.good : colors.accent
        return (
          <div key={r.runId} style={{ padding: '7px 16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 11.5, marginBottom: 4 }}>
              <span
                className={r.status === 'running' ? 'pha-pulse' : undefined}
                style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: barColor }}
              />
              <span style={{ fontWeight: 700, color: colors.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 320 }}>{r.label}</span>
              <span style={{ color: colors.textFaint }}>
                {r.status === 'running' && (STAGE_LABEL[r.stage ?? ''] ?? r.stage ?? 'iniciando')}
                {r.status === 'done' && 'Listo'}
                {r.status === 'error' && `Error${r.error ? `: ${r.error}` : ''}`}
              </span>
              <span style={{ color: colors.textFaint, fontVariantNumeric: 'tabular-nums', marginLeft: 'auto' }}>{pct}%</span>
              <button
                onClick={() => dismissRun(r.runId)}
                title="Ocultar"
                style={{ background: 'transparent', border: 'none', color: colors.textFaint, cursor: 'pointer', padding: 4, display: 'flex' }}
              >
                <X size={13} />
              </button>
            </div>
            <div style={{ height: 4, borderRadius: 999, background: colors.inputBg, overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${pct}%`, borderRadius: 999, background: barColor, transition: `width ${motion.slow} ${motion.ease}` }} />
            </div>
          </div>
        )
      })}
    </div>
  )
}
