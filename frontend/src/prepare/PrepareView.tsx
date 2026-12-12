// PREPARE - pipeline UI for a selected track plus the "Para revisar" section.
// Approve and Write to Rekordbox are real: the approval is a
// persisted decision (data/review_decisions) and the write goes through the
// all-or-nothing Rekordbox sync (see ReviewSection.tsx / reviewLogic.ts);
// tracks without a Rekordbox counterpart (mock data) cannot be approved or
// written. ANALYZE still never implies WRITE TO REKORDBOX.
//
// The 5-stage horizontal tracker (Audio -> Analysis -> Memory Cues ->
// Approval -> Rekordbox) is the primary "where is this track" visual;
// the detailed checklist below stays for per-artifact granularity, now
// color-coded by tier (computed/blue, approved/amber, written/green) so
// those three states never read as visually equal.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, RefreshCw } from 'lucide-react'
import { colors, inputStyle, buttonPrimary, buttonDisabled, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { useAvailableListHeight } from '../app/useAvailableListHeight'
import { scanNewOfficialLibrary, type LibraryScanResult } from './newLibraryScan'
import SectionGroundTruthEditor from './SectionGroundTruthEditor'
import ReviewSection, { TrackReviewActions, type ReviewState, type DudasState } from './ReviewSection'
import { AudioExclusivityContext, useAudioExclusivity } from './audioExclusivity'
import { runPhaAnalysis, type RealAnalysisSummary } from './phaAnalysis'
import UnanalyzedTracksSection from './UnanalyzedTracksSection'
import BatchAnalyzeDialog from './BatchAnalyzeDialog'
import { splitArtistTitle, toggleKeySelection, zoneCounts, type AvisoCode, type QueueKind, type ReviewEntry } from './reviewLogic'
import ZonesBar, { type Zone } from './ZonesBar'
import { apiGet } from '../api/client'
import { ByPathSchema } from '../api/phaSchemas'

type Tier = 'pending' | 'computed' | 'approved' | 'written' | 'error'

interface PipelineRow {
  label: string
  tier: Tier
  detail?: string
}

// Pipeline used to mirror a mock Track's per-artifact analysisStatus; now it derives the same 5 stages/8-row
// checklist straight from a real ReviewEntry (the same ~249 tracks "Para revisar" already shows), so this is the
// ONLY place that maps ReviewEntry's fields to that shape. No separate "computed" per-artifact tracking exists
// server-side (beatGrid/quadratures/hvr aren't reported individually) - hasGrid/proposedCues are the closest real
// signals for "was it analyzed at all" / "did that analysis produce anything".
function buildPipelineRows(e: ReviewEntry): PipelineRow[] {
  const hasCues = e.proposedCues > 0
  const cueTier: Tier = e.dbMatchesDecision === true ? 'written' : e.decision.status !== 'pending' ? 'approved' : hasCues ? 'computed' : 'pending'
  const analysisTier: Tier = e.hasGrid ? 'computed' : 'pending'
  return [
    { label: 'Audio en Rekordbox', tier: e.inRekordbox ? 'computed' : 'pending' },
    { label: 'Análisis (grilla)', tier: analysisTier },
    { label: 'Memory Cues', tier: cueTier, detail: hasCues ? `${e.proposedCues} cues` : undefined },
    { label: 'Revisado', tier: e.decision.status !== 'pending' ? 'approved' : 'pending' },
    { label: 'Escrito en Rekordbox', tier: e.dbMatchesDecision === true ? 'written' : 'pending' },
  ]
}

const TIER_COLOR: Record<Tier, string> = { pending: colors.inputBorder, computed: colors.computed, approved: colors.approved, written: colors.written, error: colors.danger }

function stageIndex(e: ReviewEntry): number {
  const written = e.dbMatchesDecision === true
  const approved = e.decision.status !== 'pending'
  const cues = e.proposedCues > 0
  const analyzed = e.hasGrid
  const audioReady = e.inRekordbox
  if (written) return 4
  if (approved) return 3
  if (cues) return 2
  if (analyzed) return 1
  if (audioReady) return 0
  return -1
}

const STAGES = ['Audio', 'Análisis', 'Memory Cues', 'Revisión', 'Rekordbox']

function StageTracker({ entry }: { entry: ReviewEntry }) {
  const current = stageIndex(entry)
  return (
    <div style={{ display: 'flex', alignItems: 'center', marginBottom: 26 }}>
      {STAGES.map((label, i) => {
        const done = i <= current
        const isLast = i === STAGES.length - 1
        const dotColor = i === 4 && done ? colors.written : i === 3 && done ? colors.approved : done ? colors.computed : colors.inputBorder
        return (
          <div key={label} style={{ display: 'flex', alignItems: 'center', flex: isLast ? 'none' : 1 }}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, flex: 'none' }}>
              <div
                style={{
                  width: 22,
                  height: 22,
                  borderRadius: '50%',
                  background: done ? dotColor : 'transparent',
                  border: `1.5px solid ${done ? dotColor : colors.inputBorder}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                {done && <Check size={12} color={colors.bg} strokeWidth={3} />}
              </div>
              <div style={{ fontSize: 10.5, color: done ? colors.text : colors.textFaint, fontWeight: done ? 600 : 400, whiteSpace: 'nowrap' }}>{label}</div>
            </div>
            {!isLast && <div style={{ flex: 1, height: 1.5, background: i < current ? colors.computed : colors.inputBorder, margin: '0 6px 18px' }} />}
          </div>
        )
      })}
    </div>
  )
}

type PrepTab = 'finder' | 'review' | 'escribir' | 'avisos' | 'pipeline'
// The three zones (Para revisar / Listos para escribir / Avisos) are always on screen as cards (ZonesBar); these two are the tools around them.
const PREP_TABS: Array<{ id: 'finder' | 'pipeline'; label: string }> = [
  { id: 'finder', label: 'Sin analizar' },
  { id: 'pipeline', label: 'Tema por tema' },
]
const ZONE_OF_TAB: Partial<Record<PrepTab, Zone>> = { review: 'revisar', escribir: 'escribir', avisos: 'avisos' }

export default function PrepareView({ review, dudas }: { review: ReviewState; dudas: DudasState }) {
  // Puramente de presentación - agrupa los 4 bloques ya existentes (scan header + Tracks sin analizar, Para
  // revisar, y el rail Tracks(N)+StageTracker) bajo pestañas; ninguno cambió de lógica, solo de dónde se
  // renderiza. `review`/`vocal` ahora vienen de AppShell.tsx (nunca se desmonta), no de un hook local acá - así
  // salir de Prepare y volver no vuelve a pagar el fetch costoso (ambos spawnean Python, ver ReviewSection.tsx).
  const [prepTab, setPrepTab] = useState<PrepTab>('review')
  // what the list of each zone is narrowed to (a pill of its card)
  const [kindFilter, setKindFilter] = useState<QueueKind | null>(null)
  const [avisoFilter, setAvisoFilter] = useState<AvisoCode | null>(null)
  const zoneCountsNow = useMemo(() => zoneCounts(review.entries, dudas.questions), [review.entries, dudas.questions])
  const questionsReady = !dudas.loading && (Object.keys(dudas.optionsByKind).length > 0 || dudas.error !== null)
  // Pipeline used to keep its own `tracks: Track[]` (mock Old Library + the New Official scan result) - now it
  // lists review.entries directly (the same real ~249 tracks "Para revisar" already has), selection by `key`.
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)
  const [scanInfo, setScanInfo] = useState<Pick<LibraryScanResult, 'configured' | 'libraryPath' | 'filesFound' | 'invalid'> | null>(null)

  // Real ANALYZE, for any track in Pipeline (old/dev/new all share the same real pipeline now - see phaAnalysis.ts).
  const [analyzing, setAnalyzing] = useState(false)
  const [analyzeStage, setAnalyzeStage] = useState<string | null>(null)
  const [analyzeError, setAnalyzeError] = useState<string | null>(null)
  const [analyzeSummaries, setAnalyzeSummaries] = useState<Record<string, RealAnalysisSummary>>({})

  // Bulk analyze (Pipeline): same "Seleccionar" click-to-highlight pattern as Review's multi-select (no
  // checkboxes - a row's click toggles it into the marked set instead of opening it). To target every track
  // still missing analysis, filter to "Sin analizar" first (pipelineFilter) - "Todos" then selects only what's
  // visible under that filter, so there's one path for "select some" and "select everything missing" instead of
  // a separate shortcut button. Either way opens the same BatchAnalyzeDialog, which is where the user picks "only
  // the ones missing analysis" vs "force all of them".
  const [pipelineSelectMode, setPipelineSelectMode] = useState(false)
  const [pipelineSelectedKeys, setPipelineSelectedKeys] = useState<Set<string>>(new Set())
  const [pipelineFilter, setPipelineFilter] = useState<'all' | 'unanalyzed'>('all')
  const [batchAnalyzeKeys, setBatchAnalyzeKeys] = useState<string[] | null>(null)
  const railRef = useRef<HTMLDivElement>(null)
  const railListRef = useRef<HTMLDivElement>(null)
  const railListHeight = useAvailableListHeight(railRef, railListRef)
  // Finder's own content (rescan header + "Tracks sin analizar") is naturally short - wrapping it in the same
  // fixed-height, own-scrollbar box as Library/Review/Pipeline's lists (instead of letting it end wherever its
  // content happens to end) is what makes the four look like the same height at a glance instead of Finder
  // reading as a half-empty page next to the other three.
  const finderRef = useRef<HTMLDivElement>(null)
  const finderBoxRef = useRef<HTMLDivElement>(null)
  const finderBoxHeight = useAvailableListHeight(finderRef, finderBoxRef)

  // Section Ground Truth editor (docs/SECTION_GROUND_TRUTH_V1.md) - a separate, standalone tool, not Game 4.
  const [sectionEditorOpen, setSectionEditorOpen] = useState(false)
  // Resolved on demand per selected entry via GET /api/tracks/by-path (ReviewEntry has no registryTrackId of its
  // own - that field only ever existed on mock Track data). undefined = not checked yet for this entry, null =
  // confirmed not registered (the "Edit Sections" button only shows for a real, non-null id).
  const [registryTrackId, setRegistryTrackId] = useState<string | null | undefined>(undefined)

  // One audio-exclusivity registry for the whole page: "Para revisar"'s cue player and "Vocales"'s question/batch
  // players all share it, so playing a clip in one section always pauses whatever was playing in the other.
  const audioExclusivity = useAudioExclusivity()

  async function runScan() {
    setScanning(true)
    setScanError(null)
    try {
      const scan = await scanNewOfficialLibrary()
      setScanInfo({ configured: scan.configured, libraryPath: scan.libraryPath, filesFound: scan.filesFound, invalid: scan.invalid })
    } catch (err) {
      setScanError(err instanceof Error ? err.message : String(err))
    } finally {
      setScanning(false)
    }
  }

  useEffect(() => {
    void runScan()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const entry = review.entries.find((e) => e.key === selectedKey)

  useEffect(() => {
    setRegistryTrackId(undefined)
    if (!entry) return
    let cancelled = false
    apiGet(`/api/tracks/by-path?path=${encodeURIComponent(entry.path)}`, ByPathSchema)
      .then((body) => { if (!cancelled) setRegistryTrackId(body.registryTrackId) })
      .catch(() => { if (!cancelled) setRegistryTrackId(null) })
    return () => { cancelled = true }
  }, [entry?.path])

  async function handleAnalyze() {
    if (!entry) return
    setAnalyzing(true)
    setAnalyzeStage('empezando')
    setAnalyzeError(null)
    const key = entry.key
    try {
      const summary = await runPhaAnalysis({ audioPath: entry.path, label: entry.name }, setAnalyzeStage)
      setAnalyzeSummaries((prev) => ({ ...prev, [key]: summary }))
      await review.refresh() // real result now lives in entry.proposedCues/hasGrid/etc, not local component state
    } catch (err) {
      setAnalyzeError(err instanceof Error ? err.message : String(err))
    } finally {
      setAnalyzing(false)
      setAnalyzeStage(null)
    }
  }

  const rows = entry ? buildPipelineRows(entry) : []
  const lastSummary = entry ? analyzeSummaries[entry.key] : undefined
  const newCount = review.entries.filter((e) => e.source === 'new').length
  const missingAnalysisCount = review.entries.filter((e) => !e.hasGrid).length
  const pipelineEntries = pipelineFilter === 'unanalyzed' ? review.entries.filter((e) => !e.hasGrid) : review.entries

  if (sectionEditorOpen && entry && registryTrackId) {
    const { artist, title } = splitArtistTitle(entry.name)
    return <SectionGroundTruthEditor registryTrackId={registryTrackId} title={title} artist={artist} onClose={() => setSectionEditorOpen(false)} />
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader title="Preparar" subtitle="Analizar nunca escribe en Rekordbox: cada paso es una acción aparte" />

      <ZonesBar
        counts={zoneCountsNow}
        active={ZONE_OF_TAB[prepTab] ?? null}
        ready={questionsReady}
        onZone={(z) => setPrepTab(z === 'revisar' ? 'review' : z)}
        onKind={(k) => { setKindFilter(k); setPrepTab('review') }}
        onAviso={(c) => { setAvisoFilter(c); setPrepTab('avisos') }}
      />

      <div style={{ display: 'flex', gap: 6, marginBottom: 16 }}>
        {PREP_TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setPrepTab(t.id)}
            style={prepTab === t.id ? { ...buttonPrimary, padding: '5px 14px', fontSize: 12 } : { ...buttonPrimary, padding: '5px 14px', fontSize: 12, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* key={prepTab} replays the pha-enter fade-in (motion.css) on every tab switch. */}
      <div key={prepTab} className="pha-enter">
      {prepTab === 'finder' && (
        <div ref={finderRef}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
            <button
              onClick={runScan}
              disabled={scanning}
              style={{ ...(scanning ? buttonDisabled : buttonPrimary), display: 'flex', alignItems: 'center', gap: 6, background: scanning ? undefined : 'transparent', border: `1px solid ${colors.inputBorder}`, color: scanning ? undefined : colors.textDim }}
            >
              <RefreshCw size={12} />
              {scanning ? 'Buscando…' : 'Volver a buscar archivos nuevos'}
            </button>
            {scanInfo?.configured && (
              <span style={{ fontSize: 10.5, color: colors.textFaint }}>
                {scanInfo.libraryPath} · {newCount} {newCount === 1 ? 'tema' : 'temas'} · {scanInfo.filesFound} {scanInfo.filesFound === 1 ? 'archivo revisado' : 'archivos revisados'}
                {scanInfo.invalid.length > 0 && ` · ${scanInfo.invalid.length} con problemas`}
              </span>
            )}
            {scanInfo && !scanInfo.configured && <span style={{ fontSize: 10.5, color: colors.warn }}>Falta elegir la carpeta de la biblioteca nueva en Ajustes.</span>}
          </div>
          {scanError && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 10 }}>{scanError}</div>}
          <div ref={finderBoxRef} style={{ maxHeight: finderBoxHeight, overflowY: 'auto', border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.bg, padding: 16 }}>
            {/* 2026-10-07: "Analizar todos" now just enqueues on the shared server-side queue and returns
                immediately - there is no longer a single "this one track just finished" moment in THIS
                component to trigger review.refresh() from (tracks can finish long after the user has navigated
                away). Use the "Actualizar" button once a track shows "done" in the shared AnalysisRunsBar. */}
            <UnanalyzedTracksSection />
            {scanInfo && scanInfo.invalid.length > 0 && (
              <div style={{ fontSize: 10.5, color: colors.textFaint, lineHeight: 1.6 }}>
                {scanInfo.invalid.map((e) => (
                  <div key={e.path}>
                    ⚠ {e.reason.replace(/_/g, ' ')}: {e.path}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {prepTab === 'review' && (
        <AudioExclusivityContext.Provider value={audioExclusivity}>
          <ReviewSection state={review} dudas={dudas} kindFilter={kindFilter} onKindFilter={setKindFilter} />
        </AudioExclusivityContext.Provider>
      )}

      {prepTab === 'escribir' && (
        <AudioExclusivityContext.Provider value={audioExclusivity}>
          <ReviewSection state={review} dudas={dudas} view="escribir" />
        </AudioExclusivityContext.Provider>
      )}

      {prepTab === 'avisos' && (
        <AudioExclusivityContext.Provider value={audioExclusivity}>
          <ReviewSection state={review} dudas={dudas} view="avisos" avisoFilter={avisoFilter} onAvisoFilter={setAvisoFilter} />
        </AudioExclusivityContext.Provider>
      )}

      {prepTab === 'pipeline' && (
      <div ref={railRef} style={{ display: 'flex', gap: 20, alignItems: 'stretch' }}>
        {/* Track queue rail (design 07): same list-with-selection UI as before, now the real ~249 review.entries. */}
        <div style={{ width: 260, flex: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 12, overflow: 'hidden', background: colors.bg }}>
          <div style={{ padding: '14px 16px', borderBottom: `1px solid ${colors.divider}` }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
              <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: '0.04em', color: colors.textFaint }}>
                Temas ({pipelineEntries.length}{pipelineFilter === 'unanalyzed' ? ` de ${review.entries.length}` : ''})
              </span>
              <button
                onClick={() => {
                  setPipelineSelectMode((v) => !v)
                  setPipelineSelectedKeys(new Set())
                }}
                style={{ ...(pipelineSelectMode ? buttonPrimary : buttonDisabled), marginLeft: 'auto', padding: '3px 9px', fontSize: 10.5, height: 'auto', border: pipelineSelectMode ? 'none' : `1px solid ${colors.inputBorder}`, color: pipelineSelectMode ? undefined : colors.textDim, cursor: 'pointer' }}
              >
                {pipelineSelectMode ? 'Cancelar' : 'Seleccionar'}
              </button>
            </div>
            {/* Filtering to "Sin analizar" then Seleccionar > Todos > Analizar seleccionados replaces the old
                standalone "Analizar restantes" shortcut - one path for both "select a few" and "select everything
                missing", instead of a separate button that only covered the second case. */}
            <div style={{ marginBottom: pipelineSelectMode ? 8 : 0 }}>
              <button
                onClick={() => setPipelineFilter((f) => (f === 'unanalyzed' ? 'all' : 'unanalyzed'))}
                style={{
                  ...buttonDisabled,
                  padding: '3px 9px',
                  fontSize: 10.5,
                  height: 'auto',
                  cursor: 'pointer',
                  ...(pipelineFilter === 'unanalyzed' ? { background: colors.accentWash, border: `1px solid ${colors.accent}`, color: colors.text } : { color: colors.textDim }),
                }}
              >
                Sin analizar ({missingAnalysisCount})
              </button>
            </div>
            {pipelineSelectMode && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                <button onClick={() => setPipelineSelectedKeys(new Set(pipelineEntries.map((e) => e.key)))} style={{ ...buttonDisabled, padding: '3px 9px', fontSize: 10.5, height: 'auto', color: colors.textDim, cursor: 'pointer' }}>
                  Todos
                </button>
                <button onClick={() => setPipelineSelectedKeys(new Set())} style={{ ...buttonDisabled, padding: '3px 9px', fontSize: 10.5, height: 'auto', color: colors.textDim, cursor: 'pointer' }}>
                  Ninguno
                </button>
                <button
                  disabled={pipelineSelectedKeys.size === 0}
                  onClick={() => setBatchAnalyzeKeys([...pipelineSelectedKeys])}
                  style={
                    pipelineSelectedKeys.size === 0
                      ? { ...buttonDisabled, padding: '3px 9px', fontSize: 10.5, height: 'auto' }
                      // border: 1px solid transparent (buttonPrimary itself has none) - same 1px border box as the
                      // disabled state above, so the button doesn't grow/shrink by 2px when selection count flips
                      // it between the two styles.
                      : { ...buttonPrimary, padding: '3px 9px', fontSize: 10.5, height: 'auto', border: '1px solid transparent' }
                  }
                >
                  Analizar seleccionados ({pipelineSelectedKeys.size})
                </button>
              </div>
            )}
          </div>
          <div ref={railListRef} style={{ maxHeight: railListHeight, overflowY: 'auto' }}>
            {pipelineEntries.map((e) => {
              const marked = pipelineSelectMode && pipelineSelectedKeys.has(e.key)
              const active = !pipelineSelectMode && e.key === selectedKey
              return (
                <button
                  key={e.key}
                  onClick={() => (pipelineSelectMode ? setPipelineSelectedKeys((s) => toggleKeySelection(s, e.key)) : setSelectedKey(e.key))}
                  style={{
                    display: 'block',
                    width: '100%',
                    textAlign: 'left',
                    padding: '10px 16px',
                    border: 'none',
                    borderBottom: `1px solid ${colors.rowDivider}`,
                    borderLeft: `2px solid ${marked || active ? colors.accent : 'transparent'}`,
                    background: marked ? colors.accentWash : active ? colors.card : 'transparent',
                    color: colors.text,
                    fontFamily: 'inherit',
                    cursor: 'pointer',
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{e.name}</div>
                  <div style={{ fontSize: 11, color: colors.textFaint, marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {e.proposedCues} cues
                  </div>
                </button>
              )
            })}
          </div>
        </div>
        {/* alignItems:'stretch' on the rail row above (+ display:flex/flexDirection:column here) lets this side
            match the rail's height instead of stopping short at its own natural content height - the
            rows/actions row below grows (flex:1) to fill the extra space, so the checklist card ends up "a
            penitas" taller instead of leaving a visible gap under it. */}
        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
      {!entry ? (
        <div style={{ color: colors.textFaint, fontSize: 13 }}>Elegí un tema de la lista.</div>
      ) : (
        <>
          <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: '20px 24px', marginBottom: 18 }}>
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 4 }}>{entry.name}</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 10, rowGap: 3, fontSize: 11, color: colors.textFaint, marginBottom: 18, maxWidth: 640 }}>
              <span>Archivo</span>
              <span style={{ color: colors.textDim, wordBreak: 'break-all' }}>{entry.path}</span>
              <span>En Rekordbox</span>
              <span style={{ color: colors.textDim }}>{entry.inRekordbox ? 'sí' : 'no'}</span>
              <span>Con grilla</span>
              <span style={{ color: colors.textDim }}>{entry.hasGrid ? 'sí' : 'no'}</span>
            </div>
            <StageTracker entry={entry} />
          </div>

          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', flex: 1 }}>
            <div style={{ flex: '1 1 360px', background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: '6px 18px' }}>
              {rows.map((r) => (
                <div key={r.label} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '9px 0', borderBottom: `1px solid ${colors.cardBorder}` }}>
                  <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: TIER_COLOR[r.tier] }} />
                  <span style={{ fontSize: 12.5 }}>{r.label}</span>
                  {r.detail && <span style={{ fontSize: 10, color: colors.textFaint, marginLeft: 'auto', letterSpacing: 0.3 }}>{r.detail}</span>}
                </div>
              ))}
            </div>

            <div style={{ flex: '1 1 240px', display: 'flex', flexDirection: 'column', gap: 8, alignSelf: 'flex-start', maxWidth: 260 }}>
              <button onClick={() => void handleAnalyze()} disabled={analyzing} style={analyzing ? buttonDisabled : buttonPrimary}>
                {analyzing ? `Analizando… (${analyzeStage ?? 'empezando'})` : 'Analizar'}
              </button>
              {analyzeError && <div style={{ fontSize: 10.5, color: colors.danger }}>{analyzeError}</div>}
              <TrackReviewActions entry={entry} state={review} />
              <div style={{ fontSize: 10.5, color: colors.textFaint, marginTop: 4, lineHeight: 1.5 }}>Escribir solo se habilita con una aprobación vigente, una vista previa reciente, Rekordbox cerrado y sin bloqueos.</div>

              {registryTrackId && (
                <button
                  onClick={() => setSectionEditorOpen(true)}
                  style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, marginTop: 10 }}
                >
                  Editar secciones
                </button>
              )}

              {lastSummary && (
                <div style={{ marginTop: 10, padding: '10px 12px', background: colors.inputBg, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, fontSize: 10.5, color: colors.textDim, lineHeight: 1.6 }}>
                  <div style={{ fontWeight: 700, marginBottom: 4, color: lastSummary.final_status === 'READY' ? colors.good : lastSummary.final_status === 'MANUAL_REVIEW' ? colors.warn : colors.danger }}>
                    {lastSummary.final_status === 'READY' ? 'Listo' : lastSummary.final_status === 'MANUAL_REVIEW' ? 'Revisar a mano' : 'Falló'}
                  </div>
                  {lastSummary.beat_anchor && (
                    <div>
                      pulso: {lastSummary.beat_anchor.anchor_method} · {lastSummary.beat_anchor.bpm?.toFixed(2)} BPM · {lastSummary.beat_anchor.beat_count} beats
                    </div>
                  )}
                  {lastSummary.quadratures && <div>cuadraturas: {lastSummary.quadratures.count}</div>}
                  {lastSummary.vocal && <div>tramos con voz: {lastSummary.vocal.region_count}</div>}
                  {lastSummary.timeline && <div>tramos de estado: {lastSummary.timeline.state_runs} ({lastSummary.timeline.unique_states?.join(', ')})</div>}
                  {lastSummary.memory_cues && <div>memory cues: {lastSummary.memory_cues.cue_count}</div>}
                  {lastSummary.other_bands?.status === 'FAILED' && (
                    <div style={{ color: colors.warn, marginTop: 4 }}>listo, con bandas de percusión pendientes (falló el cálculo automático; sin esto no se puede detectar «Posible filtro de kick»)</div>
                  )}
                  {lastSummary.melody?.status === 'FAILED' && (
                    <div style={{ color: colors.warn, marginTop: 4 }}>listo, con Melodía pendiente (falló el análisis automático de Melodía)</div>
                  )}
                  {lastSummary.error && <div style={{ color: colors.danger, marginTop: 4 }}>{lastSummary.failed_stage}: {lastSummary.error}</div>}
                </div>
              )}
            </div>
          </div>
        </>
      )}
        </div>
      </div>
      )}
      </div>

      {batchAnalyzeKeys && (
        <BatchAnalyzeDialog
          keys={batchAnalyzeKeys}
          entries={review.entries}
          onClose={() => setBatchAnalyzeKeys(null)}
          onDone={() => {
            void review.refresh()
            setPipelineSelectMode(false)
            setPipelineSelectedKeys(new Set())
          }}
        />
      )}
    </div>
  )
}
