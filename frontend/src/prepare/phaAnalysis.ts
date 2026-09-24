// Shared client for /api/pha-analysis/run + /status (frontend/devserver/analysisProxyPlugin.ts) - the real
// per-track ANALYZE pipeline (scripts/product/analyze_new_library_track_v1.py). Used both by the "Analyze"
// button (PrepareView.tsx, one track picked from the mock library) and by "Tracks sin analizar"
// (UnanalyzedTracksSection.tsx, a sequential queue over several Rekordbox tracks with no PHA analysis yet).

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
}

/** Runs the real analysis pipeline on one track end to end: starts the run, polls status.json every 2s
 * (onStage fires with the current frozen-pipeline stage name - never a fabricated percentage, matching the
 * "Analyze" button's own longstanding rule), and resolves with the final summary once the run finishes
 * (success, MANUAL_REVIEW, or FAILED - only a network/HTTP problem rejects). */
export async function runPhaAnalysis(args: { audioPath: string; sourceUrl?: string }, onStage?: (stage: string) => void): Promise<RealAnalysisSummary> {
  const res = await fetch('/api/pha-analysis/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ audioPath: args.audioPath, sourceUrl: args.sourceUrl }),
  })
  if (res.status !== 202) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || `analyze failed to start (${res.status})`)
  }
  const { runId } = await res.json()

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
