// APP SHELL V1 - top-level navigation for the new product frontend.
// Owns navigation, layout, and section switching only. Never touches
// Trainer internals: MixTrainerApp is imported and rendered as it exists in
// mix-trainer/ (visual chrome per the design system; games/CDJ untouched).
// Visual language: design-export-v1 "Visual System.dc.html".
import { trackLabel } from './trackLabel'
import { useEffect, useRef, useState, useCallback } from 'react'
import { noteSection } from './tabCrashLog'
import { Library, Search, Wrench, Gamepad2, Settings as SettingsIcon, PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import LibraryView, { type LibraryMode } from '../library/LibraryView'
import type { PlaylistSelection } from '../library/libraryPlaylists'
import type { StatusFilter } from '../library/playlistView'
import DiscoverView from '../discover/DiscoverView'
import PrepareView from '../prepare/PrepareView'
import SettingsView from '../settings/SettingsView'
import MixTrainerApp from '../mix-trainer/MixTrainerApp'
import { useReviewState, useDudasState } from '../prepare/reviewState'
import { prefetchRecommendations } from '../discover/recommendationsCache'
import { colors, pageStyle, FONT_UI, transitionOf } from './theme'
import AnalysisRunsBar, { type QueueStatus } from './AnalysisRunsBar'
import SendToRekordboxBar from './SendToRekordboxBar'
import ImportNoticesBar from './ImportNoticesBar'
import { addImportErrorNotice } from './importNoticesStore'
import { apiTry } from '../api/client'
import { QueueAddSchema } from '../api/phaSchemas'
import SectionErrorBoundary from './SectionErrorBoundary'
import { setScreenCovered } from './coveredScreen'
import { recallOpenTrack, rememberOpenTrack } from './openTrackMemory'
import { T } from '../texts'

const SECTION_LABEL: Record<string, string> = { library: T.app.appShell.biblioteca, discover: T.app.appShell.descubrir, prepare: T.app.appShell.preparar, trainer: T.app.appShell.entrenamiento, settings: T.app.appShell.ajustes }

type Section = 'library' | 'discover' | 'prepare' | 'trainer' | 'settings'

// Settings is not part of the main nav: per the design it is reached from the
// gear at the bottom of the sidebar.
const NAV_ITEMS: Array<{ id: Section; label: string; icon: typeof Library }> = [
  { id: 'library', label: T.app.appShell.biblioteca, icon: Library },
  { id: 'discover', label: T.app.appShell.descubrir, icon: Search },
  { id: 'prepare', label: T.app.appShell.preparar, icon: Wrench },
  { id: 'trainer', label: T.app.appShell.entrenamiento, icon: Gamepad2 },
]

const SIDEBAR_WIDTH = 216
const SIDEBAR_WIDTH_COLLAPSED = 72

function NavButton({
  label,
  icon: Icon,
  active,
  collapsed,
  muted,
  onClick,
}: {
  label: string
  icon: typeof Library
  active?: boolean
  collapsed: boolean
  muted?: boolean
  onClick: () => void
}) {
  const [hover, setHover] = useState(false)
  return (
    <button
      onClick={onClick}
      title={collapsed ? label : undefined}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 10,
        height: 40,
        padding: '0 10px',
        borderRadius: 8,
        border: 'none',
        cursor: 'pointer',
        textAlign: 'left',
        fontFamily: FONT_UI,
        background: active ? colors.selected : hover ? colors.hover : 'transparent',
        color: active ? colors.text : muted ? colors.textFaint : colors.textDim,
        fontSize: muted ? 12 : 13,
        fontWeight: muted ? 600 : 700,
        whiteSpace: 'nowrap',
        transition: transitionOf('background', 'color'),
      }}
    >
      <Icon size={16} strokeWidth={2} color={active ? colors.text : colors.textFaint} style={{ flex: 'none' }} />
      {!collapsed && label}
    </button>
  )
}

export default function AppShell() {
  // a reload or a crashed tab comes back to the track that was open (openTrackMemory.ts)
  const [reopen] = useState(recallOpenTrack)
  const initial = (new URLSearchParams(window.location.search).get('section') as Section) || (reopen ? 'prepare' : 'library')
  const [section, setSection] = useState<Section>(initial)
  // the screen that is mounted: Ajustes covers it instead of replacing it (coveredScreen.ts)
  const [behind, setBehind] = useState<Section | null>(initial === 'settings' ? null : initial)
  const screen = section === 'settings' ? behind : section
  const covered = section === 'settings'
  useEffect(() => { setScreenCovered(covered) }, [covered])
  useEffect(() => { noteSection(section) }, [section])
  const [collapsed, setCollapsed] = useState(false)
  // Active Mix Trainer game: full-bleed, no sidebar (design 09).
  const [inTrainerSession, setInTrainerSession] = useState(false)
  // Lives here (never unmounts) instead of inside PrepareView, so leaving Prepare and coming back doesn't lose the
  // already-loaded review/vocal data and re-pay their cost (both spawn Python and read the whole library, "takes
  // seconds" per existing comments in ReviewSection.tsx/VocalSection.tsx/vocalLogic.ts) - the same switch-based
  // navigation below (no router) fully unmounts PrepareView on every section change, same as any other section.
  // Library also reads `review` now, sharing the same data instead of a separate fetch. Deliberately NOT the
  // display:none keep-alive pattern removed from Mix Trainer above (that caused a real canvas-measured-while-
  // hidden bug) - PrepareView still fully unmounts/remounts, only the data itself survives, one level up.
  const review = useReviewState(reopen)
  useEffect(() => { rememberOpenTrack(screen === 'prepare' ? review.selectedKey : null) }, [screen, review.selectedKey])
  // 2026-10-14 (Library row-click redesign, bug found in this round's own Edge verification): lifted here for the
  // same reason `review`/`vocal` are - LibraryView fully unmounts/remounts on every section switch, so its own
  // local useState for these reset to everything/"" every time the user opened a track in Prepare and came back. Only
  // the filter/search survive the round trip; everything else in LibraryView (selectMode, the send-to-Rekordbox
  // dialog, etc.) stays local and disposable on purpose.
  const [playlist, setPlaylist] = useState<PlaylistSelection>(null)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>(null)
  const [libraryQuery, setLibraryQuery] = useState('')
  const [libraryMode, setLibraryMode] = useState<LibraryMode>('playlist')
  // 2026-11-13 (contrato único): "Preguntas" de Melodía/Ritmo (H/V/R) retirado - el backend ya rechaza
  // esos dos kinds con un error claro (ver cmd_question_list) en vez de devolver una forma equivocada en
  // silencio, así que el frontend tampoco los pide más. "Dudas" ahora es compás/frase/voz/conflictos de
  // cues, mezclados por tiempo real - ver useDudasState() en ReviewSection.tsx.
  const dudas = useDudasState(() => { void review.refresh() }, review.holdList) // an answer / grid fix recalculates a track: the list follows by itself
  // Discover's "Recommended for you" starts loading the moment the app opens, not when the user first clicks
  // Discover (DiscoverView.tsx fully unmounts/remounts on every section change same as everything else here - see
  // the comment above). recommendationsCache.ts caches the result at module scope, so DiscoverView's own mount
  // just reads (or joins) this same request instead of firing a second one.
  useEffect(() => {
    prefetchRecommendations()
  }, [])
  // 2026-10-07: ANALYZE progress now lives server-side (the shared analysis queue, see analysisQueueWorker.ts) -
  // AnalysisRunsBar (mounted below, outside the per-section <main>, stays visible across every section/tab since
  // this component never unmounts) polls that queue directly, so a page refresh never loses track of anything;
  // nothing needs to be "resumed" from this component anymore.

  // Discover's import feedback (2026-10-07): lives here, not inside DiscoverView, because the notice (and the
  // Library refresh it triggers) must survive switching away from Discover - same reasoning as `review` itself
  // being lifted to this level (see the long comment above). The import's own request/logic is untouched; this
  // only reacts to its already-existing success/error outcome.
  // 2026-10-14: the shared ANALYZE queue (AnalysisRunsBar, polled every 2s) is the only place that knows when a
  // track finishes analyzing from Finder/"Analizar todos" - unlike Discover's import, that path never went through
  // handleImported below, so vocal/melody/rhythm's own question lists (loaded once at mount, see useVocalState's
  // refresh()) never learned about a track that became ready while the tab was already open ("Deacon Cross" bug:
  // its melody doubt existed server-side the whole time, just never fetched). seenDoneIds tracks ids this tab
  // already reacted to, so a `done` item already refreshed once does not trigger it again on every 2s poll.
  const seenDoneIds = useRef<Set<string>>(new Set())
  function handleQueueChanged(queue: QueueStatus) {
    const newlyDone = queue.items.filter((i) => i.status === 'done' && !seenDoneIds.current.has(i.id))
    if (newlyDone.length === 0) return
    for (const i of newlyDone) seenDoneIds.current.add(i.id)
    void review.refresh()
    void dudas.refresh()
  }

  // 2026-10-14 (Library row-click redesign, point b): opens a specific track straight in Prepare/Review, from a
  // Library row click. Reuses `review.select` (useReviewState's own ReviewState, already the thing
  // ReviewSection.tsx reads as `state.selectedKey` to decide which row's detail panel is open) instead of a new,
  // second "which track is focused" state - PrepareView always mounts fresh on a section switch (fully
  // unmounts/remounts, see the comment above `review`) with its own `prepTab` defaulting to 'review', so this
  // never needs to also force that tab - it's already where a fresh PrepareView lands.
  function goSection(next: typeof section) {
    // Ajustes leaves the screen mounted; only going to another one unmounts Preparar and its open track
    if (next !== 'settings') setBehind(next)
    setSection(next)
  }

  function openTrackInPrepare(key: string) {
    review.select(key)
    setBehind('prepare')
    setSection('prepare')
  }

  // the section on screen now, for an import that finishes after the user has moved on
  const sectionRef = useRef(section)
  sectionRef.current = section

  function handleImported(result: { kind: 'success' | 'error'; artist: string; title: string; message?: string; registryTrackId?: string }) {
    if (result.kind === 'success') {
      // no notice: its row in Discover says «Importado»
      void review.refresh() // background: Library/Prepare pick up the new track without a page reload
      // 2026-10-14 (import-automation, point 2): rating+color are already mandatory before Discover even allows
      // "Importar" (DiscoverView.tsx's own missingClassification gate), so there is nothing left for the user to
      // confirm here - auto-enqueue "Enviar a Rekordbox" straight away, no extra click. Fire-and-forget: the send
      // queue bar (SendToRekordboxBar.tsx) is what actually shows progress/errors, never this call site.
      if (result.registryTrackId) {
        const label = trackLabel(result.artist, result.title)
        void apiTry('/api/tracks/send-queue/add', QueueAddSchema, { method: 'POST', body: { items: [{ registryTrackId: result.registryTrackId, label }] } }) // best-effort - a transient fetch failure here just means the user falls back to the
        // existing manual "Enviar a Rekordbox" button in Library, never a silently lost track
      }
    } else if (sectionRef.current !== 'discover') {
      // on Discover its row says what happened; elsewhere nothing would
      addImportErrorNotice(result.artist, result.title, result.message ?? T.app.appShell.errorDesconocido)
    }
  }

  /** «Marcar secciones» on a release just imported: its track in Preparar, or Preparar itself until it is listed. */
  function markSectionsOf(audioPath: string | undefined) {
    const plain = (p: string) => p.replace(/\\/g, '/').toLowerCase()
    const entry = audioPath ? review.entries.find((e) => e.path && plain(e.path) === plain(audioPath)) : undefined
    if (entry) openTrackInPrepare(entry.key)
    else goSection('prepare')
  }

  // what the status lines cover at the foot of the window, for the bars of the screens to sit above it
  const statusBarsRef = useCallback((el: HTMLDivElement | null) => {
    if (!el) return
    const observer = new ResizeObserver(() => document.documentElement.style.setProperty('--pha-status-h', `${el.offsetHeight}px`))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const sidebarWidth = section === 'trainer' && inTrainerSession ? 0 : collapsed ? SIDEBAR_WIDTH_COLLAPSED : SIDEBAR_WIDTH

  return (
    <div style={{ ...pageStyle, minHeight: '100vh', display: 'flex' }}>
      {!(section === 'trainer' && inTrainerSession) && (
        <nav
          style={{
            width: collapsed ? SIDEBAR_WIDTH_COLLAPSED : SIDEBAR_WIDTH,
            flex: 'none',
            background: colors.bg,
            borderRight: `1px solid ${colors.cardBorder}`,
            padding: '16px 12px',
            display: 'flex',
            flexDirection: 'column',
            boxSizing: 'border-box',
            position: 'sticky',
            top: 0,
            height: '100vh',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '0 8px 20px' }}>
            <div style={{ width: 24, height: 24, borderRadius: 6, background: colors.lime, flex: 'none' }} />
            {!collapsed && <div style={{ fontSize: 13, fontWeight: 800, letterSpacing: '-0.01em', whiteSpace: 'nowrap' }}>{T.app.appShell.pha}</div>}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, flex: 1 }}>
            {NAV_ITEMS.map((item) => (
              <NavButton key={item.id} label={item.label} icon={item.icon} active={section === item.id} collapsed={collapsed} onClick={() => goSection(item.id)} />
            ))}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, borderTop: `1px solid ${colors.divider}`, paddingTop: 8, marginTop: 8 }}>
            <NavButton label={T.app.appShell.contraer} icon={collapsed ? PanelLeftOpen : PanelLeftClose} muted collapsed={collapsed} onClick={() => setCollapsed((c) => !c)} />
            <NavButton label={T.app.appShell.ajustes} icon={SettingsIcon} muted active={section === 'settings'} collapsed={collapsed} onClick={() => goSection('settings')} />
          </div>
        </nav>
      )}

      {/* Mix Trainer is a real conditional mount, same as every other
          section - leaving 'trainer' unmounts MixTrainerApp entirely
          (EXIT SESSION semantics, not hide-and-resume). Returning to
          Trainer always remounts fresh, so MixTrainerApp's own `screen`
          state starts back at 'menu' for free - no extra reset logic
          needed here. This also fixes a real bug: while the tree used to
          stay mounted forever under display:none, an in-progress game's
          CDJWaveform canvas could get measured (via its resize-on-redraw
          effect) while zero-sized/hidden and never recover a correct size
          on return. Its wrapper is intentionally left unconstrained (full
          remaining width) - the two-deck game layouts need it, unlike the
          other sections which share a centered CONTENT_MAX_WIDTH (see
          theme.ts). */}
      <main style={{ flex: 1, minWidth: 0, overflow: 'auto' }}>
        {/* key={screen} forces a fresh mount per switch (each section already fully unmounts/remounts - see the
            comment above), which replays the pha-enter fade-in (motion.css) every time. A plain wrapper div, not
            constrained, so it doesn't fight Trainer's own unconstrained-width requirement. */}
        {screen && <div key={screen} className="pha-enter" inert={covered} style={{ width: '100%', height: '100%' }}>
          <SectionErrorBoundary
            section={SECTION_LABEL[screen] ?? screen}
            getContext={() => ({
              selectedTrackKey: review.selectedKey,
              selectedTrackName: review.entries.find((e) => e.key === review.selectedKey)?.name ?? null,
            })}
          >
          {screen === 'library' && (
            <LibraryView
              review={review}
              dudas={dudas}
              onOpenTrack={openTrackInPrepare}
              onOpenPrepare={() => goSection('prepare')}
              playlist={playlist}
              setPlaylist={setPlaylist}
              statusFilter={statusFilter}
              setStatusFilter={setStatusFilter}
              query={libraryQuery}
              setQuery={setLibraryQuery}
              mode={libraryMode}
              setMode={setLibraryMode}
            />
          )}
          {screen === 'discover' && <DiscoverView onImported={handleImported} onMarkSections={markSectionsOf} />}
          {screen === 'prepare' && <PrepareView review={review} dudas={dudas} />}
          {screen === 'trainer' && <MixTrainerApp onSessionChange={setInTrainerSession} />}
          </SectionErrorBoundary>
        </div>}
      </main>
      {covered && (
        // opaque from the first frame, so only its content fades in; below the status bars (900)
        <div data-settings-layer style={{ position: 'fixed', top: 0, bottom: 0, left: sidebarWidth, right: 0, overflow: 'auto', overscrollBehavior: 'contain', background: colors.bg, zIndex: 890 }}>
          <div className="pha-enter">
            <SectionErrorBoundary section={SECTION_LABEL.settings!} getContext={() => ({ selectedTrackKey: null, selectedTrackName: null })}>
              <SettingsView />
            </SectionErrorBoundary>
          </div>
        </div>
      )}
      {/* Both bars stack in normal flow inside ONE fixed-position wrapper (2026-10-14) - each bar used to be its
          own position:fixed/bottom:0 element, which overlapped instead of stacking the moment both had something
          to show (an import mid-send while an analysis also runs). SendToRekordboxBar first, AnalysisRunsBar last,
          so Analyze keeps sitting at the very bottom edge exactly where it always did when alone. */}
      <div ref={statusBarsRef} className="pha-status-bars" style={{ position: 'fixed', left: sidebarWidth, right: 0, bottom: 0, zIndex: 900, display: 'flex', flexDirection: 'column', transition: transitionOf('left') }}>
        <SendToRekordboxBar sidebarWidth={sidebarWidth} />
        <AnalysisRunsBar sidebarWidth={sidebarWidth} onQueueChanged={handleQueueChanged} />
      </div>
      <ImportNoticesBar sidebarWidth={sidebarWidth} />
    </div>
  )
}
