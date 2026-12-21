// PREPARE - the three zones of the review queue (Para revisar / Listos para escribir / Avisos, ReviewSection.tsx)
// and the files still to analyze (UnanalyzedTracksSection.tsx). Writing to Rekordbox is a separate, explicit step.
import { useEffect, useMemo, useRef, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { colors, buttonPrimary, buttonDisabled, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { useAvailableListHeight } from '../app/useAvailableListHeight'
import { scanNewOfficialLibrary, type LibraryScanResult } from './newLibraryScan'
import ReviewSection, { type ReviewState, type DudasState } from './ReviewSection'
import { AudioExclusivityContext, useAudioExclusivity } from './audioExclusivity'
import UnanalyzedTracksSection from './UnanalyzedTracksSection'
import { zoneCounts, type AvisoCode, type QueueKind } from './reviewLogic'
import ZonesBar, { type Zone } from './ZonesBar'
import { confirmLeaveMarks } from './unsavedMarks'
import { T } from '../texts'

type PrepTab = 'finder' | 'review' | 'escribir' | 'avisos'
// The three zones (Para revisar / Listos para escribir / Avisos) are always on screen as cards (ZonesBar); this is the tool beside them.
const PREP_TABS: Array<{ id: 'finder'; label: string }> = [{ id: 'finder', label: T.prepare.prepareView.sinAnalizar }]
const ZONE_OF_TAB: Partial<Record<PrepTab, Zone>> = { review: 'revisar', escribir: 'escribir', avisos: 'avisos' }

export default function PrepareView({ review, dudas }: { review: ReviewState; dudas: DudasState }) {
  // `review` and `dudas` come from AppShell (never unmounted): leaving Preparar and coming back does not pay the
  // costly fetch again.
  const [prepTab, setPrepTab] = useState<PrepTab>('review')
  // another tab unmounts the open track: with unsaved section marks, ask first
  const goTab = (tab: PrepTab, before?: () => void) => {
    if (tab !== prepTab && !confirmLeaveMarks()) return
    before?.()
    setPrepTab(tab)
  }
  // what the list of each zone is narrowed to (a pill of its card)
  const [kindFilter, setKindFilter] = useState<QueueKind | null>(null)
  const [avisoFilter, setAvisoFilter] = useState<AvisoCode | null>(null)
  const zoneCountsNow = useMemo(() => zoneCounts(review.entries, dudas.questions), [review.entries, dudas.questions])
  const questionsReady = !dudas.loading && (Object.keys(dudas.optionsByKind).length > 0 || dudas.error !== null)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)
  const [scanInfo, setScanInfo] = useState<Pick<LibraryScanResult, 'configured' | 'libraryPath' | 'filesFound' | 'invalid'> | null>(null)

  // Finder's own content (rescan header + "Tracks sin analizar") is naturally short - wrapping it in the same
  // fixed-height, own-scrollbar box as the Library and Review lists (instead of letting it end wherever its
  // content happens to end) is what makes the four look like the same height at a glance instead of Finder
  // reading as a half-empty page next to the other three.
  const finderRef = useRef<HTMLDivElement>(null)
  const finderBoxRef = useRef<HTMLDivElement>(null)
  const finderBoxHeight = useAvailableListHeight(finderRef, finderBoxRef)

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

  const newCount = review.entries.filter((e) => e.source === 'new').length
  return (
    <div style={pageContentStyle}>
      <SectionHeader title={T.prepare.prepareView.preparar} subtitle={T.prepare.prepareView.analizarNuncaEscribeEnRekordbox} />

      <ZonesBar
        counts={zoneCountsNow}
        active={ZONE_OF_TAB[prepTab] ?? null}
        ready={questionsReady}
        onZone={(z) => goTab(z === 'revisar' ? 'review' : z)}
        onKind={(k) => goTab('review', () => setKindFilter(k))}
        onAviso={(c) => goTab('avisos', () => setAvisoFilter(c))}
      />

      <div style={{ display: 'flex', gap: 6, marginBottom: 16 }}>
        {PREP_TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => goTab(t.id)}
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
              {scanning ? T.prepare.prepareView.buscando : T.prepare.prepareView.volverARevisarLaCarpeta}
            </button>
            {scanInfo?.configured && (
              <span style={{ fontSize: 10.5, color: colors.textFaint }}>
                {scanInfo.libraryPath} · {newCount} {T.common.elegir.temaTemas(newCount === 1)} · {scanInfo.filesFound} {scanInfo.filesFound === 1 ? T.prepare.prepareView.archivoRevisado : T.prepare.prepareView.archivosRevisados}
                {scanInfo.invalid.length > 0 && T.prepare.prepareView.conProblemas(scanInfo.invalid.length)}
              </span>
            )}
            {scanInfo && !scanInfo.configured && <span style={{ fontSize: 10.5, color: colors.warn }}>{T.prepare.prepareView.faltaElegirLaCarpetaDe}</span>}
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

      </div>

    </div>
  )
}
