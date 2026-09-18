// GAME 4: FULL MIX PLANNING - main UI. Implements
// docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md V1: Track A/B -> Pivot A/B ->
// Play -> Close -> Sections (pre/post) -> Matching -> Reveal.
//
// Reuses, unmodified: CDJScreen/CDJOverview/markers (shared), Game 3's
// findNearestHalfQuadraturePosition/computeIdealLaunchFromBeatIndex (via
// fullMixPlanningEngine.ts), Game 2's snapToNearestBeat/classifyClick (same
// re-export chain). No changes to any Game 1/2/3 file, no changes to
// CDJScreen/CDJOverview/markers beyond nothing at all (V1 draws no new
// marker capability - reuses dashed/solid/glow exactly as Game 2/3 do).
//
// SCORING: no global PASS/FAIL (per the spec's resolved hybrid model,
// §11/§14 Q2) - the 'reveal' screen shows TIMING/STRUCTURE/MATCHING
// diagnostics separately, each stage its own correct/incorrect/
// NO_GROUND_TRUTH, never combined into one verdict.
//
// NO TIMER in V1 (per this turn's explicit instruction) - no countdown
// anywhere in this file, unlike Games 1-3.
import { useEffect, useState } from 'react'
import CDJScreen from '../../../dj-ui/CDJScreen'
import type { DeckState } from '../../../dj-ui/mockData'
import type { Marker } from '../../../dj-ui/markers'
import { loadEligibleTracks, loadFullMixTrackData, type FullMixTrackData, type FullMixTrackDef } from './fullMixPlanningData'
import {
  snapPivot,
  snapClose,
  computeIdealLaunch,
  classifyPlayClick,
  classifyPlayTolerance,
  formatPlayError,
  snapToNearestBeat,
  checkStatedQuadratures,
  validateSectionQuadratureInput,
  validateLoopsInput,
  validateLoopLengthInput,
  effectiveQuadratures,
  checkSectionSum,
  checkStructuralConsistency,
  windowGroundTruth,
  compareSections,
  validateMatchLink,
  unmatchedOccurrences,
  unmatchedSectionsForMixSteps,
  halfQuadratureIndexToLabel,
  deriveSectionOccurrences,
  occurrenceKey,
  parseOccurrenceKey,
  describeOccurrenceKeys,
  decomposeMixSteps,
  compareMixSteps,
  type IdealLaunch,
  type OccurrenceOrderRef,
  type MixStepInput,
  type MixStepComparison,
} from './fullMixPlanningEngine'
import type { PivotMatchResult } from '../../shared/pivotMatchTypes'
import type { HalfQuadraturePosition } from '../../../data/halfQuadratureGridData'
import type { Section, MatchLink, Phase, TrackSide, FullMixPlan } from './fullMixPlanningTypes'
import { emptyMixPlan } from './fullMixPlanningTypes'
import { MEMORY_CUE_COLOR_HEX } from './memoryCueColors'

// 'matching' is no longer a separate screen - it is merged into 'sections'
// (per this turn's request: matching controls live inline, without leaving
// the two-CDJ + sections view). 'plan-complete' is the new Memory Test fork
// (docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md §15) between finishing
// Sections+Matching and Reveal. 'mix-map' (§20) is Memory Test's own fully
// abstract decision-chain screen - no CDJ, no waveform - entirely separate
// from the pivot/play/close/sections block, which is planning-only (Memory
// Test never visits any of those four screens). 'guidance' (this revision)
// is the pre-exercise visual-aids setup, shown once after track selection.
// 'pivot' (this revision) replaces the old separate 'pivot-a'/'pivot-b'
// screens - both decks are interactive together, one Confirm commits both.
type Screen = 'menu' | 'guidance' | 'loading' | 'pivot' | 'play' | 'close' | 'sections' | 'plan-complete' | 'mix-map' | 'reveal'

/** Visibility-only difficulty/guidance toggles (this revision). These
 * NEVER affect snaps, scoring, ideal Play, tolerances, PRE/POST sums,
 * Sections, loops, matching, or Ground Truth - the same answer is scored
 * identically regardless of these settings. They only decide whether a
 * marker/hint keeps rendering on screens AFTER the step that produced it
 * (the step's OWN pending-selection marker while actively placing it is
 * never gated - that is the click-to-place interaction itself, not a
 * hint). Centralized here instead of ad-hoc conditions scattered through
 * the marker-building code below. Memory Test is never affected by any of
 * these - it stays 100% abstract regardless (§20.2, unchanged). */
interface Game4GuidanceSettings {
  showPivotMarkers: boolean
  showPlayMarker: boolean
  showCloseMarker: boolean
  showMemoryCues: boolean
  showQuadratureGuides: boolean
}

// Defaults chosen to match this file's PRE-this-revision behavior as
// closely as possible, per the explicit instruction to keep current
// behavior where possible but make it explicit: Pivot/Close markers and
// Memory Cues were already always shown post-confirmation (while not
// reconstructing) - so those default true. Quadrature target/window text
// was already always shown - default true. The Play marker never
// persisted past its own screen before this revision at all (no such
// capability existed) - so its default is false, the literal "no change"
// mapping for a capability that is new this turn.
const DEFAULT_GUIDANCE: Game4GuidanceSettings = {
  showPivotMarkers: true,
  showPlayMarker: false,
  showCloseMarker: true,
  showMemoryCues: true,
  showQuadratureGuides: true,
}

/** One free-text section reference inside a Mix Step's Track A/B side -
 * see MixStepDraft below. `id` is client-local only (React key/removal),
 * never leaves this component. */
interface MixStepSectionRefDraft {
  id: string
  orderText: string
  quadraturesText: string
}

/** A Mix Step's optional loop action (§20.5) - null means "No extension".
 * `sectionOrderText` must match one of the CURRENT `orderText` values on
 * the declared `side` within the SAME step (validated at Finish, never
 * live). */
interface MixStepLoopDraft {
  side: TrackSide
  sectionOrderText: string
  lengthText: string
  countText: string
}

/** §20.3 - one remembered matching decision. UI-only authoring shape,
 * never persisted as such (see decomposeMixSteps, fullMixPlanningEngine.ts,
 * called only once, at Finish). */
interface MixStepDraft {
  id: string
  phase: Phase
  aRefs: MixStepSectionRefDraft[]
  bRefs: MixStepSectionRefDraft[]
  loop: MixStepLoopDraft | null
}

/** MemorySession (§16, corrected this revision): Memory Test evaluates
 * STRUCTURAL memory only (sections/loops/matching) - never timing.
 * `original` is a frozen deep-copy of the FullMixPlan taken the instant
 * "Start Memory Test" is pressed, never mutated again. `reconstruction`
 * starts by COPYING the original's own Pivot A/B, Play, and Close
 * (timing is fixed/reused context, not something the user re-answers),
 * and starts blank only in `sections`/`matches` - the two things actually
 * being tested. See `startMemoryTest` below. */
interface MemorySession {
  original: FullMixPlan
  reconstruction: FullMixPlan
  startedAt: number
}

const PIVOT_COLOR = '#22ff66'
const SELECTION_COLOR = '#ffffff'
const IDEAL_COLOR = '#ff36e0'
const CLOSE_COLOR = '#ff8c1a'

function newId(): string {
  return Math.random().toString(36).slice(2, 10)
}

// data.real is guaranteed non-null (loadFullMixTrackData() already refuses
// to return a track without real Rekordbox ANLZ waveform - see
// fullMixPlanningData.ts's ELIGIBILITY note). No synthetic/mock fallback -
// this matches Game 3's own buildDeck() exactly, which likewise only ever
// receives a real RealTrackWaveform.
function buildDeck(data: FullMixTrackData): DeckState {
  return {
    trackIndex: 0,
    trackName: data.real.meta.title,
    artist: data.real.meta.artist,
    bpm: data.real.meta.bpm,
    key: data.real.meta.key,
    durationSeconds: data.real.meta.durationSeconds,
    currentTime: 0,
    playing: false,
    skin: 'threeBand',
    // Never actually sampled: CDJOverview/CDJWaveform both check `real`
    // first and only fall back to `waveform` when `real` is absent (see
    // CDJOverview.tsx/CDJWaveform.tsx's own `if (real) {...}` branches) -
    // every eligible-for-Game-4 track has `real` set (see ELIGIBILITY),
    // so this conforms to the DeckState.waveform type without ever being
    // read. Not a second waveform pipeline - a type-satisfying stub only.
    waveform: { durationSeconds: data.real.meta.durationSeconds, resolutionPerSecond: 0, sample: () => 0 },
    beatTimes: data.beatGrid.beatTimesSeconds,
    phraseSegments: [],
    real: data.real,
  }
}

/** REAL Memory Cue markers (H/V/R analysis output, analyze_new_library_track_v1.py)
 * - null/empty for tracks that never went through that pipeline (Games
 * 1-3's legacy pool has no such file). Never fabricated: a track with no
 * memory_cue_projection.json simply shows none, not invented ones. */
function buildCueMarkers(data: FullMixTrackData): Marker[] {
  if (!data.memoryCues) return []
  return data.memoryCues.cues.map((cue) => ({
    timeSeconds: cue.startSeconds,
    label: `CUE Q${cue.quadrature}`,
    color: MEMORY_CUE_COLOR_HEX[cue.color] ?? '#888888',
    style: 'dashed',
    glow: 6,
  }))
}

interface Props {
  active?: boolean
}

export default function FullMixPlanningGame({ active: _active = true }: Props) {
  const [screen, setScreen] = useState<Screen>('menu')
  // Eligible = has real Rekordbox ANLZ waveform data (see
  // fullMixPlanningData.ts's ELIGIBILITY note) - checked live on mount, not
  // hardcoded, so a track that gets imported to Rekordbox later becomes
  // selectable automatically.
  const [eligibleTracks, setEligibleTracks] = useState<FullMixTrackDef[] | null>(null)
  const [trackAId, setTrackAId] = useState('')
  const [trackBId, setTrackBId] = useState('')
  const [menuError, setMenuError] = useState<string | null>(null)
  // Guidance/visual-aids setup (this revision) - chosen once, between track
  // selection and the exercise itself. Visibility-only (see
  // Game4GuidanceSettings above) - never touched by Memory Test.
  const [guidance, setGuidance] = useState<Game4GuidanceSettings>(DEFAULT_GUIDANCE)

  useEffect(() => {
    loadEligibleTracks().then((tracks) => {
      setEligibleTracks(tracks)
      if (tracks.length > 0) setTrackAId(tracks[0].id)
      if (tracks.length > 1) setTrackBId(tracks[1].id)
    })
  }, [])

  const [dataA, setDataA] = useState<FullMixTrackData | null>(null)
  const [dataB, setDataB] = useState<FullMixTrackData | null>(null)

  const [plan, setPlan] = useState(() => emptyMixPlan(trackAId, trackBId))
  // Memory Test session (§15/§16) - null until "Start Memory Test" is
  // pressed. `reconstructing` toggles which plan the shared marking/
  // sections screens read from and write to (see activePlan/updatePlan
  // below) - never both at once, never composited.
  const [memory, setMemory] = useState<MemorySession | null>(null)
  const [reconstructing, setReconstructing] = useState(false)
  const activePlan = reconstructing && memory ? memory.reconstruction : plan
  function updatePlan(updater: (p: FullMixPlan) => FullMixPlan) {
    if (reconstructing) {
      setMemory((m) => (m ? { ...m, reconstruction: updater(m.reconstruction) } : m))
    } else {
      setPlan(updater)
    }
  }

  const [pendingPivotA, setPendingPivotA] = useState<HalfQuadraturePosition | null>(null)
  const [pendingPivotB, setPendingPivotB] = useState<HalfQuadraturePosition | null>(null)
  const [pendingClose, setPendingClose] = useState<HalfQuadraturePosition | null>(null)

  const [ideal, setIdeal] = useState<IdealLaunch | null>(null)
  const [playRawClick, setPlayRawClick] = useState<number | null>(null)
  const [playResult, setPlayResult] = useState<PivotMatchResult | null>(null)
  const [statedQ, setStatedQ] = useState('')
  const [statedResult, setStatedResult] = useState<{ correct: boolean; deltaQuadratures: number } | null>(null)

  const [sectionsPhase, setSectionsPhase] = useState<Phase>('pre-pivot')
  // Free-text quadratures input per section, keyed by Section.id - kept
  // separate from plan.sections[].quadratures (which only ever holds a
  // last-known-VALID number) so an in-progress invalid keystroke (e.g.
  // "1.5") never pollutes the sum/scoring, while still being shown back to
  // the user with its own inline error - same "don't coerce, track text
  // separately" discipline as the PLAY -> PIVOT input's own fix.
  const [sectionInputText, setSectionInputText] = useState<Record<string, string>>({})
  // Same free-text-with-its-own-validation pattern as sectionInputText,
  // for the Loops and Loop Length fields.
  const [loopsInputText, setLoopsInputText] = useState<Record<string, string>>({})
  const [loopLengthInputText, setLoopLengthInputText] = useState<Record<string, string>>({})
  // Matching no longer has its own screen/phase toggle - it shares
  // `sectionsPhase` (below), since sections and matching are now the same
  // screen and always show the same phase's data together.
  const [selectedA, setSelectedA] = useState<Set<string>>(new Set())
  const [selectedB, setSelectedB] = useState<Set<string>>(new Set())

  // Memory Test's own Mix Map authoring state (§20, this revision) - a
  // plain ordered list of MixStepDraft, independent of `plan`/
  // `memory.reconstruction` until "Finish Memory Test" decomposes it in
  // one shot (see finishMemoryTest below). Never touched by planning.
  const [mixSteps, setMixSteps] = useState<MixStepDraft[]>([])
  const [mixMapError, setMixMapError] = useState<string | null>(null)

  // Menu's "Start" only validates track selection and moves to the new
  // guidance/visual-aids setup screen - it does not load track data yet
  // (that still happens in startGame, now triggered from guidance's own
  // "Start Game" button).
  function goToGuidanceSetup() {
    if (trackAId === trackBId) {
      setMenuError('Track A and Track B must be different.')
      return
    }
    setMenuError(null)
    setScreen('guidance')
  }

  async function startGame() {
    setScreen('loading')
    const [a, b] = await Promise.all([loadFullMixTrackData(trackAId), loadFullMixTrackData(trackBId)])
    if (!a || !b) {
      setMenuError('One of these tracks is not eligible: it needs a real Rekordbox ANLZ waveform (imported to Rekordbox), plus its half-quadrature/beat grid.')
      setScreen('menu')
      return
    }
    setDataA(a)
    setDataB(b)
    setPlan(emptyMixPlan(trackAId, trackBId))
    setMemory(null)
    setReconstructing(false)
    setScreen('pivot')
  }

  /** §15.2 (corrected this revision): Memory Test evaluates STRUCTURAL
   * memory only. `original` is a frozen deep-copy of the just-completed
   * plan (never mutated again). `reconstruction` starts by COPYING the
   * original's own Pivot A/B, Play, and Close - timing was already
   * decided during planning and is reused as fixed context (it determines
   * the PRE/POST windows and expected quadratures), never re-asked - and
   * starts blank only in `sections`/`matches`, the two things actually
   * being tested. Goes straight to 'sections', skipping
   * pivot-a/pivot-b/play/close entirely - there is nothing to mark there
   * during a Memory Test. */
  function startMemoryTest() {
    const snapshot: FullMixPlan = JSON.parse(JSON.stringify(plan))
    const reconstruction: FullMixPlan = {
      ...emptyMixPlan(trackAId, trackBId),
      pivotAHalfQIndex: snapshot.pivotAHalfQIndex,
      pivotBHalfQIndex: snapshot.pivotBHalfQIndex,
      playClickedTimeSeconds: snapshot.playClickedTimeSeconds,
      statedPlayToPivotQuadratures: snapshot.statedPlayToPivotQuadratures,
      closeHalfQIndexOnB: snapshot.closeHalfQIndexOnB,
    }
    setMemory({ original: snapshot, reconstruction, startedAt: Date.now() })
    setReconstructing(true)
    // Mix Map (§20, this revision) never shows the physical timing window
    // at all (no "target NQ" text, no CDJ, no waveform) - so unlike the
    // prior revision, there is no need to recompute `ideal` here; Pivot/
    // Play/Close stay reused internally only for PLAN VALIDATION and for
    // whatever future timing use, never rendered during Memory Test.
    setMixSteps([])
    setMixMapError(null)
    setScreen('mix-map')
  }

  // §15.4: literally today's existing "Continue to Reveal" - no
  // MemorySession is ever created on this path. Also clears any in-progress
  // `memory` (this revision, §2) - Back navigation now makes it possible to
  // start a Memory Test, go Back to Plan Complete, and choose this path
  // instead; §15.4's own invariant ("no MemorySession is ever created on
  // this path") must hold even then, so an abandoned attempt is discarded
  // here rather than showing a half-finished MEMORY ACCURACY in Reveal.
  function goToFinalValidation() {
    setMemory(null)
    setScreen('reveal')
  }

  // Uses real.meta.durationSeconds - the EXACT same duration value
  // CDJOverview draws the overview against (see its own `const duration =
  // real ? real.meta.durationSeconds : source.durationSeconds`). Using
  // FullMixTrackData.durationSeconds here instead (derived from the
  // half-quadrature grid's last position, which stops at the last
  // COMPLETE 32-beat quadrature and is therefore always <= the real full
  // track duration) was the root cause of the reported click/drag offset:
  // frac (0..1 across the real, full-duration overview) was being
  // multiplied by a shorter duration, under-shooting more and more the
  // further right the click - a scale mismatch, not a constant pixel
  // offset, which is why it got worse toward the end of the track.
  function handlePivotAPointer(frac: number) {
    if (!dataA) return
    setPendingPivotA(snapPivot(dataA.halfQuadratureGrid, frac * dataA.real.meta.durationSeconds))
  }
  function handlePivotBPointer(frac: number) {
    if (!dataB) return
    setPendingPivotB(snapPivot(dataB.halfQuadratureGrid, frac * dataB.real.meta.durationSeconds))
  }
  // §3 (this revision): Pivot A and Pivot B are now marked on ONE screen -
  // both decks are simultaneously interactive (handlePivotAPointer/
  // handlePivotBPointer, both wired below), the user can re-click either
  // side any number of times before confirming, and a SINGLE Confirm
  // commits both at once. Snap math (snapPivot) and the ideal-launch
  // computation are byte-identical to before - only the screen/button
  // structure changed, never NO half-Q math.
  function confirmPivot() {
    if (!pendingPivotA || !pendingPivotB || !dataA) return
    updatePlan((p) => ({ ...p, pivotAHalfQIndex: pendingPivotA.beatIndex / 16, pivotBHalfQIndex: pendingPivotB.beatIndex / 16 }))
    const computed = computeIdealLaunch(pendingPivotA, pendingPivotB, dataA.halfQuadratureGrid)
    setIdeal(computed)
    setScreen('play')
  }

  function handlePlayPointer(frac: number) {
    if (!dataA) return
    setPlayRawClick(frac * dataA.real.meta.durationSeconds)
    setPlayResult(null)
  }
  function submitPlay() {
    if (!dataA || playRawClick == null || !ideal) return
    const result = classifyPlayClick(playRawClick, ideal.position.timeSeconds, dataA.beatGrid, dataA.real.meta.bpm)
    setPlayResult(result)
    updatePlan((p) => ({ ...p, playClickedTimeSeconds: result.snappedBeatTimeSeconds }))
    // Explicit trim-then-parse: an empty/whitespace-only input is
    // "no answer given", never coerced to 0 - `Number('')` is 0, not NaN,
    // so a bare NaN check alone would silently grade an unanswered field
    // as a wrong "0" guess.
    const trimmed = statedQ.trim()
    if (trimmed === '') {
      // No answer given - never evaluated, never shown as correct/incorrect,
      // and clears any stale result from a previous attempt this session.
      setStatedResult(null)
    } else {
      const q = Number(trimmed)
      if (!Number.isNaN(q)) {
        setStatedResult(checkStatedQuadratures(q, ideal.quadraturesToPivot))
        updatePlan((p) => ({ ...p, statedPlayToPivotQuadratures: q }))
      }
    }
  }

  // CORRECTED (conceptual fix): CLOSE A answers "until what point on TRACK B
  // do I keep Track A present in the mix" - so it is selected on Track B's
  // own timeline/grid, not Track A's, even though it still represents A's
  // exit and is still internally called "Close A". Filtered to strictly
  // after Pivot B on Track B's own grid - never Pivot A's index, which
  // belongs to a different track's timeline entirely.
  function handleClosePointer(frac: number) {
    if (!dataB || activePlan.pivotBHalfQIndex == null) return
    setPendingClose(snapClose(dataB.halfQuadratureGrid, frac * dataB.real.meta.durationSeconds, activePlan.pivotBHalfQIndex))
  }
  function confirmClose() {
    if (!pendingClose) return
    updatePlan((p) => ({ ...p, closeHalfQIndexOnB: pendingClose.beatIndex / 16 }))
    setScreen('sections')
  }

  function addSection(track: TrackSide, phase: Phase) {
    const id = newId()
    updatePlan((p) => {
      const order = p.sections.filter((s) => s.track === track && s.phase === phase).length + 1
      const section: Section = { id, track, phase, order, quadratures: 1, loops: 0, loopLengthQuadratures: 0 }
      return { ...p, sections: [...p.sections, section] }
    })
    setSectionInputText((prev) => ({ ...prev, [id]: '1' }))
    setLoopsInputText((prev) => ({ ...prev, [id]: '0' }))
    // Loop Length starts empty, not '0' - it isn't a valid duration on its
    // own (min is 0.5) and is optional/ignored while loops === 0 anyway.
    setLoopLengthInputText((prev) => ({ ...prev, [id]: '' }))
  }
  function removeSection(id: string) {
    updatePlan((p) => ({
      ...p,
      sections: p.sections.filter((s) => s.id !== id),
      matches: p.matches.filter((m) => !m.aOccurrenceKeys.some((k) => parseOccurrenceKey(k).sectionId === id) && !m.bOccurrenceKeys.some((k) => parseOccurrenceKey(k).sectionId === id)),
    }))
    setSectionInputText((prev) => {
      const next = { ...prev }
      delete next[id]
      return next
    })
    setLoopsInputText((prev) => {
      const next = { ...prev }
      delete next[id]
      return next
    })
    setLoopLengthInputText((prev) => {
      const next = { ...prev }
      delete next[id]
      return next
    })
  }
  // Only commits a new quadratures value to plan.sections (the number
  // actually used for sums/scoring) when the typed text validates -
  // otherwise plan.sections keeps its last-known-valid value while the
  // raw (invalid) text still shows back to the user with its own error,
  // per "no considerar ese valor en la suma válida."
  function handleSectionInputChange(id: string, text: string) {
    setSectionInputText((prev) => ({ ...prev, [id]: text }))
    const result = validateSectionQuadratureInput(text)
    if (result.valid && result.parsed != null) {
      updatePlan((p) => ({ ...p, sections: p.sections.map((s) => (s.id === id ? { ...s, quadratures: result.parsed! } : s)) }))
    }
  }
  function handleLoopsInputChange(id: string, text: string) {
    setLoopsInputText((prev) => ({ ...prev, [id]: text }))
    const result = validateLoopsInput(text)
    if (result.valid && result.parsed != null) {
      updatePlan((p) => ({ ...p, sections: p.sections.map((s) => (s.id === id ? { ...s, loops: result.parsed! } : s)) }))
    }
  }
  // Loop Length's valid range depends on this section's own base
  // quadratures (<= base) - validated against the section's CURRENT
  // committed base, not the raw text, so a simultaneous edit of both
  // fields always checks against a real number.
  function handleLoopLengthInputChange(id: string, text: string) {
    setLoopLengthInputText((prev) => ({ ...prev, [id]: text }))
    const section = activePlan.sections.find((s) => s.id === id)
    if (!section) return
    const result = validateLoopLengthInput(text, section.quadratures)
    if (result.valid && result.parsed != null) {
      updatePlan((p) => ({ ...p, sections: p.sections.map((s) => (s.id === id ? { ...s, loopLengthQuadratures: result.parsed! } : s)) }))
    }
  }

  // side/key here are occurrence keys (occurrenceKey(), fullMixPlanningEngine.ts
  // - "<sectionId>:original" or "<sectionId>:loop:N") - matching now
  // selects/links individual temporal occurrences of a Section, not whole
  // Sections, so a specific loop repeat can be matched separately from the
  // section's own original play-through.
  function toggleSelect(side: TrackSide, key: string) {
    const setter = side === 'A' ? setSelectedA : setSelectedB
    setter((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }
  function createMatch() {
    if (selectedA.size === 0 || selectedB.size === 0) return
    // Matching shares sectionsPhase now - sections and matching are the
    // same screen, always looking at the same phase together.
    const link: MatchLink = { id: newId(), phase: sectionsPhase, aOccurrenceKeys: [...selectedA], bOccurrenceKeys: [...selectedB] }
    updatePlan((p) => ({ ...p, matches: [...p.matches, link] }))
    setSelectedA(new Set())
    setSelectedB(new Set())
  }
  function removeMatch(id: string) {
    updatePlan((p) => ({ ...p, matches: p.matches.filter((m) => m.id !== id) }))
  }

  if (screen === 'menu') {
    if (eligibleTracks === null) {
      return <div style={{ padding: 24, color: '#9fb0c4' }}>Checking which tracks are eligible (Rekordbox ANLZ waveform required)…</div>
    }
    if (eligibleTracks.length < 2) {
      return (
        <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui', maxWidth: 640 }}>
          <h2>Full Mix Planning</h2>
          <p style={{ fontSize: 13, color: '#ff5c5c' }}>
            Not enough eligible tracks ({eligibleTracks.length}/2 minimum). A track is eligible for Game 4 only once it has been imported to Rekordbox and has real ANLZ waveform data - no synthetic waveform is used as a substitute.
          </p>
        </div>
      )
    }
    return (
      <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui', maxWidth: 640 }}>
        <h2>Full Mix Planning</h2>
        <p style={{ fontSize: 12, color: '#9fb0c4' }}>
          Track A (outgoing) / Track B (incoming). Different tracks required. Only tracks already imported to Rekordbox (real ANLZ waveform) are eligible.
        </p>
        <div style={{ display: 'flex', gap: 16, marginBottom: 16 }}>
          <label>
            Track A
            <select value={trackAId} onChange={(e) => setTrackAId(e.target.value)} style={{ display: 'block', marginTop: 4 }}>
              {eligibleTracks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Track B
            <select value={trackBId} onChange={(e) => setTrackBId(e.target.value)} style={{ display: 'block', marginTop: 4 }}>
              {eligibleTracks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {menuError && <div style={{ color: '#ff5c5c', marginBottom: 12 }}>{menuError}</div>}
        <button onClick={goToGuidanceSetup} style={{ padding: '10px 18px', background: '#3b7fd9', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer' }}>
          Start
        </button>
      </div>
    )
  }

  // Guidance/visual-aids setup (this revision) - visibility-only toggles,
  // chosen once before the exercise begins. Never affects snaps/scoring/
  // ideal Play/tolerances/PRE-POST sums/Sections/loops/matching/Ground
  // Truth (Game4GuidanceSettings' own docstring), and never applies to
  // Memory Test, which stays 100% abstract regardless (§20.2).
  if (screen === 'guidance') {
    function toggle(key: keyof Game4GuidanceSettings) {
      setGuidance((prev) => ({ ...prev, [key]: !prev[key] }))
    }
    return (
      <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui', maxWidth: 640 }}>
        <h2>GAME 4 SETTINGS</h2>
        <p style={{ fontSize: 12, color: '#9fb0c4' }}>
          Visual aids - these only control what stays visible while you work. The same answer is scored identically whether these are on or off.
        </p>
        <div style={{ fontSize: 13, fontWeight: 700, margin: '16px 0 8px' }}>Visual aids</div>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showPivotMarkers} onChange={() => toggle('showPivotMarkers')} /> Keep Pivot markers visible
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showPlayMarker} onChange={() => toggle('showPlayMarker')} /> Keep Play marker visible
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showCloseMarker} onChange={() => toggle('showCloseMarker')} /> Keep Close marker visible
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showMemoryCues} onChange={() => toggle('showMemoryCues')} /> Show Memory Cues
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showQuadratureGuides} onChange={() => toggle('showQuadratureGuides')} /> Show Quadrature guides
        </label>
        <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
          <button onClick={() => setScreen('menu')} style={{ padding: '9px 16px' }}>
            ← Back
          </button>
          <button onClick={startGame} style={{ padding: '10px 18px', background: '#3b7fd9', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer' }}>
            Start Game
          </button>
        </div>
      </div>
    )
  }

  if (screen === 'loading' || !dataA || !dataB) {
    return <div style={{ padding: 24, color: '#9fb0c4' }}>Loading tracks…</div>
  }

  const deckA = buildDeck(dataA)
  const deckB = buildDeck(dataB)

  // Pivot / Play / Close / Sections all share ONE two-CDJ layout (Track A
  // left, Track B right, both always visible) - same pattern Game 3 uses
  // across its own phases. Only the title/instruction, which deck accepts
  // pointer input, the markers, and the controls below/beside change per
  // phase - the two-CDJ row itself never changes between these four steps.
  // 'pivot-a'/'pivot-b' merged into a single 'pivot' screen this revision
  // (§3) - both decks are interactive together on it.
  if (screen === 'pivot' || screen === 'play' || screen === 'close' || screen === 'sections') {
    // Computed as soon as Pivot A/B exist (non-null-asserted only where
    // actually rendered - during pivot/play these evaluate to NaN/garbage
    // but are simply never displayed until 'sections' onward).
    // Reads activePlan (not plan), scoped to THIS block only, so a Memory
    // Test reconstruction pass shows targets/markers derived from the
    // RECONSTRUCTION's own pivot/close, never the original plan's - Reveal
    // (below, after this whole block returns) recomputes its own
    // plan-only equivalents from `plan` directly, entirely independent of
    // these.
    const pivotB = activePlan.pivotBHalfQIndex!
    const closeOnB = activePlan.closeHalfQIndexOnB!
    const preQuadratures = ideal?.quadraturesToPivot ?? 0
    // Post-pivot duration is measured entirely on Track B's own timeline
    // (Pivot B -> Close, both indices from B's grid) - Close lives on Track
    // B (see handleClosePointer), so it is never mixed with Track A's pivot
    // index here. Mirrors the pre-pivot window's pattern with the "measured"
    // and "derived" tracks swapped: pre-pivot measures on A and derives B's
    // window; post-pivot measures on B and derives A's window (below).
    const postQuadratures = (closeOnB - pivotB) / 2

    // §15.3 (Memory Test): a reconstruction pass only ever reaches
    // 'sections' (Pivot/Play/Close are reused fixed context, never
    // re-marked - see startMemoryTest). During Memory Test, BOTH decks
    // show ONLY the real waveform - no Memory Cues, no Pivot/Play/Close
    // markers, regardless of the guidance settings below (§20.2 - Memory
    // Test is never affected by Game4GuidanceSettings).
    //
    // Guidance settings (this revision, §4): outside Memory Test, each
    // marker category's PERSISTENCE past its own marking screen is gated
    // by its own toggle - never the pending/just-placed selection marker
    // on the screen where it's actually being placed (that's the
    // click-to-place interaction itself, not a hint).
    const markersA: Marker[] = reconstructing || !guidance.showMemoryCues ? [] : [...buildCueMarkers(dataA)]
    const markersB: Marker[] = reconstructing || !guidance.showMemoryCues ? [] : [...buildCueMarkers(dataB)]

    if (screen === 'pivot') {
      // No Q-number label during selection itself - the position is kept
      // internally (activePlan.pivotAHalfQIndex) for scoring, never surfaced.
      if (pendingPivotA) markersA.push({ timeSeconds: pendingPivotA.timeSeconds, label: 'PIVOT A', color: SELECTION_COLOR, style: 'solid' })
      if (pendingPivotB) markersB.push({ timeSeconds: pendingPivotB.timeSeconds, label: 'PIVOT B', color: SELECTION_COLOR, style: 'solid' })
    } else {
      if (!reconstructing && guidance.showPivotMarkers && activePlan.pivotAHalfQIndex != null) {
        markersA.push({ timeSeconds: dataA.halfQuadratureGrid.positions[activePlan.pivotAHalfQIndex]?.timeSeconds ?? 0, label: 'PIVOT A', color: PIVOT_COLOR, style: 'dashed' })
      }
      if (!reconstructing && guidance.showPivotMarkers && activePlan.pivotBHalfQIndex != null) {
        markersB.push({ timeSeconds: dataB.halfQuadratureGrid.positions[activePlan.pivotBHalfQIndex]?.timeSeconds ?? 0, label: 'PIVOT B', color: PIVOT_COLOR, style: 'dashed' })
      }
    }

    if (screen === 'play') {
      // IDEAL PLAY is the correct-answer marker (computed FROM Pivot B's
      // structural offset, but a genuinely distinct position on Track A's
      // own grid - not Pivot B's raw position). Per Game 2/3's own
      // convention, the correct-answer marker only appears AFTER the user
      // submits (ENVIAR / playResult set), never before, REGARDLESS of the
      // showPlayMarker toggle - showing it pre-submit would give away the
      // answer before the user attempts their own guess.
      if (playResult && ideal) markersA.push({ timeSeconds: ideal.position.timeSeconds, label: 'IDEAL PLAY', color: IDEAL_COLOR, style: 'solid', glow: 10 })
      if (playRawClick != null) markersA.push({ timeSeconds: snapToNearestBeat(dataA.beatGrid, playRawClick), label: 'YOUR PLAY', color: SELECTION_COLOR, style: 'solid' })
    } else if ((screen === 'close' || screen === 'sections') && !reconstructing && guidance.showPlayMarker && activePlan.playClickedTimeSeconds != null) {
      // Persisting the user's OWN confirmed Play click (never the Ideal
      // Play answer) onto later screens is a NEW capability this revision
      // - before, Play never persisted past its own screen at all
      // (matching DEFAULT_GUIDANCE.showPlayMarker's default of false).
      markersA.push({ timeSeconds: activePlan.playClickedTimeSeconds, label: 'PLAY', color: SELECTION_COLOR, style: 'dashed' })
    }

    // CORRECTED: Close A is selected on TRACK B (see handleClosePointer's
    // own comment) - its marker belongs on markersB, never markersA. Shown
    // as the pending (unconfirmed) selection while on 'close' itself, and
    // as the confirmed dashed marker on every later screen ('sections'),
    // same carry-forward pattern Pivot A/B already use.
    if (screen === 'close') {
      if (pendingClose) markersB.push({ timeSeconds: pendingClose.timeSeconds, label: 'CLOSE A', color: CLOSE_COLOR, style: 'solid' })
    } else if (!reconstructing && guidance.showCloseMarker && activePlan.closeHalfQIndexOnB != null) {
      markersB.push({ timeSeconds: dataB.halfQuadratureGrid.positions[activePlan.closeHalfQIndexOnB]?.timeSeconds ?? 0, label: 'CLOSE A', color: CLOSE_COLOR, style: 'dashed' })
    }

    const titleBase =
      screen === 'pivot'
        ? 'Mark Pivot'
        : screen === 'play'
          ? 'Mark Play - when to press play for Track B'
          : screen === 'close'
            ? 'Mark Close A (on Track B)'
            : 'Sections'
    const title = reconstructing ? 'MEMORY TEST — Memory Recall' : titleBase
    const instructionBase =
      screen === 'pivot'
        ? "Click each track's highlighted overview to place Pivot A and Pivot B - snaps to the nearest half-quadrature (0.5Q) position on each. Re-click either side as many times as you like before confirming. No PSSI, freely chosen."
        : screen === 'play'
          ? "Click Track A's overview - snaps to the real beat grid."
          : screen === 'close'
            ? "Click Track B's overview, after Pivot B - snaps to the half-quadrature grid. Close A represents how long Track A stays present, measured on Track B's timeline."
            : 'Describe each track\'s structure in the shared PRE-PIVOT / POST-PIVOT window - durations only, never a start/end timestamp.'
    // Reconstructing only ever reaches 'sections' (pivot-a/pivot-b/play/close
    // are skipped entirely - timing is reused internally, not re-asked and
    // not drawn). Both decks show ONLY the real waveform - no Pivot/Play/
    // Close markers, no Memory Cues, no original sections/loops/matching.
    const instruction = reconstructing
      ? 'Try to recall how you built this mix, without any hints - no markers, no cues, no expected values, no correct/incorrect feedback while you work. Everything is compared only once you finish.'
      : instructionBase

    const pointerA = screen === 'pivot' ? handlePivotAPointer : screen === 'play' ? handlePlayPointer : undefined
    const pointerB = screen === 'pivot' ? handlePivotBPointer : screen === 'close' ? handleClosePointer : undefined

    // Renders one track's section column (list of cards with Quadratures +
    // Loops + derived Effective, Add Section, sum readout) - used under
    // both CDJs while screen === 'sections', so the CDJ row and each
    // track's own sections stay visually paired instead of splitting into
    // separate screens. Matching selection lives entirely in the separate
    // Matching sub-area below (renderOccurrenceChecklist) - editing a
    // section's own duration/loop fields and selecting it for matching are
    // different actions now that matching happens at OCCURRENCE
    // granularity (a section with loops has more than one matchable slice
    // - see fullMixPlanningEngine.ts's deriveSectionOccurrences), so a
    // single whole-section checkbox on this edit card no longer makes sense.
    function renderSectionsColumn(track: TrackSide, data: FullMixTrackData) {
      const list = activePlan.sections.filter((s) => s.track === track && s.phase === sectionsPhase)
      const target = sectionsPhase === 'pre-pivot' ? preQuadratures : postQuadratures
      const sum = checkSectionSum(activePlan.sections, sectionsPhase, track, target)
      return (
        <div style={{ marginTop: 10 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#9fb0c4', textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>
            TRACK {track} sections — {data.def.name}
          </div>
          {list.map((s) => {
            const qText = sectionInputText[s.id] ?? String(s.quadratures)
            const qValidation = validateSectionQuadratureInput(qText)
            const loopsText = loopsInputText[s.id] ?? String(s.loops)
            const loopsValidation = validateLoopsInput(loopsText)
            const hasLoops = loopsValidation.valid && (loopsValidation.parsed ?? 0) > 0
            const loopLengthText = loopLengthInputText[s.id] ?? (s.loopLengthQuadratures > 0 ? String(s.loopLengthQuadratures) : '')
            const loopLengthValidation = hasLoops && qValidation.valid
              ? validateLoopLengthInput(loopLengthText, qValidation.parsed ?? s.quadratures)
              : null
            const bothValid = qValidation.valid && loopsValidation.valid && (!hasLoops || (loopLengthValidation?.valid ?? false))
            return (
              <div key={s.id} style={{ background: '#1c1e22', border: `1px solid ${bothValid ? '#2a2d33' : '#ff5c5c'}`, borderRadius: 4, padding: 10, marginBottom: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                  <div style={{ fontSize: 12.5 }}>SECTION {s.order}</div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <label style={{ fontSize: 12 }}>
                    Quadratures:
                    <input type="text" inputMode="decimal" value={qText} onChange={(e) => handleSectionInputChange(s.id, e.target.value)} style={{ width: 50, marginLeft: 6 }} />
                  </label>
                  <label style={{ fontSize: 12 }}>
                    Loop count:
                    <input type="text" inputMode="numeric" value={loopsText} onChange={(e) => handleLoopsInputChange(s.id, e.target.value)} style={{ width: 40, marginLeft: 6 }} />
                  </label>
                  {hasLoops && (
                    <label style={{ fontSize: 12 }}>
                      Loop length:
                      <input type="text" inputMode="decimal" value={loopLengthText} onChange={(e) => handleLoopLengthInputChange(s.id, e.target.value)} style={{ width: 50, marginLeft: 6 }} />
                    </label>
                  )}
                  <button onClick={() => removeSection(s.id)}>Remove Section</button>
                </div>
                <div style={{ fontSize: 11, color: '#9fb0c4', marginTop: 4 }}>Effective: {bothValid ? effectiveQuadratures(s) : '—'}Q</div>
                {!qValidation.valid && (
                  <div style={{ fontSize: 10.5, color: '#ff5c5c', marginTop: 2 }}>
                    Quadratures {qValidation.error === 'empty' ? 'required' : qValidation.error === 'not_a_number' ? 'not a number' : 'must be 0.5 or a whole number ≥ 1 (e.g. 1.5/2.5 not allowed)'}
                  </div>
                )}
                {!loopsValidation.valid && (
                  <div style={{ fontSize: 10.5, color: '#ff5c5c', marginTop: 2 }}>
                    Loop count {loopsValidation.error === 'empty' ? 'required' : loopsValidation.error === 'not_a_number' ? 'not a number' : 'must be a whole number ≥ 0'}
                  </div>
                )}
                {hasLoops && loopLengthValidation && !loopLengthValidation.valid && (
                  <div style={{ fontSize: 10.5, color: '#ff5c5c', marginTop: 2 }}>
                    Loop length {loopLengthValidation.error === 'empty' ? 'required when loop count > 0' : loopLengthValidation.error === 'not_a_number' ? 'not a number' : loopLengthValidation.error === 'exceeds_base' ? 'must be ≤ base quadratures' : 'must be 0.5 or a whole number ≥ 1'}
                  </div>
                )}
              </div>
            )
          })}
          <button onClick={() => addSection(track, sectionsPhase)}>Add Section</button>
          {/* The physical window is reference only - it never drives a
              correct/incorrect verdict here. A track's effective total is
              legitimately allowed to exceed the physical window; that is
              what loops are for. Cross-track structural consistency
              (effective A vs effective B) is shown once, below both
              columns - see the shared block right after this CDJ row.
              §4 (this revision): the physical window NUMBER is a
              "quadrature guide" (it's the exact expected sum) - gated by
              showQuadratureGuides. The user's own entered total is never
              gated (it's just their own input echoed back, not track
              structure). */}
          <div style={{ marginTop: 10, fontSize: 12, color: '#9fb0c4' }}>
            {guidance.showQuadratureGuides && <>physical window (reference): {sum.expectedQuadratures}Q · </>}
            effective total: {sum.enteredQuadratures}Q
          </div>
        </div>
      )
    }

    // Used by planning's own Matching sub-area (below) - lists each
    // section's OCCURRENCES (Original, plus one row per loop repeat -
    // deriveSectionOccurrences, fullMixPlanningEngine.ts) as individually
    // selectable checkboxes, so a match can connect one specific loop
    // repeat to a section on the other track, not just "this whole
    // Section" as one undifferentiated block. Purely a selection list - no
    // consistency/correctness styling here, that only ever appears in the
    // links list below it. Memory Test no longer uses this at all (§20,
    // this revision) - its own Mix Map screen (screen === 'mix-map',
    // below) authors matches through Mix Step cards instead.
    function renderOccurrenceChecklist(track: TrackSide, phase: Phase) {
      const list = activePlan.sections.filter((s) => s.track === track && s.phase === phase).sort((a, b) => a.order - b.order)
      const selected = track === 'A' ? selectedA : selectedB
      return (
        <div>
          <div style={{ fontSize: 11, color: '#9fb0c4', marginBottom: 4 }}>TRACK {track}</div>
          {list.map((s) => (
            <div key={s.id} style={{ marginBottom: 6 }}>
              <div style={{ fontSize: 12, fontWeight: 700 }}>SECTION {s.order}</div>
              {deriveSectionOccurrences(s).map((occ) => {
                const key = occurrenceKey(occ)
                const label = occ.occurrenceType === 'loop' ? `Loop ${occ.loopIndex}` : 'Original'
                return (
                  <label key={key} style={{ display: 'block', fontSize: 12.5, marginLeft: 10 }}>
                    <input type="checkbox" checked={selected.has(key)} onChange={() => toggleSelect(track, key)} /> {label} — {occ.quadratures}Q
                  </label>
                )
              })}
            </div>
          ))}
        </div>
      )
    }

    return (
      <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui' }}>
        <h3>{title}</h3>
        <p style={{ fontSize: 12, color: '#9fb0c4' }}>{instruction}</p>

        {screen === 'sections' && !reconstructing && (
          <div style={{ display: 'flex', gap: 10, marginBottom: 14 }}>
            <button onClick={() => setSectionsPhase('pre-pivot')} style={{ fontWeight: sectionsPhase === 'pre-pivot' ? 700 : 400 }}>
              PRE-PIVOT{guidance.showQuadratureGuides ? ` (target ${preQuadratures}Q)` : ''}
            </button>
            <button onClick={() => setSectionsPhase('post-pivot')} style={{ fontWeight: sectionsPhase === 'post-pivot' ? 700 : 400 }}>
              POST-PIVOT{guidance.showQuadratureGuides ? ` (target ${postQuadratures}Q)` : ''}
            </button>
          </div>
        )}

        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 480px' }}>
            <CDJScreen deck={deckA} mode="threeBand" isMaster minimal markers={markersA} onOverviewPointer={pointerA ? (f, phase) => (phase === 'down' || phase === 'move') && pointerA(f) : undefined} />
            {screen === 'sections' && !reconstructing && renderSectionsColumn('A', dataA)}
          </div>
          <div style={{ flex: '1 1 480px' }}>
            <CDJScreen deck={deckB} mode="threeBand" isMaster={false} minimal markers={markersB} onOverviewPointer={pointerB ? (f, phase) => (phase === 'down' || phase === 'move') && pointerB(f) : undefined} />
            {screen === 'sections' && !reconstructing && renderSectionsColumn('B', dataB)}
          </div>
        </div>

        {screen === 'sections' && !reconstructing && (
          <>
            {(() => {
              const anyInvalid = activePlan.sections.some((s) => {
                const qValidation = validateSectionQuadratureInput(sectionInputText[s.id] ?? String(s.quadratures))
                const loopsValidation = validateLoopsInput(loopsInputText[s.id] ?? String(s.loops))
                if (!qValidation.valid || !loopsValidation.valid) return true
                if ((loopsValidation.parsed ?? 0) > 0) {
                  const loopLengthText = loopLengthInputText[s.id] ?? (s.loopLengthQuadratures > 0 ? String(s.loopLengthQuadratures) : '')
                  if (!validateLoopLengthInput(loopLengthText, qValidation.parsed ?? s.quadratures).valid) return true
                }
                return false
              })
              // §1 (this revision): can't reach PLAN COMPLETE while a whole
              // phase/track is unanswered - minimum bar is "at least one
              // valid Section per (phase, track)," never Ground Truth,
              // never loops, never a perfect/complete matching (those stay
              // exactly as optional/diagnostic as before). This is a
              // presence check, never a correctness check - an incomplete
              // phase is reported as "not yet answered," never "wrong."
              const missingPhases = (['pre-pivot', 'post-pivot'] as Phase[]).filter(
                (phase) => !(['A', 'B'] as TrackSide[]).every((track) => activePlan.sections.some((s) => s.phase === phase && s.track === track)),
              )
              const links = activePlan.matches.filter((m) => m.phase === sectionsPhase)
              const structural = checkStructuralConsistency(activePlan.sections, sectionsPhase)
              return (
                <>
                  {/* Corrected this revision: STRUCTURE consistency compares
                      Track A's and Track B's EFFECTIVE (loops-included)
                      totals against EACH OTHER, not either one against the
                      physical window - a track can legitimately loop a
                      section specifically to stretch out to match the
                      other track's structure. */}
                  <div style={{ marginTop: 20, paddingTop: 16, borderTop: '1px solid #2a2d33', fontSize: 12.5 }}>
                    <div>
                      Track A effective: {structural.aEffectiveQuadratures}Q · Track B effective: {structural.bEffectiveQuadratures}Q —{' '}
                      <strong style={{ color: structural.consistent ? '#4ee08a' : '#ff5c5c' }}>
                        {structural.consistent ? 'CONSISTENT' : `MISMATCH ${Math.abs(structural.deltaQuadratures)}Q`}
                      </strong>
                    </div>
                  </div>

                  <div style={{ marginTop: 20, paddingTop: 16, borderTop: '1px solid #2a2d33' }}>
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#9fb0c4', textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>
                      Matching ({sectionsPhase}) — select one or more occurrences on each side (a section's Original and each Loop repeat are selectable separately), then Create Match
                    </div>
                    <div style={{ display: 'flex', gap: 30, marginBottom: 10 }}>
                      {renderOccurrenceChecklist('A', sectionsPhase)}
                      {renderOccurrenceChecklist('B', sectionsPhase)}
                    </div>
                    <button onClick={createMatch} disabled={selectedA.size === 0 || selectedB.size === 0}>
                      Create Match
                    </button>
                    <div style={{ marginTop: 10 }}>
                      {links.map((link) => {
                        const v = validateMatchLink(link, activePlan.sections)
                        return (
                          <div key={link.id} style={{ fontSize: 12.5, marginBottom: 6, color: v.consistent ? '#4ee08a' : '#ff5c5c' }}>
                            A {describeOccurrenceKeys(link.aOccurrenceKeys, activePlan.sections)} ({v.aQuadratures}Q) ↔ B {describeOccurrenceKeys(link.bOccurrenceKeys, activePlan.sections)} ({v.bQuadratures}Q) —{' '}
                            {v.consistent ? 'consistent' : `mismatch ${v.deltaQuadratures}Q`}
                            <button onClick={() => removeMatch(link.id)} style={{ marginLeft: 10 }}>
                              Remove
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  </div>

                  <div style={{ marginTop: 18 }}>
                    {anyInvalid && <div style={{ fontSize: 11.5, color: '#ff5c5c', marginBottom: 8 }}>Fix the invalid quadratures/loops value(s) above before continuing.</div>}
                    {missingPhases.map((phase) => (
                      <div key={phase} style={{ fontSize: 11.5, color: '#ff5c5c', marginBottom: 8 }}>
                        Complete {phase === 'pre-pivot' ? 'PRE-PIVOT' : 'POST-PIVOT'} before continuing.
                      </div>
                    ))}
                    <button onClick={() => setScreen('close')} style={{ padding: '9px 16px', marginRight: 10 }}>
                      ← Back
                    </button>
                    <button onClick={() => setScreen('plan-complete')} disabled={anyInvalid || missingPhases.length > 0} style={{ padding: '9px 16px' }}>
                      Continue
                    </button>
                  </div>
                </>
              )
            })()}
          </>
        )}

        {/* §2 (this revision): Back navigation. Only ever changes `screen` -
            never resets pivots/play/close/sections/loops/matches/memory
            draft. All that data already lives in `plan`/`activePlan`/
            `mixSteps`, untouched by a screen change alone. */}
        {screen === 'pivot' && (
          <button onClick={confirmPivot} disabled={!pendingPivotA || !pendingPivotB} style={{ marginTop: 14, padding: '9px 16px' }}>
            Confirm Pivot
          </button>
        )}
        {screen === 'play' && (
          <>
            <div style={{ marginTop: 12, display: 'flex', gap: 10, alignItems: 'center' }}>
              <button onClick={() => setScreen('pivot')}>← Back</button>
              <label>
                PLAY → PIVOT =
                <input type="number" step={0.5} value={statedQ} onChange={(e) => setStatedQ(e.target.value)} style={{ width: 70, marginLeft: 6 }} /> quadratures
              </label>
              <button onClick={submitPlay} disabled={playRawClick == null || statedQ.trim() === ''}>
                ENVIAR
              </button>
            </div>
            {playResult && (
              <div style={{ marginTop: 10, fontSize: 13 }}>
                Play point: <strong>{classifyPlayTolerance(playResult.errorBeats)}</strong>
                <br />
                Error: {formatPlayError(playResult.errorBeats)}
                {statedResult && (
                  <div>
                    Stated quadratures: <strong>{statedResult.correct ? 'correct' : 'incorrect'}</strong> (delta {statedResult.deltaQuadratures}Q, ideal {ideal?.quadraturesToPivot}Q)
                  </div>
                )}
                <button onClick={() => setScreen('close')} style={{ marginTop: 10, display: 'block' }}>
                  Continue to Close
                </button>
              </div>
            )}
          </>
        )}
        {screen === 'close' && (
          <div style={{ marginTop: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
            <button onClick={() => setScreen('play')}>← Back</button>
            <button onClick={confirmClose} disabled={!pendingClose} style={{ padding: '9px 16px' }}>
              Confirm Close A{guidance.showQuadratureGuides && pendingClose ? ` (${halfQuadratureIndexToLabel(pendingClose.beatIndex / 16)})` : ''}
            </button>
          </div>
        )}
      </div>
    )
  }

  // §15.1: the fork between finishing Sections+Matching and Reveal. Minimal
  // screen, no data entry - just the two choices. "Go to Final Validation"
  // is byte-identical to the old direct "Continue to Reveal" behavior; no
  // MemorySession is created unless "Start Memory Test" is chosen.
  if (screen === 'plan-complete') {
    return (
      <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui', maxWidth: 640 }}>
        <h2>Plan Complete</h2>
        <p style={{ fontSize: 12, color: '#9fb0c4' }}>
          Optional: reconstruct your plan from memory (blind - no markers or values shown) before seeing the Reveal, or skip straight to it.
        </p>
        <div style={{ display: 'flex', gap: 12, marginTop: 16 }}>
          <button onClick={() => setScreen('sections')} style={{ padding: '10px 18px' }}>
            ← Back
          </button>
          {/* §2 (this revision): if a Memory Test draft already exists
              (the user went Mix Map -> Back -> here), resume it in place
              rather than restarting - startMemoryTest() would otherwise
              wipe `mixSteps` and re-snapshot `plan` into a fresh
              `memory.original`, discarding the in-progress draft. */}
          <button onClick={() => (memory ? setScreen('mix-map') : startMemoryTest())} style={{ padding: '10px 18px' }}>
            {memory ? 'Resume Memory Test' : 'Start Memory Test'}
          </button>
          <button onClick={goToFinalValidation} style={{ padding: '10px 18px' }}>
            Go to Final Validation
          </button>
        </div>
      </div>
    )
  }

  // §20 (this revision) - Memory Test's own fully abstract MIX MAP screen.
  // No CDJ, no waveform, no markers, no cues, no Pivot/Play/Close, no
  // Ground Truth, no physical timing target, no original answer, no
  // correctness feedback of any kind - just the decision chain the user is
  // building. Handlers below only ever touch `mixSteps` (local authoring
  // state); nothing is written into `memory.reconstruction` until
  // `finishMemoryTest` decomposes the whole chain in one shot.
  if (screen === 'mix-map') {
    function addMixStep(phase: Phase) {
      setMixMapError(null)
      setMixSteps((prev) => [
        ...prev,
        {
          id: newId(),
          phase,
          aRefs: [{ id: newId(), orderText: '', quadraturesText: '' }],
          bRefs: [{ id: newId(), orderText: '', quadraturesText: '' }],
          loop: null,
        },
      ])
    }
    function removeMixStep(stepId: string) {
      setMixSteps((prev) => prev.filter((s) => s.id !== stepId))
    }
    function addSectionRef(stepId: string, side: TrackSide) {
      const field = side === 'A' ? 'aRefs' : 'bRefs'
      setMixSteps((prev) => prev.map((s) => (s.id === stepId ? { ...s, [field]: [...s[field], { id: newId(), orderText: '', quadraturesText: '' }] } : s)))
    }
    function removeSectionRef(stepId: string, side: TrackSide, refId: string) {
      const field = side === 'A' ? 'aRefs' : 'bRefs'
      setMixSteps((prev) => prev.map((s) => (s.id === stepId ? { ...s, [field]: s[field].filter((r) => r.id !== refId) } : s)))
    }
    function updateSectionRef(stepId: string, side: TrackSide, refId: string, field: 'orderText' | 'quadraturesText', value: string) {
      const listField = side === 'A' ? 'aRefs' : 'bRefs'
      setMixSteps((prev) => prev.map((s) => (s.id === stepId ? { ...s, [listField]: s[listField].map((r) => (r.id === refId ? { ...r, [field]: value } : r)) } : s)))
    }
    // Loop starts on Track A's first referenced section by default - the
    // user picks Track/Section explicitly via the selects below; this is
    // just a harmless initial value, not a real answer.
    function addLoop(stepId: string) {
      setMixSteps((prev) =>
        prev.map((s) => (s.id === stepId ? { ...s, loop: { side: 'A', sectionOrderText: s.aRefs[0]?.orderText ?? '', lengthText: '', countText: '' } } : s)),
      )
    }
    function removeLoop(stepId: string) {
      setMixSteps((prev) => prev.map((s) => (s.id === stepId ? { ...s, loop: null } : s)))
    }
    function updateLoop(stepId: string, field: keyof MixStepLoopDraft, value: string) {
      setMixSteps((prev) => prev.map((s) => (s.id === stepId && s.loop ? { ...s, loop: { ...s.loop, [field]: value } } : s)))
    }

    // §"SECTION AUTHORING"/"VALIDATION DURING RECALL": format/internal-
    // consistency checks ONLY - never a comparison against the original
    // plan. `decomposeMixSteps` (fullMixPlanningEngine.ts) separately
    // catches cross-step conflicts (same section given two different
    // durations, or two different loop settings) - reported the same way,
    // by naming only the section, never revealing which value (if either)
    // was correct.
    function finishMemoryTest() {
      for (const step of mixSteps) {
        for (const side of ['A', 'B'] as const) {
          const refs = side === 'A' ? step.aRefs : step.bRefs
          if (refs.length === 0) {
            setMixMapError(`Mix Step: Track ${side} needs at least one section.`)
            return
          }
          for (const ref of refs) {
            const order = Number(ref.orderText.trim())
            if (!Number.isInteger(order) || order <= 0) {
              setMixMapError(`Mix Step: Track ${side} section order must be a positive whole number.`)
              return
            }
            if (!validateSectionQuadratureInput(ref.quadraturesText).valid) {
              setMixMapError(`Mix Step: Track ${side} Section ${ref.orderText.trim() || '?'} duration must be 0.5 or a whole number ≥ 1.`)
              return
            }
          }
        }
        if (step.loop) {
          const { side, sectionOrderText, lengthText, countText } = step.loop
          const order = Number(sectionOrderText.trim())
          const refsOnSide = side === 'A' ? step.aRefs : step.bRefs
          const targetRef = refsOnSide.find((r) => Number(r.orderText.trim()) === order)
          if (!Number.isInteger(order) || !targetRef) {
            setMixMapError(`Mix Step: the loop's section must be one of this step's own Track ${side} sections.`)
            return
          }
          const countNum = Number(countText.trim())
          if (!Number.isInteger(countNum) || countNum < 0) {
            setMixMapError("Mix Step: loop repeats must be a whole number ≥ 0.")
            return
          }
          const baseQ = Number(targetRef.quadraturesText.trim())
          if (!validateLoopLengthInput(lengthText, baseQ).valid) {
            setMixMapError('Mix Step: loop length must be 0.5 or a whole number ≥ 1, and no more than that section\'s own duration.')
            return
          }
        }
      }

      const inputs: MixStepInput[] = mixSteps.map((step) => ({
        id: step.id,
        phase: step.phase,
        aRefs: step.aRefs.map((r) => ({ order: Number(r.orderText.trim()), quadratures: Number(r.quadraturesText.trim()) })),
        bRefs: step.bRefs.map((r) => ({ order: Number(r.orderText.trim()), quadratures: Number(r.quadraturesText.trim()) })),
        loop: step.loop
          ? { track: step.loop.side, sectionOrder: Number(step.loop.sectionOrderText.trim()), loopLengthQuadratures: Number(step.loop.lengthText.trim()), loops: Number(step.loop.countText.trim()) }
          : null,
      }))

      const decomposition = decomposeMixSteps(inputs)
      if (decomposition.conflicts.length > 0) {
        // Never reveal which value (if either) was correct - just which
        // section has two contradictory answers across Mix Steps.
        const c = decomposition.conflicts[0]
        setMixMapError(`Section ${c.track}${c.order} has conflicting ${c.reason === 'duration' ? 'durations' : 'loop settings'}.`)
        return
      }

      setMixMapError(null)
      setMemory((m) => (m ? { ...m, reconstruction: { ...m.reconstruction, sections: decomposition.sections, matches: decomposition.matches } } : m))
      setScreen('reveal')
    }

    function renderSectionRefRow(step: MixStepDraft, side: TrackSide, ref: MixStepSectionRefDraft, removable: boolean) {
      return (
        <div key={ref.id} style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
          <span style={{ fontSize: 12, color: '#9fb0c4' }}>Section</span>
          <input
            type="text"
            inputMode="numeric"
            placeholder="#"
            value={ref.orderText}
            onChange={(e) => updateSectionRef(step.id, side, ref.id, 'orderText', e.target.value)}
            style={{ width: 34 }}
          />
          <input
            type="text"
            inputMode="decimal"
            placeholder="Q"
            value={ref.quadraturesText}
            onChange={(e) => updateSectionRef(step.id, side, ref.id, 'quadraturesText', e.target.value)}
            style={{ width: 42 }}
          />
          <span style={{ fontSize: 11, color: '#9fb0c4' }}>Q</span>
          {removable && (
            <button onClick={() => removeSectionRef(step.id, side, ref.id)} style={{ fontSize: 11 }}>
              ×
            </button>
          )}
        </div>
      )
    }

    function renderStepSide(step: MixStepDraft, side: TrackSide) {
      const refs = side === 'A' ? step.aRefs : step.bRefs
      return (
        <div style={{ flex: 1, minWidth: 160 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#9fb0c4', marginBottom: 6 }}>TRACK {side}</div>
          {refs.map((ref) => renderSectionRefRow(step, side, ref, refs.length > 1))}
          <button onClick={() => addSectionRef(step.id, side)} style={{ fontSize: 11.5 }}>
            + add {side} section
          </button>
        </div>
      )
    }

    // §20.5: collapsed to "No extension" / "+ Add Loop" by default - the
    // three loop fields never render pre-emptively. Section choices are
    // restricted to THIS step's own referenced sections on the declared
    // side, never a free picker across the whole plan.
    function renderStepLoop(step: MixStepDraft) {
      if (!step.loop) {
        return (
          <div style={{ marginTop: 10, display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 12, color: '#9fb0c4' }}>No extension</span>
            <button onClick={() => addLoop(step.id)} style={{ fontSize: 11.5 }}>
              + Add Loop
            </button>
          </div>
        )
      }
      const { side, sectionOrderText, lengthText, countText } = step.loop
      const refsOnSide = side === 'A' ? step.aRefs : step.bRefs
      return (
        <div style={{ marginTop: 10, background: '#1c1e22', border: '1px solid #2a2d33', borderRadius: 4, padding: 10 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#9fb0c4', marginBottom: 6 }}>LOOP</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <label style={{ fontSize: 12 }}>
              Track
              <select value={side} onChange={(e) => updateLoop(step.id, 'side', e.target.value)} style={{ marginLeft: 6 }}>
                <option value="A">A</option>
                <option value="B">B</option>
              </select>
            </label>
            <label style={{ fontSize: 12 }}>
              Section
              <select value={sectionOrderText} onChange={(e) => updateLoop(step.id, 'sectionOrderText', e.target.value)} style={{ marginLeft: 6 }}>
                <option value="">—</option>
                {refsOnSide.map((r) => (
                  <option key={r.id} value={r.orderText}>
                    {r.orderText || '?'}
                  </option>
                ))}
              </select>
            </label>
            <label style={{ fontSize: 12 }}>
              Length <input type="text" inputMode="decimal" value={lengthText} onChange={(e) => updateLoop(step.id, 'lengthText', e.target.value)} style={{ width: 40, marginLeft: 6 }} />Q
            </label>
            <label style={{ fontSize: 12 }}>
              Repeats <input type="text" inputMode="numeric" value={countText} onChange={(e) => updateLoop(step.id, 'countText', e.target.value)} style={{ width: 36, marginLeft: 6 }} />
            </label>
            <button onClick={() => removeLoop(step.id)} style={{ fontSize: 11.5 }}>
              Remove Loop
            </button>
          </div>
        </div>
      )
    }

    // The A<->B match block, per §20.5.1/§20.7: no permanently-visible
    // labeled form fields - a two-column TRACK A / TRACK B block read as
    // "A ↔ B", with Loop as a collapsed action beneath it. No feedback of
    // any kind (§20.6) - no Effective/expected/correct/consistent text
    // anywhere on this card.
    function renderMixStepCard(step: MixStepDraft, index: number) {
      return (
        <div style={{ background: '#1c1e22', border: '1px solid #2a2d33', borderRadius: 6, padding: 14, marginBottom: 10 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <div style={{ fontSize: 13, fontWeight: 700 }}>MIX STEP {index + 1}</div>
            <button onClick={() => removeMixStep(step.id)} style={{ fontSize: 11.5 }}>
              Remove Step
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
            {renderStepSide(step, 'A')}
            <div style={{ fontSize: 18, color: '#9fb0c4', marginTop: 22 }}>↔</div>
            {renderStepSide(step, 'B')}
          </div>
          {renderStepLoop(step)}
        </div>
      )
    }

    function renderPhaseChain(phase: Phase, label: string) {
      const steps = mixSteps.filter((s) => s.phase === phase)
      return (
        <div style={{ marginTop: 20 }}>
          <h3>{label}</h3>
          {steps.map((step, i) => (
            <div key={step.id}>
              {renderMixStepCard(step, i)}
              {i < steps.length - 1 && <div style={{ textAlign: 'center', color: '#9fb0c4', margin: '2px 0 10px' }}>↓</div>}
            </div>
          ))}
          <button onClick={() => addMixStep(phase)} style={{ padding: '8px 14px' }}>
            + Add Mix Step
          </button>
        </div>
      )
    }

    return (
      <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui', maxWidth: 760 }}>
        <h2>REBUILD YOUR MIX FROM MEMORY</h2>
        <p style={{ fontSize: 12, color: '#9fb0c4' }}>
          No waveforms, no markers, no hints - rebuild the mix as the chain of matching decisions you actually made, in the order you remember making them. Nothing is checked until you finish.
        </p>

        {renderPhaseChain('pre-pivot', 'PRE-PIVOT')}
        {renderPhaseChain('post-pivot', 'POST-PIVOT')}

        {mixMapError && <div style={{ color: '#ff5c5c', marginTop: 16, fontSize: 12.5 }}>{mixMapError}</div>}

        {/* §2 (this revision): Back never resets the draft - `mixSteps` is
            untouched by a screen change alone, so returning here via
            "Resume Memory Test" on Plan Complete picks up exactly where
            this left off. */}
        <div style={{ marginTop: 24, display: 'flex', gap: 10 }}>
          <button onClick={() => setScreen('plan-complete')} style={{ padding: '10px 18px' }}>
            ← Back
          </button>
          <button onClick={finishMemoryTest} style={{ padding: '10px 18px' }}>
            Finish Memory Test
          </button>
        </div>
      </div>
    )
  }

  // screen === 'reveal' - PLAN VALIDATION always describes `plan` (the
  // ORIGINAL), recomputed here from scratch rather than reused from
  // ephemeral state (ideal/playResult/statedResult/pending* above are
  // shared, reused scratch state for whichever pass is/was live - if a
  // Memory Test ran, they now hold the RECONSTRUCTION's own values, not
  // the original plan's). Recomputing idealForPlan/playResultForPlan/
  // statedResultForPlan purely from `plan` + the grids keeps PLAN
  // VALIDATION byte-identical to its pre-Memory-Test behavior regardless
  // of whether a reconstruction pass happened.
  const idealForPlan =
    plan.pivotAHalfQIndex != null && plan.pivotBHalfQIndex != null
      ? computeIdealLaunch(dataA.halfQuadratureGrid.positions[plan.pivotAHalfQIndex], dataB.halfQuadratureGrid.positions[plan.pivotBHalfQIndex], dataA.halfQuadratureGrid)
      : null
  const playResultForPlan =
    idealForPlan && plan.playClickedTimeSeconds != null ? classifyPlayClick(plan.playClickedTimeSeconds, idealForPlan.position.timeSeconds, dataA.beatGrid, dataA.real.meta.bpm) : null
  const statedResultForPlan = idealForPlan && plan.statedPlayToPivotQuadratures != null ? checkStatedQuadratures(plan.statedPlayToPivotQuadratures, idealForPlan.quadraturesToPivot) : null

  const pivotA = plan.pivotAHalfQIndex!
  const pivotB = plan.pivotBHalfQIndex!
  const closeOnB = plan.closeHalfQIndexOnB!
  const preQuadratures = idealForPlan?.quadraturesToPivot ?? 0
  const postQuadratures = (closeOnB - pivotB) / 2
  const pivotAPostEndIndex = pivotA + (closeOnB - pivotB)

  // Corrected this revision: STRUCTURE correctness compares Track A's and
  // Track B's EFFECTIVE totals against EACH OTHER (checkStructuralConsistency),
  // never against the physical window - a track can legitimately loop a
  // section to stretch out to match the other track's structure. The
  // physical window (preQuadratures/postQuadratures - Play->Pivot /
  // Pivot->Close, untouched hard-fact timing math) is still shown, purely
  // as reference context, never as a correctness target for Structure.
  const preStructural = checkStructuralConsistency(plan.sections, 'pre-pivot')
  const postStructural = checkStructuralConsistency(plan.sections, 'post-pivot')

  const launchIndexA = idealForPlan ? idealForPlan.position.beatIndex / 16 : 0
  const gtWindows: Array<{ label: string; track: TrackSide; phase: Phase; data: FullMixTrackData; start: number; end: number }> = [
    { label: 'A pre-pivot', track: 'A', phase: 'pre-pivot', data: dataA, start: launchIndexA, end: pivotA },
    { label: 'B pre-pivot', track: 'B', phase: 'pre-pivot', data: dataB, start: 0, end: pivotB },
    // Corrected: B post-pivot is now the directly-measured window
    // (Pivot B -> Close, both on B's own grid); A post-pivot is the
    // derived one (Pivot A extended by the same step count on A's grid).
    { label: 'A post-pivot', track: 'A', phase: 'post-pivot', data: dataA, start: pivotA, end: pivotAPostEndIndex },
    { label: 'B post-pivot', track: 'B', phase: 'post-pivot', data: dataB, start: pivotB, end: closeOnB },
  ]

  const allLinks = plan.matches
  const unmatchedA = unmatchedOccurrences(plan.sections.filter((s) => s.track === 'A'), allLinks)
  const unmatchedB = unmatchedOccurrences(plan.sections.filter((s) => s.track === 'B'), allLinks)

  // MEMORY ACCURACY (§20.8, this revision - replaces the old separate
  // Structure/Matching lists with one entry per ORIGINAL Mix Step,
  // combining match + loop/base diffs - see compareMixSteps,
  // fullMixPlanningEngine.ts). Timing was never re-answered during Memory
  // Test (Pivot/Play/Close are reused fixed context, see startMemoryTest),
  // so there is nothing to compare there. ORIGINAL plan vs RECONSTRUCTION
  // only, never SectionGroundTruth - kept entirely separate from the PLAN
  // VALIDATION numbers above.
  const memPreMixSteps = memory ? compareMixSteps(memory.original, memory.reconstruction, 'pre-pivot') : []
  const memPostMixSteps = memory ? compareMixSteps(memory.original, memory.reconstruction, 'post-pivot') : []
  function unmatchedOriginalSectionsFor(phase: Phase): Section[] {
    if (!memory) return []
    return unmatchedSectionsForMixSteps(memory.original.sections.filter((s) => s.phase === phase), memory.original.matches)
  }

  // Plain-language section line: "Section N: 2Q" normally, or a Base/
  // Loops/Effective breakdown underneath when this section actually has
  // loops - no point cluttering every section with a loop count of 0.
  function renderSectionLine(s: Section) {
    const displayLoopLength = s.loopLengthQuadratures > 0 ? s.loopLengthQuadratures : s.quadratures
    return (
      <div key={s.id} style={{ marginBottom: 4 }}>
        {s.loops > 0 ? (
          <>
            <div>Section {s.order}</div>
            <div style={{ color: '#9fb0c4', marginLeft: 10 }}>
              Base: {s.quadratures}Q · Loop: {displayLoopLength}Q × {s.loops} · Effective: {effectiveQuadratures(s)}Q
            </div>
          </>
        ) : (
          <div>
            Section {s.order}: {effectiveQuadratures(s)}Q
          </div>
        )}
      </div>
    )
  }

  function formatOccurrenceRefs(refs: OccurrenceOrderRef[]): string {
    return refs.map((r) => (r.occurrenceType === 'loop' ? `Section ${r.order} — Loop ${r.loopIndex}` : `Section ${r.order} — Original`)).join(', ')
  }

  return (
    <div style={{ padding: 24, color: '#eef3fa', fontFamily: 'system-ui', maxWidth: 900, fontSize: 14 }}>
      <h2>Reveal</h2>
      <h2 style={{ marginTop: 0 }}>PLAN VALIDATION</h2>

      <h3>TIMING</h3>
      <div style={{ marginBottom: 16, lineHeight: 1.8 }}>
        <div>
          PLAY POINT
          <br />
          {playResultForPlan ? (
            <>
              <strong style={{ color: classifyPlayTolerance(playResultForPlan.errorBeats) === 'ACCEPTABLE' ? '#4ee08a' : '#ff5c5c' }}>{classifyPlayTolerance(playResultForPlan.errorBeats)}</strong>
              <br />
              {formatPlayError(playResultForPlan.errorBeats)}
            </>
          ) : (
            '—'
          )}
        </div>
        <div style={{ marginTop: 10 }}>
          PLAY → PIVOT
          <br />
          {statedResultForPlan ? (
            <>
              <strong style={{ color: statedResultForPlan.correct ? '#4ee08a' : '#ff5c5c' }}>{statedResultForPlan.correct ? 'CORRECT' : 'INCORRECT'}</strong>
              <br />
              {plan.statedPlayToPivotQuadratures ?? '—'}Q
            </>
          ) : (
            '—'
          )}
        </div>
        <div style={{ marginTop: 10 }}>
          PIVOT
          <br />
          Selected
        </div>
        <div style={{ marginTop: 10 }}>
          CLOSE
          <br />
          Selected
        </div>
      </div>

      <h3>STRUCTURE</h3>
      <div style={{ marginBottom: 16 }}>
        {(
          [
            { title: 'PRE-PIVOT', window: preQuadratures, windowLabel: 'Play→Pivot', structural: preStructural, phase: 'pre-pivot' as Phase },
            { title: 'POST-PIVOT', window: postQuadratures, windowLabel: 'Pivot→Close', structural: postStructural, phase: 'post-pivot' as Phase },
          ] as const
        ).map(({ title, window, windowLabel, structural, phase }) => (
          <div key={title} style={{ marginBottom: 14 }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{title}</div>
            <div style={{ fontSize: 12, color: '#9fb0c4', marginBottom: 6 }}>
              TIMING WINDOW
              <br />
              {windowLabel}: {window}Q
            </div>
            <div style={{ marginBottom: 2 }}>Track A effective: {structural.aEffectiveQuadratures}Q</div>
            <div style={{ marginBottom: 2 }}>Track B effective: {structural.bEffectiveQuadratures}Q</div>
            <strong style={{ color: structural.consistent ? '#4ee08a' : '#ff5c5c' }}>
              {structural.consistent ? 'CONSISTENT' : `MISMATCH ${Math.abs(structural.deltaQuadratures)}Q`}
            </strong>
            <div style={{ marginTop: 6, fontSize: 12.5, color: '#9fb0c4' }}>{plan.sections.filter((sec) => sec.phase === phase).map(renderSectionLine)}</div>
          </div>
        ))}
      </div>

      <div style={{ marginBottom: 16 }}>
        <div style={{ fontWeight: 700, marginBottom: 6 }}>Musical section validation</div>
        {gtWindows.map((w) => {
          const gtWindow = windowGroundTruth(w.data.groundTruth, w.data.halfQuadratureGrid, w.start, w.end)
          const entered = plan.sections.filter((s) => s.track === w.track && s.phase === w.phase)
          const comparison = compareSections(entered, gtWindow)
          const phaseLabel = w.phase === 'pre-pivot' ? 'PRE-PIVOT' : 'POST-PIVOT'
          return (
            <div key={w.label} style={{ fontSize: 13, marginBottom: 6 }}>
              {phaseLabel}, Track {w.track}:{' '}
              {comparison.status === 'NO_GROUND_TRUTH' ? (
                <span style={{ color: '#9fb0c4' }}>No section ground truth available for this track.</span>
              ) : (
                <span style={{ color: '#9fb0c4' }}>
                  {comparison.entered.length} section(s) entered, {comparison.groundTruth?.length ?? 0} in the reference structure.
                </span>
              )}
            </div>
          )
        })}
      </div>

      <h3 style={{ marginTop: 16 }}>MATCHING</h3>
      {allLinks.length === 0 ? (
        <div>
          {unmatchedA.length} Track A occurrence(s) unmatched
          <br />
          {unmatchedB.length} Track B occurrence(s) unmatched
        </div>
      ) : (
        <div>
          {allLinks.map((link) => {
            const v = validateMatchLink(link, plan.sections)
            return (
              <div key={link.id} style={{ marginBottom: 10 }}>
                <div>
                  A {describeOccurrenceKeys(link.aOccurrenceKeys, plan.sections)} ↔ B {describeOccurrenceKeys(link.bOccurrenceKeys, plan.sections)}
                </div>
                <div>
                  {v.aQuadratures}Q ↔ {v.bQuadratures}Q
                </div>
                <strong style={{ color: v.consistent ? '#4ee08a' : '#ff5c5c' }}>{v.consistent ? 'CONSISTENT' : 'MISMATCH'}</strong>
              </div>
            )
          })}
          {(unmatchedA.length > 0 || unmatchedB.length > 0) && (
            <div style={{ marginTop: 6, color: '#9fb0c4' }}>
              {unmatchedA.length} Track A occurrence(s) unmatched · {unmatchedB.length} Track B occurrence(s) unmatched
            </div>
          )}
        </div>
      )}

      {memory &&
        (() => {
          // §20.8: one entry per ORIGINAL Mix Step (decision), never a
          // separate Structure list + Matching list. REMEMBERED renders as
          // just its status; every other status shows Original vs Memory
          // side by side, in plain "A ↔ B · loop" language, no internal ids.
          function describeMixStepSnapshot(snap: { aRefs: OccurrenceOrderRef[]; bRefs: OccurrenceOrderRef[]; loop: { track: TrackSide; order: number; loopLengthQuadratures: number; loops: number } | null }) {
            const loopText = snap.loop ? `Loop ${snap.loop.track}${snap.loop.order}: ${snap.loop.loopLengthQuadratures}Q × ${snap.loop.loops}` : 'No extension'
            return (
              <>
                <div>
                  {formatOccurrenceRefs(snap.aRefs) || '—'} ↔ {formatOccurrenceRefs(snap.bRefs) || '—'}
                </div>
                <div style={{ color: '#9fb0c4' }}>{loopText}</div>
              </>
            )
          }
          // BUG 2 fix (this revision): a PAIRED step can have MULTIPLE
          // simultaneous issues (e.g. the match changed AND the loop was
          // misremembered) - shown as a "Differences:" list, never
          // collapsed into a single label. REMEMBERED only when `issues`
          // is empty. MIX_STEP_FORGOTTEN/EXTRA_MIX_STEP are presence
          // states, not diffable - no Original/Memory pair to show side
          // by side for those.
          function renderMixStepEntry(c: MixStepComparison, index: number) {
            if (c.presence === 'MIX_STEP_FORGOTTEN') {
              return (
                <div key={index} style={{ marginBottom: 14 }}>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>MIX STEP {index + 1}</div>
                  <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                    <div style={{ color: '#9fb0c4' }}>Original:</div>
                    {c.original && describeMixStepSnapshot(c.original)}
                  </div>
                  <strong style={{ color: '#ff5c5c' }}>MIX STEP FORGOTTEN</strong>
                </div>
              )
            }
            if (c.presence === 'EXTRA_MIX_STEP') {
              return (
                <div key={index} style={{ marginBottom: 14 }}>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>MIX STEP {index + 1}</div>
                  <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                    <div style={{ color: '#9fb0c4' }}>Memory:</div>
                    {c.memory && describeMixStepSnapshot(c.memory)}
                  </div>
                  <strong style={{ color: '#ff5c5c' }}>EXTRA MIX STEP</strong>
                </div>
              )
            }
            if (c.issues.length === 0) {
              return (
                <div key={index} style={{ marginBottom: 14 }}>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>MIX STEP {index + 1}</div>
                  <strong style={{ color: '#4ee08a' }}>REMEMBERED</strong>
                </div>
              )
            }
            return (
              <div key={index} style={{ marginBottom: 14 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>MIX STEP {index + 1}</div>
                <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                  <div style={{ color: '#9fb0c4' }}>Original:</div>
                  {c.original && describeMixStepSnapshot(c.original)}
                </div>
                <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                  <div style={{ color: '#9fb0c4' }}>Memory:</div>
                  {c.memory && describeMixStepSnapshot(c.memory)}
                </div>
                <div style={{ fontSize: 12.5, color: '#9fb0c4' }}>Differences:</div>
                <ul style={{ margin: '2px 0 0 18px', padding: 0 }}>
                  {c.issues.map((issue) => (
                    <li key={issue} style={{ color: '#ff5c5c', fontWeight: 700, fontSize: 12.5 }}>
                      {issue.replace(/_/g, ' ')}
                    </li>
                  ))}
                </ul>
              </div>
            )
          }
          function renderPhaseSection(label: string, comparisons: MixStepComparison[], phase: Phase) {
            const unmatched = unmatchedOriginalSectionsFor(phase)
            return (
              <div style={{ marginBottom: 20 }}>
                <h3>{label}</h3>
                {comparisons.length === 0 ? <div style={{ color: '#9fb0c4', fontSize: 12.5 }}>No mix steps in the original plan.</div> : comparisons.map((c, i) => renderMixStepEntry(c, i))}
                {unmatched.length > 0 && (
                  <div style={{ marginTop: 10 }}>
                    <div style={{ fontWeight: 700, fontSize: 12.5 }}>UNMATCHED SECTIONS</div>
                    {unmatched.map((s) => (
                      <div key={s.id} style={{ fontSize: 12.5, color: '#9fb0c4' }}>
                        Track {s.track} Section {s.order}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          }
          return (
            <>
              <h2 style={{ marginTop: 30 }}>MEMORY ACCURACY</h2>
              <p style={{ fontSize: 12, color: '#9fb0c4' }}>
                Decision by decision - how you reconstructed each match (and any loop needed to make it fit) from a blind pass. Timing (Pivot/Play/Close) was reused as fixed context, not re-tested.
                Compared against your original plan only, never against ground truth. Kept separate from PLAN VALIDATION above. No overall pass/fail.
              </p>
              {renderPhaseSection('PRE-PIVOT', memPreMixSteps, 'pre-pivot')}
              {renderPhaseSection('POST-PIVOT', memPostMixSteps, 'post-pivot')}
            </>
          )
        })()}

      {/* §2 (this revision): a reasonable previous screen - Plan Complete,
          where the user can re-choose Memory Test/Final Validation, or
          continue on to Back to Menu below. Nothing is reset by going
          back here; `plan`/`memory` are untouched. */}
      <button onClick={() => setScreen('plan-complete')} style={{ marginTop: 20, padding: '9px 16px', marginRight: 10 }}>
        ← Back
      </button>
      <button onClick={() => setScreen('menu')} style={{ marginTop: 20, padding: '9px 16px' }}>
        Back to Menu
      </button>
    </div>
  )
}
