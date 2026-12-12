// Shared client for /api/pha-analysis/run + /status (frontend/devserver/analysisProxyPlugin.ts) - the real
// per-track ANALYZE pipeline (scripts/product/analyze_new_library_track_v1.py). Used by the "Analyze" button
// (PrepareView.tsx), "Analizar seleccionados" (BatchAnalyzeDialog.tsx) and "Reanalizar" (ReviewSection.tsx).
//
// 2026-10-07 (server-side ANALYZE queue): /run and /status are now a thin compat shim over the one shared
// server-side queue (analysisQueueWorker.ts) - this file's own public contract (runPhaAnalysis returning a
// Promise<RealAnalysisSummary>, onStage firing with the real stage name) is UNCHANGED, so none of its callers
// needed to change. What moved: progress is shown by AnalysisRunsBar.tsx polling the server queue directly
// (GET /api/pha-analysis/queue) instead of a per-tab localStorage store - a run surviving a page refresh is now
// just "the queue is still the source of truth", nothing here needs to re-register or resume anything.

// Shape of analyze_new_library_track_v1.py's summary.json - only the fields either caller actually reads.
import { apiFetchJson } from '../api/client'
import { AnalysisRunErrorSchema, AnalysisRunStartSchema, AnalysisStatusSchema } from '../api/phaSchemas'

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

/** Polls an already-enqueued item's status every 2s (onStage fires with the current frozen-pipeline stage name -
 * never a fabricated percentage) until it resolves with the final summary. */
export async function pollAnalysisRun(runId: string, onStage?: (stage: string) => void): Promise<RealAnalysisSummary> {
  // eslint-disable-next-line no-constant-condition
  while (true) {
    await new Promise((r) => setTimeout(r, 2000))
    const poll = await apiFetchJson(`/api/pha-analysis/status?runId=${encodeURIComponent(runId)}`)
    if (!poll.ok) throw new Error(`Se perdió el seguimiento del análisis (${poll.status}).`)
    const { status, summary } = AnalysisStatusSchema.parse(poll.json)
    if (status?.stage) onStage?.(status.stage)
    if (summary) return summary as unknown as RealAnalysisSummary
  }
}

/** Runs the real analysis pipeline on one track end to end: enqueues it on the shared server-side queue, polls
 * status.json every 2s (onStage fires with the current frozen-pipeline stage name - never a fabricated
 * percentage, matching the "Analyze" button's own longstanding rule), and resolves with the final summary once
 * the run finishes (success, MANUAL_REVIEW, or FAILED - only a network/HTTP problem rejects). Progress is also
 * visible in AnalysisRunsBar.tsx regardless of which tab is open - it polls the same server queue directly, no
 * extra wiring needed at this call site. */
export async function runPhaAnalysis(args: { audioPath: string; sourceUrl?: string; force?: boolean; label?: string }, onStage?: (stage: string) => void): Promise<RealAnalysisSummary> {
  const res = await apiFetchJson('/api/pha-analysis/run', { method: 'POST', body: { audioPath: args.audioPath, sourceUrl: args.sourceUrl, force: args.force } })
  if (res.status !== 202) {
    const body = AnalysisRunErrorSchema.safeParse(res.json)
    throw new Error((body.success ? body.data.error : null) || `No se pudo empezar el análisis (${res.status}).`)
  }
  const { runId } = AnalysisRunStartSchema.parse(res.json)
  return pollAnalysisRun(runId, onStage)
}
