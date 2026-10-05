// Shared client for /api/pha-analysis/run + /status (frontend/devserver/analysisProxyPlugin.ts) - the real
// per-track ANALYZE pipeline (scripts/product/analyze_new_library_track_v1.py). Used both by the "Analyze"
// button (PrepareView.tsx, one track picked from the mock library) and by "Tracks sin analizar"
// (UnanalyzedTracksSection.tsx, a sequential queue over several Rekordbox tracks with no PHA analysis yet).
import { registerRun, updateStage, completeRun, getRunsToResume } from '../app/analysisRunsStore'

// Shape of analyze_new_library_track_v1.py's summary.json - only the fields either caller actually reads.
export interface RealAnalysisSummary {
  final_status: 'READY' | 'MANUAL_REVIEW' | 'FAILED'
  failed_stage?: string
  error?: string
  beat_anchor?: { status: string; anchor_method?: string; bpm?: number; beat_count?: number }
  quadratures?: { status: string; count?: number }
  harmonic?: { status: string }
  rhythm?: { status: string }
  vocal?: { status: string; region_count?: number }
  timeline?: { status: string; state_runs?: number; unique_states?: string[] }
  memory_cues?: { status: string; cue_count?: number }
  /** "Posible filtro de kick" evidence, computed in the same pass as kick_bars - non-fatal, see review_flags.RHYTHM_BANDS_PENDING. */
  other_bands?: { status: 'OK' | 'FAILED'; error?: string }
  /** Melody V1, chained after the base analysis - non-fatal, see review_flags.MELODY_PENDING. */
  melody?: { status: 'OK' | 'FAILED'; error?: string }
}

/** Polls an already-started run's status.json every 2s (onStage fires with the current frozen-pipeline stage
 * name - never a fabricated percentage) until it resolves with the final summary. Split out from
 * runPhaAnalysis() so AppShell.tsx can resume watching a run that was already in flight before a page refresh,
 * without starting a second one via /run. */
export async function pollAnalysisRun(runId: string, onStage?: (stage: string) => void): Promise<RealAnalysisSummary> {
  // eslint-disable-next-line no-constant-condition
  while (true) {
    await new Promise((r) => setTimeout(r, 2000))
    const poll = await fetch(`/api/pha-analysis/status?runId=${encodeURIComponent(runId)}`)
    if (!poll.ok) throw new Error(`lost track of analysis run (${poll.status})`)
    const { status, summary } = await poll.json()
    if (status?.stage) onStage?.(status.stage)
    if (summary) return summary as RealAnalysisSummary
  }
}

function labelFor(audioPath: string): string {
  return audioPath.split(/[\\/]/).pop() || audioPath
}

/** Runs the real analysis pipeline on one track end to end: starts the run, polls status.json every 2s
 * (onStage fires with the current frozen-pipeline stage name - never a fabricated percentage, matching the
 * "Analyze" button's own longstanding rule), and resolves with the final summary once the run finishes
 * (success, MANUAL_REVIEW, or FAILED - only a network/HTTP problem rejects). Every call is automatically
 * registered in analysisRunsStore.ts, so the bottom AnalysisRunsBar shows it regardless of which tab is open,
 * with no extra wiring needed at the call site. */
export async function runPhaAnalysis(args: { audioPath: string; sourceUrl?: string; force?: boolean; label?: string }, onStage?: (stage: string) => void): Promise<RealAnalysisSummary> {
  const res = await fetch('/api/pha-analysis/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ audioPath: args.audioPath, sourceUrl: args.sourceUrl, force: args.force }),
  })
  if (res.status !== 202) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || `analyze failed to start (${res.status})`)
  }
  const { runId } = await res.json()
  registerRun(runId, args.audioPath, args.label ?? labelFor(args.audioPath))

  try {
    const summary = await pollAnalysisRun(runId, (stage) => {
      updateStage(runId, stage)
      onStage?.(stage)
    })
    completeRun(runId, summary.final_status !== 'FAILED', summary.final_status === 'FAILED' ? summary.error : undefined)
    return summary
  } catch (err) {
    completeRun(runId, false, err instanceof Error ? err.message : String(err))
    throw err
  }
}

/** Called once from AppShell.tsx on app mount: resumes watching any run that was still 'running' when the page
 * was last open (persisted in analysisRunsStore.ts's localStorage) - the Python subprocess itself never stopped
 * (it's server-side, tied to the dev server process, not the browser tab), only the UI lost track of it. If the
 * dev server itself was restarted in the meantime, the runId is gone server-side too and /status 404s - that's
 * reported as a normal failed completion, not thrown further (nothing meaningful to retry). */
export function resumeInFlightRuns() {
  for (const r of getRunsToResume()) {
    pollAnalysisRun(r.runId, (stage) => updateStage(r.runId, stage))
      .then((summary) => completeRun(r.runId, summary.final_status !== 'FAILED', summary.final_status === 'FAILED' ? summary.error : undefined))
      .catch((err) => completeRun(r.runId, false, err instanceof Error ? err.message : String(err)))
  }
}
