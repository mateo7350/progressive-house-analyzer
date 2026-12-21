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
import { pickTwoDistinct } from '../../shared/gameData'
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
  validateLoopLengthInput,
  effectiveQuadratures,
  checkSectionSum,
  isMainLoopViolation,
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
  type MixStepIssue,
} from './fullMixPlanningEngine'
import type { PivotMatchResult } from '../../shared/pivotMatchTypes'
import type { HalfQuadraturePosition } from '../../../data/halfQuadratureGridData'
import type { Section, MatchLink, Phase, TrackSide, FullMixPlan } from './fullMixPlanningTypes'
import { emptyMixPlan } from './fullMixPlanningTypes'
import CueLegend, { cueHex } from '../../shared/CueLegend'
import BoothMixer, { type BoothSection, type BoothConnection } from './BoothMixer'
import { colors, FONT_UI, FONT_MONO } from '../../../app/theme'
import { T } from '../../../texts'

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

// All default to true (explicit instruction: every guidance toggle should
// start checked) - overridden below by whatever the user last actually set,
// persisted in localStorage.
const DEFAULT_GUIDANCE: Game4GuidanceSettings = {
  showPivotMarkers: true,
  showPlayMarker: true,
  showCloseMarker: true,
  showMemoryCues: true,
  showQuadratureGuides: true,
}

const GUIDANCE_STORAGE_KEY = 'mixtrainer.fullMixPlanning.guidance'

function loadGuidance(): Game4GuidanceSettings {
  try {
    const raw = localStorage.getItem(GUIDANCE_STORAGE_KEY)
    if (!raw) return DEFAULT_GUIDANCE
    const parsed = JSON.parse(raw) as Partial<Game4GuidanceSettings>
    return { ...DEFAULT_GUIDANCE, ...parsed }
  } catch {
    return DEFAULT_GUIDANCE
  }
}

function saveGuidance(guidance: Game4GuidanceSettings): void {
  try {
    localStorage.setItem(GUIDANCE_STORAGE_KEY, JSON.stringify(guidance))
  } catch {
    // ignore - best effort only
  }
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

const ISSUE_TEXT: Record<MixStepIssue, string> = {
  LOOP_FORGOTTEN: T.mixTrainer.game4FullMixPlanningGame.faltoElLoop,
  LOOP_DIFFERENT: T.mixTrainer.game4FullMixPlanningGame.elLoopEsDistinto,
  BASE_DIFFERENT: T.mixTrainer.game4FullMixPlanningGame.laDuracionEsDistinta,
  MATCH_CHANGED: T.mixTrainer.game4FullMixPlanningGame.elEmparejamientoCambio,
}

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

/** The cues of the track's current PHA plan (devserver/planCues.ts). A track with no plan shows none. */
function buildCueMarkers(data: FullMixTrackData): Marker[] {
  if (!data.memoryCues) return []
  return data.memoryCues.cues.map((cue) => ({
    timeSeconds: cue.startSeconds,
    label: T.mixTrainer.game4FullMixPlanningGame.cueQ(cue.quadrature),
    color: cueHex(cue.color),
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
  // Game4GuidanceSettings above) - never touched by Memory Test. Persisted
  // to localStorage so the last configuration used is what shows up next
  // time, rather than resetting to the defaults every session.
  const [guidance, setGuidance] = useState<Game4GuidanceSettings>(loadGuidance)

  useEffect(() => {
    saveGuidance(guidance)
  }, [guidance])

  useEffect(() => {
    void loadEligibleTracks().then((tracks) => {
      setEligibleTracks(tracks)
      // Randomized so A/B don't always land on the same two tracks in the
      // same order by default - players can still change either via its
      // dropdown below.
      if (tracks.length > 0) {
        const [defaultA, defaultB] = pickTwoDistinct(tracks)
        setTrackAId(defaultA.id)
        if (tracks.length > 1) setTrackBId(defaultB.id)
      }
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
  // Where "Continue"/submitting on the Play screen goes back to - 'close'
  // on the normal forward pass (pivot→play→close), 'sections' when the
  // Play marker is being re-edited from the Sections screen (since looping
  // Track A's Main section during Pre-Pivot is flagged invalid, the user
  // may need to move Play instead - see the "Edit Play marker" button).
  const [playReturnScreen, setPlayReturnScreen] = useState<'close' | 'sections'>('close')

  const [sectionsPhase, setSectionsPhase] = useState<Phase>('pre-pivot')
  // Booth mixer (design-export-v1 "Game 4 CDJ Booth"): section durations
  // and loops are stepper/knob driven, so they are valid by construction and
  // there is no free-text state to validate. `loopSeeds` is UI-only (which
  // loop knob started a section's current loop - drives the knob glow).
  // `selA`/`selB` are the two-tap match selection: tap a Track A section,
  // then a Track B section, to link them.
  const [loopSeeds, setLoopSeeds] = useState<Record<string, 4 | 8>>({})
  const [selA, setSelA] = useState<string | null>(null)
  const [selB, setSelB] = useState<string | null>(null)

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
      setMenuError(T.mixTrainer.game4FullMixPlanningGame.elTemaAYEl)
      return
    }
    setMenuError(null)
    setScreen('guidance')
  }

  async function startGame() {
    setScreen('loading')
    const [a, b] = await Promise.all([loadFullMixTrackData(trackAId), loadFullMixTrackData(trackBId)])
    if (!a || !b) {
      setMenuError(T.mixTrainer.game4FullMixPlanningGame.unoDeLosTemasNo)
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
    const snapshot = JSON.parse(JSON.stringify(plan)) as FullMixPlan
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

  // Matches made in the booth always link WHOLE sections (every occurrence:
  // the original play-through plus each loop repeat). When a section's
  // duration/loop changes, its occurrences change too, so every match that
  // references it is rebuilt from the updated sections.
  function rebuildMatches(p: FullMixPlan): FullMixPlan {
    const keysFor = (keys: string[]) => {
      const ids = [...new Set(keys.map((k) => parseOccurrenceKey(k).sectionId))]
      return ids.flatMap((id) => {
        const sec = p.sections.find((x) => x.id === id)
        return sec ? deriveSectionOccurrences(sec).map(occurrenceKey) : []
      })
    }
    return { ...p, matches: p.matches.map((m) => ({ ...m, aOccurrenceKeys: keysFor(m.aOccurrenceKeys), bOccurrenceKeys: keysFor(m.bOccurrenceKeys) })) }
  }

  function addSection(track: TrackSide, phase: Phase) {
    const id = newId()
    updatePlan((p) => {
      const order = p.sections.filter((s) => s.track === track && s.phase === phase).length + 1
      const section: Section = { id, track, phase, order, quadratures: 1, loops: 0, loopLengthQuadratures: 0 }
      return { ...p, sections: [...p.sections, section] }
    })
  }
  function removeSection(id: string) {
    updatePlan((p) => {
      const gone = p.sections.find((s) => s.id === id)
      const kept = p.sections.filter((s) => s.id !== id)
      // Renumber the remaining sections of that column so tags stay S1, S2...
      let n = 0
      const sections = kept
        .slice()
        .sort((a, b) => a.order - b.order)
        .map((s) => (gone && s.track === gone.track && s.phase === gone.phase ? { ...s, order: ++n } : s))
      return {
        ...p,
        sections,
        matches: p.matches.filter((m) => !m.aOccurrenceKeys.some((k) => parseOccurrenceKey(k).sectionId === id) && !m.bOccurrenceKeys.some((k) => parseOccurrenceKey(k).sectionId === id)),
      }
    })
    setLoopSeeds((prev) => {
      const next = { ...prev }
      delete next[id]
      return next
    })
    setSelA((v) => (v === id ? null : v))
    setSelB((v) => (v === id ? null : v))
  }
  // Booth Q stepper: whole quadratures, with 0.5 as the one fractional step
  // below 1 (the engine's own valid-duration rule, isValidSectionDuration).
  // A loop can never be longer than its own section, so shrinking a section
  // below its loop clears that loop.
  function stepQuadratures(id: string, dir: 1 | -1) {
    const sec = activePlan.sections.find((s) => s.id === id)
    if (!sec) return
    const q = dir > 0 ? (sec.quadratures < 1 ? 1 : sec.quadratures + 1) : sec.quadratures <= 1 ? 0.5 : sec.quadratures - 1
    const clearsLoop = sec.loops > 0 && sec.loopLengthQuadratures > q
    updatePlan((p) =>
      rebuildMatches({
        ...p,
        sections: p.sections.map((s) => (s.id !== id ? s : clearsLoop ? { ...s, quadratures: q, loops: 0, loopLengthQuadratures: 0 } : { ...s, quadratures: q })),
      }),
    )
    if (clearsLoop) {
      setLoopSeeds((prev) => {
        const next = { ...prev }
        delete next[id]
        return next
      })
    }
  }
  // Booth loop knobs (beat loop, like the CDJ): tap 4 (1/2X) or 8 (2X) to
  // start a loop of that many beats; tap the same knob again to double it
  // (4, 8, 16, 32, 64 beats - 32 beats = 1Q); once it would outgrow the
  // section (or 64 beats) the next tap clears the loop. Stored as
  // loops = 1 and loopLengthQuadratures = beats / 32.
  function tapLoop(id: string, seed: 4 | 8) {
    const sec = activePlan.sections.find((s) => s.id === id)
    if (!sec) return
    const maxBeats = Math.min(64, sec.quadratures * 32)
    const currentBeats = sec.loops > 0 ? Math.round(sec.loopLengthQuadratures * 32) : null
    let nextBeats: number | null
    if (currentBeats == null || loopSeeds[id] !== seed) nextBeats = seed
    else nextBeats = currentBeats * 2 > maxBeats ? null : currentBeats * 2
    updatePlan((p) =>
      rebuildMatches({
        ...p,
        sections: p.sections.map((s) => (s.id !== id ? s : nextBeats == null ? { ...s, loops: 0, loopLengthQuadratures: 0 } : { ...s, loops: 1, loopLengthQuadratures: nextBeats / 32 })),
      }),
    )
    setLoopSeeds((prev) => {
      const next = { ...prev }
      if (nextBeats == null) delete next[id]
      else next[id] = seed
      return next
    })
  }
  function linkSections(aId: string, bId: string) {
    const a = activePlan.sections.find((s) => s.id === aId)
    const b = activePlan.sections.find((s) => s.id === bId)
    if (!a || !b) return
    const already = activePlan.matches.some((m) => m.phase === sectionsPhase && m.aOccurrenceKeys.some((k) => parseOccurrenceKey(k).sectionId === aId) && m.bOccurrenceKeys.some((k) => parseOccurrenceKey(k).sectionId === bId))
    if (already) return
    const link: MatchLink = { id: newId(), phase: sectionsPhase, aOccurrenceKeys: deriveSectionOccurrences(a).map(occurrenceKey), bOccurrenceKeys: deriveSectionOccurrences(b).map(occurrenceKey) }
    updatePlan((p) => ({ ...p, matches: [...p.matches, link] }))
  }
  // Two-tap match: pick a section on one track, then one on the other.
  function selectBoothSection(side: TrackSide, id: string) {
    if (side === 'A') {
      if (selB) {
        linkSections(id, selB)
        setSelA(null)
        setSelB(null)
      } else setSelA((v) => (v === id ? null : id))
    } else if (selA) {
      linkSections(selA, id)
      setSelA(null)
      setSelB(null)
    } else setSelB((v) => (v === id ? null : id))
  }
  function removeMatch(id: string) {
    updatePlan((p) => ({ ...p, matches: p.matches.filter((m) => m.id !== id) }))
  }

  if (screen === 'menu') {
    if (eligibleTracks === null) {
      return <div style={{ padding: 24, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.revisandoQueTemasSirvenHace}</div>
    }
    if (eligibleTracks.length < 2) {
      return (
        <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui', maxWidth: 640 }}>
          <h2>{T.mixTrainer.game4FullMixPlanningGame.planificarUnaMezcla}</h2>
          <p style={{ fontSize: 13, color: 'oklch(0.72 0.12 25)' }}>
            {T.mixTrainer.game4FullMixPlanningGame.noHaySuficientesTemasDe(eligibleTracks.length)}
          </p>
        </div>
      )
    }
    return (
      <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui', maxWidth: 640 }}>
        <h2>{T.mixTrainer.game4FullMixPlanningGame.planificarUnaMezcla}</h2>
        <p style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
          {T.mixTrainer.game4FullMixPlanningGame.temaAElQueSale}
        </p>
        <div style={{ display: 'flex', gap: 16, marginBottom: 16 }}>
          <label>
            {T.mixTrainer.game4FullMixPlanningGame.temaA}
            <select value={trackAId} onChange={(e) => setTrackAId(e.target.value)} style={{ display: 'block', marginTop: 4 }}>
              {eligibleTracks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {T.mixTrainer.game4FullMixPlanningGame.temaB}
            <select value={trackBId} onChange={(e) => setTrackBId(e.target.value)} style={{ display: 'block', marginTop: 4 }}>
              {eligibleTracks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {menuError && <div style={{ color: 'oklch(0.72 0.12 25)', marginBottom: 12 }}>{menuError}</div>}
        <button onClick={goToGuidanceSetup} style={{ padding: '10px 18px', background: 'oklch(0.60 0.135 280)', color: '#fff', border: 'none', borderRadius: 6, cursor: 'pointer' }}>
          {T.mixTrainer.game4FullMixPlanningGame.empezar}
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
      <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui', maxWidth: 640 }}>
        <h2>{T.mixTrainer.game4FullMixPlanningGame.opcionesDelEjercicio}</h2>
        <p style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
          {T.mixTrainer.game4FullMixPlanningGame.lasAyudasVisualesSoloCambian}
        </p>
        <div style={{ fontSize: 13, fontWeight: 700, margin: '16px 0 8px' }}>{T.mixTrainer.game4FullMixPlanningGame.ayudasVisuales}</div>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showPivotMarkers} onChange={() => toggle('showPivotMarkers')} />{T.mixTrainer.game4FullMixPlanningGame.dejarALaVistaLas}
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showPlayMarker} onChange={() => toggle('showPlayMarker')} />{T.mixTrainer.game4FullMixPlanningGame.dejarALaVistaLa2}
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showCloseMarker} onChange={() => toggle('showCloseMarker')} />{T.mixTrainer.game4FullMixPlanningGame.dejarALaVistaLa}
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showMemoryCues} onChange={() => toggle('showMemoryCues')} />{T.mixTrainer.game4FullMixPlanningGame.mostrarMemoryCues}
        </label>
        <label style={{ display: 'block', marginBottom: 8 }}>
          <input type="checkbox" checked={guidance.showQuadratureGuides} onChange={() => toggle('showQuadratureGuides')} />{T.mixTrainer.game4FullMixPlanningGame.mostrarGuiasDeCuadratura}
        </label>
        <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
          <button onClick={() => setScreen('menu')} style={{ padding: '9px 16px' }}>
            {T.mixTrainer.game4FullMixPlanningGame.volver}
          </button>
          <button onClick={startGame} style={{ padding: '10px 18px', background: 'oklch(0.60 0.135 280)', color: '#fff', border: 'none', borderRadius: 6, cursor: 'pointer' }}>
            {T.mixTrainer.game4FullMixPlanningGame.empezar}
          </button>
        </div>
      </div>
    )
  }

  if (screen === 'loading' || !dataA || !dataB) {
    return <div style={{ padding: 24, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.cargandoTemas}</div>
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
      if (pendingPivotA) markersA.push({ timeSeconds: pendingPivotA.timeSeconds, label: T.mixTrainer.game4FullMixPlanningGame.pivotA, color: SELECTION_COLOR, style: 'solid' })
      if (pendingPivotB) markersB.push({ timeSeconds: pendingPivotB.timeSeconds, label: T.mixTrainer.game4FullMixPlanningGame.pivotB, color: SELECTION_COLOR, style: 'solid' })
    } else {
      if (!reconstructing && guidance.showPivotMarkers && activePlan.pivotAHalfQIndex != null) {
        markersA.push({ timeSeconds: dataA.halfQuadratureGrid.positions[activePlan.pivotAHalfQIndex]?.timeSeconds ?? 0, label: T.mixTrainer.game4FullMixPlanningGame.pivotA, color: PIVOT_COLOR, style: 'dashed' })
      }
      if (!reconstructing && guidance.showPivotMarkers && activePlan.pivotBHalfQIndex != null) {
        markersB.push({ timeSeconds: dataB.halfQuadratureGrid.positions[activePlan.pivotBHalfQIndex]?.timeSeconds ?? 0, label: T.mixTrainer.game4FullMixPlanningGame.pivotB, color: PIVOT_COLOR, style: 'dashed' })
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
      if (playResult && ideal) markersA.push({ timeSeconds: ideal.position.timeSeconds, label: T.mixTrainer.game4FullMixPlanningGame.playIdeal, color: IDEAL_COLOR, style: 'solid', glow: 10 })
      if (playRawClick != null) markersA.push({ timeSeconds: snapToNearestBeat(dataA.beatGrid, playRawClick), label: T.mixTrainer.game4FullMixPlanningGame.tuPlay, color: SELECTION_COLOR, style: 'solid' })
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
      if (pendingClose) markersB.push({ timeSeconds: pendingClose.timeSeconds, label: T.mixTrainer.game4FullMixPlanningGame.closeA, color: CLOSE_COLOR, style: 'solid' })
    } else if (!reconstructing && guidance.showCloseMarker && activePlan.closeHalfQIndexOnB != null) {
      markersB.push({ timeSeconds: dataB.halfQuadratureGrid.positions[activePlan.closeHalfQIndexOnB]?.timeSeconds ?? 0, label: T.mixTrainer.game4FullMixPlanningGame.closeA, color: CLOSE_COLOR, style: 'dashed' })
    }

    const titleBase =
      screen === 'pivot'
        ? T.mixTrainer.game4FullMixPlanningGame.marcaLosPivot
        : screen === 'play'
          ? T.mixTrainer.game4FullMixPlanningGame.marcaElPlayCuandoDarle
          : screen === 'close'
            ? T.mixTrainer.game4FullMixPlanningGame.marcaElCierreDeA
            : T.mixTrainer.game4FullMixPlanningGame.secciones
    const title = reconstructing ? T.mixTrainer.game4FullMixPlanningGame.pruebaDeMemoria2 : titleBase
    const instructionBase =
      screen === 'pivot'
        ? T.mixTrainer.game4FullMixPlanningGame.haceClicEnLaVista3
        : screen === 'play'
          ? T.mixTrainer.game4FullMixPlanningGame.haceClicEnLaVista2
          : screen === 'close'
            ? T.mixTrainer.game4FullMixPlanningGame.haceClicEnLaVista
            : T.mixTrainer.game4FullMixPlanningGame.describiLaEstructuraDeCada2
    // Reconstructing only ever reaches 'sections' (pivot-a/pivot-b/play/close
    // are skipped entirely - timing is reused internally, not re-asked and
    // not drawn). Both decks show ONLY the real waveform - no Pivot/Play/
    // Close markers, no Memory Cues, no original sections/loops/matching.
    const instruction = reconstructing
      ? T.mixTrainer.game4FullMixPlanningGame.intentaRecordarComoArmasteLa
      : instructionBase

    const pointerA = screen === 'pivot' ? handlePivotAPointer : screen === 'play' ? handlePlayPointer : undefined
    const pointerB = screen === 'pivot' ? handlePivotBPointer : screen === 'close' ? handleClosePointer : undefined

    // Booth layout (design-export-v1 "Game 4 CDJ Booth"): CDJ A | mixer | CDJ B.
    // The CDJs are the frozen dj-ui components, untouched; the mixer column
    // only edits the same plan.sections / plan.matches the engine already
    // validates and scores.
    if (screen === 'sections' && !reconstructing) {
      const phaseSections = (track: TrackSide) => activePlan.sections.filter((s) => s.track === track && s.phase === sectionsPhase).sort((a, b) => a.order - b.order)
      const toBooth = (track: TrackSide): BoothSection[] =>
        phaseSections(track).map((s) => {
          const loopBeats = s.loops > 0 ? Math.round(s.loopLengthQuadratures * 32) : null
          return {
            id: s.id,
            tag: `S${s.order}`,
            q: s.quadratures,
            loopBeats,
            loopSeed: loopBeats != null ? (loopSeeds[s.id] ?? null) : null,
            selected: (track === 'A' ? selA : selB) === s.id,
            invalidLoop: isMainLoopViolation(s),
          }
        })
      const hasMainLoopViolation = activePlan.sections.some((s) => s.phase === sectionsPhase && isMainLoopViolation(s))
      const target = sectionsPhase === 'pre-pivot' ? preQuadratures : postQuadratures
      const summary = (track: TrackSide) => {
        const sum = checkSectionSum(activePlan.sections, sectionsPhase, track, target)
        return guidance.showQuadratureGuides ? `${sum.enteredQuadratures} / ${sum.expectedQuadratures}Q` : `${sum.enteredQuadratures}Q`
      }
      const missingPhases = (['pre-pivot', 'post-pivot'] as Phase[]).filter(
        (phase) => !(['A', 'B'] as TrackSide[]).every((track) => activePlan.sections.some((s) => s.phase === phase && s.track === track)),
      )
      const structural = checkStructuralConsistency(activePlan.sections, sectionsPhase)
      const longer = Math.max(structural.aEffectiveQuadratures, structural.bEffectiveQuadratures)
      const orderOf = (key: string) => activePlan.sections.find((s) => s.id === parseOccurrenceKey(key).sectionId)?.order
      const connections: BoothConnection[] = activePlan.matches
        .filter((m) => m.phase === sectionsPhase)
        .map((link) => ({
          id: link.id,
          label: `A·S${orderOf(link.aOccurrenceKeys[0] ?? '') ?? '?'} → B·S${orderOf(link.bOccurrenceKeys[0] ?? '') ?? '?'}`,
          consistent: validateMatchLink(link, activePlan.sections).consistent,
        }))
      const deckPanel = (side: TrackSide, data: FullMixTrackData, deck: DeckState, markers: Marker[]) => (
        <div style={{ background: 'oklch(0.115 0.010 250)', border: '1px solid oklch(0.28 0.014 250)', borderRadius: 16, padding: 16, display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>
          <div style={{ background: 'oklch(0.08 0.008 250)', borderRadius: 8, padding: '10px 14px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 9, fontWeight: 700, letterSpacing: '0.06em', color: side === 'B' ? colors.accent : colors.textDim }}>{side === 'A' ? T.mixTrainer.game4FullMixPlanningGame.deckASale : T.mixTrainer.game4FullMixPlanningGame.deckBEntra}</div>
              <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{data.real.meta.title}</div>
              <div style={{ fontSize: 11, color: colors.textFaint }}>{data.real.meta.artist}</div>
            </div>
            <div style={{ textAlign: 'right', fontFamily: FONT_MONO, flex: 'none' }}>
              <div style={{ fontSize: 16, fontWeight: 700, color: colors.accent }}>{data.real.meta.bpm.toFixed(1)}</div>
              <div style={{ fontSize: 10, color: colors.textFaint }}>{data.real.meta.key}</div>
            </div>
          </div>
          <CDJScreen deck={deck} mode="threeBand" isMaster={side === 'A'} minimal markers={markers} />
        </div>
      )
      return (
        <div style={{ minHeight: '100vh', boxSizing: 'border-box', padding: '24px 28px', display: 'flex', flexDirection: 'column', gap: 18, background: colors.bg, color: colors.text, fontFamily: FONT_UI }}>
          <div style={{ paddingRight: 140, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16 }}>
            <div>
              <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: '0.06em', color: colors.textFaint, textTransform: 'uppercase' }}>{T.mixTrainer.game4FullMixPlanningGame.entrenamientoPlanificarUnaMezcla}</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 2 }}>{T.mixTrainer.game4FullMixPlanningGame.armaLaMezcla}</div>
              <div style={{ fontSize: 12, color: colors.textFaint, marginTop: 4 }}>
                {T.mixTrainer.game4FullMixPlanningGame.describiLaEstructuraDeCada}
              </div>
            </div>
            <button
              onClick={() => {
                setPlayReturnScreen('sections')
                setScreen('play')
              }}
              title={T.mixTrainer.game4FullMixPlanningGame.volverAPonerDondeEmpieza}
              style={{ flex: 'none', height: 30, padding: '0 12px', borderRadius: 6, border: `1px solid ${colors.inputBorder}`, background: 'transparent', color: colors.textDim, fontSize: 11, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit', whiteSpace: 'nowrap' }}
            >
              {T.mixTrainer.game4FullMixPlanningGame.cambiarLaMarcaDePlay}
            </button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 400px minmax(0,1fr)', gap: 36, alignItems: 'start' }}>
            {deckPanel('A', dataA, deckA, markersA)}
            <BoothMixer
              phaseLabel={sectionsPhase === 'pre-pivot' ? 'Pre-Pivot' : 'Post-Pivot'}
              onCyclePhase={() => setSectionsPhase((ph) => (ph === 'pre-pivot' ? 'post-pivot' : 'pre-pivot'))}
              trackAName={dataA.def.name}
              trackBName={dataB.def.name}
              trackASummary={summary('A')}
              trackBSummary={summary('B')}
              sectionsA={toBooth('A')}
              sectionsB={toBooth('B')}
              onSelect={selectBoothSection}
              onRemove={(_side, id) => removeSection(id)}
              onQStep={(_side, id, dir) => stepQuadratures(id, dir)}
              onLoopTap={(_side, id, seed) => tapLoop(id, seed)}
              onAdd={(side) => addSection(side, sectionsPhase)}
              connections={connections}
              onRemoveConnection={removeMatch}
              structureLabel={`A ${structural.aEffectiveQuadratures}Q · B ${structural.bEffectiveQuadratures}Q — ${structural.consistent ? 'COINCIDEN' : `DIFERENCIA ${Math.abs(structural.deltaQuadratures)}Q`}`}
              structureConsistent={structural.consistent}
              structurePct={longer > 0 ? Math.round((Math.min(structural.aEffectiveQuadratures, structural.bEffectiveQuadratures) / longer) * 100) : 0}
              messages={[
                ...missingPhases.map((phase) => T.mixTrainer.game4FullMixPlanningGame.completaParaSeguir(phase === 'pre-pivot' ? T.mixTrainer.game4FullMixPlanningGame.prePivot : T.mixTrainer.game4FullMixPlanningGame.postPivot)),
                ...(hasMainLoopViolation ? [T.mixTrainer.game4FullMixPlanningGame.noSeDebeLoopearLa] : []),
              ]}
              onBack={() => setScreen('close')}
              onContinue={() => setScreen('plan-complete')}
              onMemoryTest={() => (memory ? setScreen('mix-map') : startMemoryTest())}
              memoryTestLabel={memory ? T.mixTrainer.game4FullMixPlanningGame.seguirLaPruebaDeMemoria : T.mixTrainer.game4FullMixPlanningGame.pruebaDeMemoria}
              continueDisabled={missingPhases.length > 0}
            />
            {deckPanel('B', dataB, deckB, markersB)}
          </div>
          {guidance.showMemoryCues && <CueLegend />}
        </div>
      )
    }

    return (
      <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui' }}>
        <h3>{title}</h3>
        <p style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>{instruction}</p>

        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 480px' }}>
            <CDJScreen deck={deckA} mode="threeBand" isMaster minimal markers={markersA} onOverviewPointer={pointerA ? (f, phase) => (phase === 'down' || phase === 'move') && pointerA(f) : undefined} />
          </div>
          <div style={{ flex: '1 1 480px' }}>
            <CDJScreen deck={deckB} mode="threeBand" isMaster={false} minimal markers={markersB} onOverviewPointer={pointerB ? (f, phase) => (phase === 'down' || phase === 'move') && pointerB(f) : undefined} />
          </div>
        </div>
        {!reconstructing && guidance.showMemoryCues && <CueLegend />}

        {/* §2 (this revision): Back navigation. Only ever changes `screen` -
            never resets pivots/play/close/sections/loops/matches/memory
            draft. All that data already lives in `plan`/`activePlan`/
            `mixSteps`, untouched by a screen change alone. */}
        {screen === 'pivot' && (
          <button onClick={confirmPivot} disabled={!pendingPivotA || !pendingPivotB} style={{ marginTop: 14, padding: '9px 16px', background: 'oklch(0.60 0.135 280)', color: 'oklch(0.98 0.01 280)', border: 'none', fontWeight: 700 }}>
            {T.mixTrainer.game4FullMixPlanningGame.confirmarPivot}
          </button>
        )}
        {screen === 'play' && (
          <>
            <div style={{ marginTop: 12, display: 'flex', gap: 10, alignItems: 'center' }}>
              <button onClick={() => setScreen(playReturnScreen === 'sections' ? 'sections' : 'pivot')}>{T.mixTrainer.game4FullMixPlanningGame.volver}</button>
              <label>
                {T.mixTrainer.game4FullMixPlanningGame.playPivot2}
                <input type="number" step={0.5} value={statedQ} onChange={(e) => setStatedQ(e.target.value)} style={{ width: 70, marginLeft: 6 }} />{T.mixTrainer.game4FullMixPlanningGame.cuadraturas}
              </label>
              <button onClick={submitPlay} disabled={playRawClick == null || statedQ.trim() === ''}>
                {T.mixTrainer.game4FullMixPlanningGame.enviar}
              </button>
            </div>
            {playResult && (
              <div style={{ marginTop: 10, fontSize: 13 }}>
                {T.mixTrainer.game4FullMixPlanningGame.puntoDePlay2}<strong>{classifyPlayTolerance(playResult.errorBeats) === 'ACCEPTABLE' ? 'aceptable' : 'mal'}</strong>
                <br />
                {T.mixTrainer.game4FullMixPlanningGame.error}{formatPlayError(playResult.errorBeats)}
                {statedResult && (
                  <div>
                    {T.mixTrainer.game4FullMixPlanningGame.cuadraturasDeclaradas}<strong>{statedResult.correct ? 'correcto' : 'incorrecto'}</strong>{T.mixTrainer.game4FullMixPlanningGame.diferencia}{statedResult.deltaQuadratures}{T.mixTrainer.game4FullMixPlanningGame.qIdeal}{ideal?.quadraturesToPivot}{T.mixTrainer.game4FullMixPlanningGame.q2}
                  </div>
                )}
                <button onClick={() => setScreen(playReturnScreen)} style={{ marginTop: 10, display: 'block' }}>
                  {playReturnScreen === 'sections' ? T.mixTrainer.game4FullMixPlanningGame.volverALasSecciones : T.mixTrainer.game4FullMixPlanningGame.seguirConElCierre}
                </button>
              </div>
            )}
          </>
        )}
        {screen === 'close' && (
          <div style={{ marginTop: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
            <button onClick={() => setScreen('play')}>{T.mixTrainer.game4FullMixPlanningGame.volver}</button>
            <button onClick={confirmClose} disabled={!pendingClose} style={{ padding: '9px 16px', background: 'oklch(0.60 0.135 280)', color: 'oklch(0.98 0.01 280)', border: 'none', fontWeight: 700 }}>
              {T.mixTrainer.game4FullMixPlanningGame.confirmarElCierreDeA(guidance.showQuadratureGuides && pendingClose ? ` (${halfQuadratureIndexToLabel(pendingClose.beatIndex / 16)})` : '')}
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
      <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui', maxWidth: 640 }}>
        <h2>{T.mixTrainer.game4FullMixPlanningGame.planCompleto}</h2>
        <p style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
          {T.mixTrainer.game4FullMixPlanningGame.opcionalReconstruiTuPlanDe}
        </p>
        <div style={{ display: 'flex', gap: 12, marginTop: 16 }}>
          <button onClick={() => setScreen('sections')} style={{ padding: '10px 18px' }}>
            {T.mixTrainer.game4FullMixPlanningGame.volver}
          </button>
          {/* §2 (this revision): if a Memory Test draft already exists
              (the user went Mix Map -> Back -> here), resume it in place
              rather than restarting - startMemoryTest() would otherwise
              wipe `mixSteps` and re-snapshot `plan` into a fresh
              `memory.original`, discarding the in-progress draft. */}
          <button onClick={() => (memory ? setScreen('mix-map') : startMemoryTest())} style={{ padding: '10px 18px' }}>
            {memory ? T.mixTrainer.game4FullMixPlanningGame.seguirLaPruebaDeMemoria : T.mixTrainer.game4FullMixPlanningGame.empezarLaPruebaDeMemoria}
          </button>
          <button onClick={goToFinalValidation} style={{ padding: '10px 18px', background: 'oklch(0.60 0.135 280)', color: 'oklch(0.98 0.01 280)', border: 'none', fontWeight: 700 }}>
            {T.mixTrainer.game4FullMixPlanningGame.irALaValidacionFinal}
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
            setMixMapError(T.mixTrainer.game4FullMixPlanningGame.pasoDeMezclaElTema(side))
            return
          }
          for (const ref of refs) {
            const order = Number(ref.orderText.trim())
            if (!Number.isInteger(order) || order <= 0) {
              setMixMapError(T.mixTrainer.game4FullMixPlanningGame.pasoDeMezclaElOrden(side))
              return
            }
            if (!validateSectionQuadratureInput(ref.quadraturesText).valid) {
              setMixMapError(T.mixTrainer.game4FullMixPlanningGame.pasoDeMezclaLaSeccion2(ref.orderText.trim() || '?', side))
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
            setMixMapError(T.mixTrainer.game4FullMixPlanningGame.pasoDeMezclaLaSeccion(side))
            return
          }
          const countNum = Number(countText.trim())
          if (!Number.isInteger(countNum) || countNum < 0) {
            setMixMapError(T.mixTrainer.game4FullMixPlanningGame.pasoDeMezclaLasRepeticiones)
            return
          }
          const baseQ = Number(targetRef.quadraturesText.trim())
          if (!validateLoopLengthInput(lengthText, baseQ).valid) {
            setMixMapError(T.mixTrainer.game4FullMixPlanningGame.pasoDeMezclaElLargo)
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
        if (c) setMixMapError(T.mixTrainer.game4FullMixPlanningGame.laSeccionTieneQueNo(c.track, c.order, c.reason === 'duration' ? 'duraciones' : 'loops'))
        return
      }

      setMixMapError(null)
      setMemory((m) => (m ? { ...m, reconstruction: { ...m.reconstruction, sections: decomposition.sections, matches: decomposition.matches } } : m))
      setScreen('reveal')
    }

    function renderSectionRefRow(step: MixStepDraft, side: TrackSide, ref: MixStepSectionRefDraft, removable: boolean) {
      return (
        <div key={ref.id} style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
          <span style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.seccion2}</span>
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
          <span style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.q}</span>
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
          <div style={{ fontSize: 11, fontWeight: 700, color: 'oklch(0.68 0.01 250)', marginBottom: 6 }}>{T.mixTrainer.game4FullMixPlanningGame.tema3(side)}</div>
          {refs.map((ref) => renderSectionRefRow(step, side, ref, refs.length > 1))}
          <button onClick={() => addSectionRef(step.id, side)} style={{ fontSize: 11.5 }}>
            {T.mixTrainer.game4FullMixPlanningGame.agregarSeccion(side)}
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
            <span style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.sinExtension}</span>
            <button onClick={() => addLoop(step.id)} style={{ fontSize: 11.5 }}>
              {T.mixTrainer.game4FullMixPlanningGame.agregarLoop}
            </button>
          </div>
        )
      }
      const { side, sectionOrderText, lengthText, countText } = step.loop
      const refsOnSide = side === 'A' ? step.aRefs : step.bRefs
      return (
        <div style={{ marginTop: 10, background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 6, padding: 10 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: 'oklch(0.68 0.01 250)', marginBottom: 6 }}>{T.mixTrainer.game4FullMixPlanningGame.loop}</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <label style={{ fontSize: 12 }}>
              {T.mixTrainer.game4FullMixPlanningGame.tema2}
              <select value={side} onChange={(e) => updateLoop(step.id, 'side', e.target.value)} style={{ marginLeft: 6 }}>
                <option value="A">{T.mixTrainer.game4FullMixPlanningGame.a}</option>
                <option value="B">{T.mixTrainer.game4FullMixPlanningGame.b}</option>
              </select>
            </label>
            <label style={{ fontSize: 12 }}>
              {T.mixTrainer.game4FullMixPlanningGame.seccion2}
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
              {T.mixTrainer.game4FullMixPlanningGame.largo}<input type="text" inputMode="decimal" value={lengthText} onChange={(e) => updateLoop(step.id, 'lengthText', e.target.value)} style={{ width: 40, marginLeft: 6 }} />{T.mixTrainer.game4FullMixPlanningGame.q}
            </label>
            <label style={{ fontSize: 12 }}>
              {T.mixTrainer.game4FullMixPlanningGame.repeticiones}<input type="text" inputMode="numeric" value={countText} onChange={(e) => updateLoop(step.id, 'countText', e.target.value)} style={{ width: 36, marginLeft: 6 }} />
            </label>
            <button onClick={() => removeLoop(step.id)} style={{ fontSize: 11.5 }}>
              {T.mixTrainer.game4FullMixPlanningGame.quitarLoop}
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
        <div style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 6, padding: 14, marginBottom: 10 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <div style={{ fontSize: 13, fontWeight: 700 }}>{T.mixTrainer.game4FullMixPlanningGame.pasoDeMezcla(index + 1)}</div>
            <button onClick={() => removeMixStep(step.id)} style={{ fontSize: 11.5 }}>
              {T.mixTrainer.game4FullMixPlanningGame.quitarPaso}
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
            {renderStepSide(step, 'A')}
            <div style={{ fontSize: 18, color: 'oklch(0.68 0.01 250)', marginTop: 22 }}>↔</div>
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
              {i < steps.length - 1 && <div style={{ textAlign: 'center', color: 'oklch(0.68 0.01 250)', margin: '2px 0 10px' }}>↓</div>}
            </div>
          ))}
          <button onClick={() => addMixStep(phase)} style={{ padding: '8px 14px' }}>
            {T.mixTrainer.game4FullMixPlanningGame.agregarPasoDeMezcla}
          </button>
        </div>
      )
    }

    return (
      <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui', maxWidth: 760 }}>
        <h2>{T.mixTrainer.game4FullMixPlanningGame.reconstruiTuMezclaDeMemoria}</h2>
        <p style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
          {T.mixTrainer.game4FullMixPlanningGame.sinFormasDeOndaMarcas}
        </p>

        {renderPhaseChain('pre-pivot', T.mixTrainer.game4FullMixPlanningGame.prePivot)}
        {renderPhaseChain('post-pivot', T.mixTrainer.game4FullMixPlanningGame.postPivot)}

        {mixMapError && <div style={{ color: 'oklch(0.72 0.12 25)', marginTop: 16, fontSize: 12.5 }}>{mixMapError}</div>}

        {/* §2 (this revision): Back never resets the draft - `mixSteps` is
            untouched by a screen change alone, so returning here via
            "Resume Memory Test" on Plan Complete picks up exactly where
            this left off. */}
        <div style={{ marginTop: 24, display: 'flex', gap: 10 }}>
          <button onClick={() => setScreen('plan-complete')} style={{ padding: '10px 18px' }}>
            {T.mixTrainer.game4FullMixPlanningGame.volver}
          </button>
          <button onClick={finishMemoryTest} style={{ padding: '10px 18px', background: 'oklch(0.60 0.135 280)', color: 'oklch(0.98 0.01 280)', border: 'none', fontWeight: 700 }}>
            {T.mixTrainer.game4FullMixPlanningGame.terminarLaPruebaDeMemoria}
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
      ? computeIdealLaunch(dataA.halfQuadratureGrid.positions[plan.pivotAHalfQIndex] as HalfQuadraturePosition, dataB.halfQuadratureGrid.positions[plan.pivotBHalfQIndex] as HalfQuadraturePosition, dataA.halfQuadratureGrid)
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
    { label: T.mixTrainer.game4FullMixPlanningGame.aPrePivot, track: 'A', phase: 'pre-pivot', data: dataA, start: launchIndexA, end: pivotA },
    { label: T.mixTrainer.game4FullMixPlanningGame.bPrePivot, track: 'B', phase: 'pre-pivot', data: dataB, start: 0, end: pivotB },
    // Corrected: B post-pivot is now the directly-measured window
    // (Pivot B -> Close, both on B's own grid); A post-pivot is the
    // derived one (Pivot A extended by the same step count on A's grid).
    { label: T.mixTrainer.game4FullMixPlanningGame.aPostPivot, track: 'A', phase: 'post-pivot', data: dataA, start: pivotA, end: pivotAPostEndIndex },
    { label: T.mixTrainer.game4FullMixPlanningGame.bPostPivot, track: 'B', phase: 'post-pivot', data: dataB, start: pivotB, end: closeOnB },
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
            <div>{T.mixTrainer.game4FullMixPlanningGame.seccion(s.order)}</div>
            <div style={{ color: 'oklch(0.68 0.01 250)', marginLeft: 10 }}>
              {T.mixTrainer.game4FullMixPlanningGame.baseQLoopQEfectivo(s.quadratures, displayLoopLength, s.loops, effectiveQuadratures(s))}
            </div>
          </>
        ) : (
          <div>
            {T.mixTrainer.game4FullMixPlanningGame.seccionQ(s.order, effectiveQuadratures(s))}
          </div>
        )}
      </div>
    )
  }

  function formatOccurrenceRefs(refs: OccurrenceOrderRef[]): string {
    return refs.map((r) => (r.occurrenceType === 'loop' ? T.mixTrainer.game4FullMixPlanningGame.seccionLoop(r.order, r.loopIndex) : T.mixTrainer.game4FullMixPlanningGame.seccionOriginal(r.order))).join(', ')
  }

  return (
    <div style={{ padding: 24, color: 'oklch(0.95 0.006 60)', fontFamily: 'system-ui', maxWidth: 900, fontSize: 14 }}>
      <h2>{T.mixTrainer.game4FullMixPlanningGame.resultado}</h2>
      <h2 style={{ marginTop: 0 }}>{T.mixTrainer.game4FullMixPlanningGame.validacionDelPlan}</h2>

      <h3>{T.mixTrainer.game4FullMixPlanningGame.tiempos}</h3>
      <div style={{ marginBottom: 16, lineHeight: 1.8 }}>
        <div>
          {T.mixTrainer.game4FullMixPlanningGame.puntoDePlay}
          <br />
          {playResultForPlan ? (
            <>
              <strong style={{ color: classifyPlayTolerance(playResultForPlan.errorBeats) === 'ACCEPTABLE' ? 'oklch(0.68 0.10 150)' : 'oklch(0.72 0.12 25)' }}>{classifyPlayTolerance(playResultForPlan.errorBeats) === 'ACCEPTABLE' ? T.mixTrainer.game4FullMixPlanningGame.aceptable : T.mixTrainer.game4FullMixPlanningGame.mal}</strong>
              <br />
              {formatPlayError(playResultForPlan.errorBeats)}
            </>
          ) : (
            '—'
          )}
        </div>
        <div style={{ marginTop: 10 }}>
          {T.mixTrainer.game4FullMixPlanningGame.playPivot}
          <br />
          {statedResultForPlan ? (
            <>
              <strong style={{ color: statedResultForPlan.correct ? 'oklch(0.68 0.10 150)' : 'oklch(0.72 0.12 25)' }}>{statedResultForPlan.correct ? T.mixTrainer.game4FullMixPlanningGame.correcto : T.mixTrainer.game4FullMixPlanningGame.incorrecto}</strong>
              <br />
              {plan.statedPlayToPivotQuadratures ?? '—'}{T.mixTrainer.game4FullMixPlanningGame.q}
            </>
          ) : (
            '—'
          )}
        </div>
        <div style={{ marginTop: 10 }}>
          {T.mixTrainer.game4FullMixPlanningGame.pivot}
          <br />
          {T.mixTrainer.game4FullMixPlanningGame.elegido}
        </div>
        <div style={{ marginTop: 10 }}>
          {T.mixTrainer.game4FullMixPlanningGame.close}
          <br />
          {T.mixTrainer.game4FullMixPlanningGame.elegido}
        </div>
      </div>

      <h3>{T.mixTrainer.game4FullMixPlanningGame.estructura}</h3>
      <div style={{ marginBottom: 16 }}>
        {(
          [
            { title: T.mixTrainer.game4FullMixPlanningGame.prePivot, window: preQuadratures, windowLabel: T.mixTrainer.game4FullMixPlanningGame.playPivot3, structural: preStructural, phase: 'pre-pivot' as Phase },
            { title: T.mixTrainer.game4FullMixPlanningGame.postPivot, window: postQuadratures, windowLabel: T.mixTrainer.game4FullMixPlanningGame.pivotClose, structural: postStructural, phase: 'post-pivot' as Phase },
          ] as const
        ).map(({ title, window, windowLabel, structural, phase }) => (
          <div key={title} style={{ marginBottom: 14 }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{title}</div>
            <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 6 }}>
              {T.mixTrainer.game4FullMixPlanningGame.ventanaDeTiempos}
              <br />
              {windowLabel}: {window}{T.mixTrainer.game4FullMixPlanningGame.q}
            </div>
            <div style={{ marginBottom: 2 }}>{T.mixTrainer.game4FullMixPlanningGame.temaAEfectivoQ(structural.aEffectiveQuadratures)}</div>
            <div style={{ marginBottom: 2 }}>{T.mixTrainer.game4FullMixPlanningGame.temaBEfectivoQ(structural.bEffectiveQuadratures)}</div>
            <strong style={{ color: structural.consistent ? 'oklch(0.68 0.10 150)' : 'oklch(0.72 0.12 25)' }}>
              {structural.consistent ? T.mixTrainer.game4FullMixPlanningGame.coinciden : T.mixTrainer.game4FullMixPlanningGame.diferenciaQ(Math.abs(structural.deltaQuadratures))}
            </strong>
            <div style={{ marginTop: 6, fontSize: 12.5, color: 'oklch(0.68 0.01 250)' }}>{plan.sections.filter((sec) => sec.phase === phase).map(renderSectionLine)}</div>
          </div>
        ))}
      </div>

      <div style={{ marginBottom: 16 }}>
        <div style={{ fontWeight: 700, marginBottom: 6 }}>{T.mixTrainer.game4FullMixPlanningGame.validacionDeSeccionesMusicales}</div>
        {gtWindows.map((w) => {
          const gtWindow = windowGroundTruth(w.data.groundTruth, w.data.halfQuadratureGrid, w.start, w.end)
          const entered = plan.sections.filter((s) => s.track === w.track && s.phase === w.phase)
          const comparison = compareSections(entered, gtWindow)
          const phaseLabel = w.phase === 'pre-pivot' ? T.mixTrainer.game4FullMixPlanningGame.prePivot : T.mixTrainer.game4FullMixPlanningGame.postPivot
          return (
            <div key={w.label} style={{ fontSize: 13, marginBottom: 6 }}>
              {phaseLabel}{T.mixTrainer.game4FullMixPlanningGame.tema}{w.track}:{' '}
              {comparison.status === 'NO_GROUND_TRUTH' ? (
                <span style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.esteTemaNoTieneSecciones}</span>
              ) : (
                <span style={{ color: 'oklch(0.68 0.01 250)' }}>
                  {comparison.entered.length}{T.mixTrainer.game4FullMixPlanningGame.seccionesCargadas}{comparison.groundTruth?.length ?? 0}{T.mixTrainer.game4FullMixPlanningGame.enLaReferencia}
                </span>
              )}
            </div>
          )
        })}
      </div>

      <h3 style={{ marginTop: 16 }}>{T.mixTrainer.game4FullMixPlanningGame.emparejados}</h3>
      {allLinks.length === 0 ? (
        <div>
          {unmatchedA.length}{T.mixTrainer.game4FullMixPlanningGame.aparicionesDelTemaASin2}
          <br />
          {unmatchedB.length}{T.mixTrainer.game4FullMixPlanningGame.aparicionesDelTemaBSin}
        </div>
      ) : (
        <div>
          {allLinks.map((link) => {
            const v = validateMatchLink(link, plan.sections)
            return (
              <div key={link.id} style={{ marginBottom: 10 }}>
                <div>
                  {T.mixTrainer.game4FullMixPlanningGame.aB(describeOccurrenceKeys(link.aOccurrenceKeys, plan.sections), describeOccurrenceKeys(link.bOccurrenceKeys, plan.sections))}
                </div>
                <div>
                  {T.mixTrainer.game4FullMixPlanningGame.qQ(v.aQuadratures, v.bQuadratures)}
                </div>
                <strong style={{ color: v.consistent ? 'oklch(0.68 0.10 150)' : 'oklch(0.72 0.12 25)' }}>{v.consistent ? T.mixTrainer.game4FullMixPlanningGame.coinciden : T.mixTrainer.game4FullMixPlanningGame.noCoinciden}</strong>
              </div>
            )
          })}
          {(unmatchedA.length > 0 || unmatchedB.length > 0) && (
            <div style={{ marginTop: 6, color: 'oklch(0.68 0.01 250)' }}>
              {T.mixTrainer.game4FullMixPlanningGame.aparicionesDelTemaASin(unmatchedA.length, unmatchedB.length)}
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
            const loopText = snap.loop ? T.mixTrainer.game4FullMixPlanningGame.loopQ(snap.loop.track, snap.loop.order, snap.loop.loopLengthQuadratures, snap.loop.loops) : T.mixTrainer.game4FullMixPlanningGame.sinExtension
            return (
              <>
                <div>
                  {formatOccurrenceRefs(snap.aRefs) || '—'} ↔ {formatOccurrenceRefs(snap.bRefs) || '—'}
                </div>
                <div style={{ color: 'oklch(0.68 0.01 250)' }}>{loopText}</div>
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
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>{T.mixTrainer.game4FullMixPlanningGame.pasoDeMezcla(index + 1)}</div>
                  <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                    <div style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.original}</div>
                    {c.original && describeMixStepSnapshot(c.original)}
                  </div>
                  <strong style={{ color: 'oklch(0.72 0.12 25)' }}>{T.mixTrainer.game4FullMixPlanningGame.pasoOlvidado}</strong>
                </div>
              )
            }
            if (c.presence === 'EXTRA_MIX_STEP') {
              return (
                <div key={index} style={{ marginBottom: 14 }}>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>{T.mixTrainer.game4FullMixPlanningGame.pasoDeMezcla(index + 1)}</div>
                  <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                    <div style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.memoria}</div>
                    {c.memory && describeMixStepSnapshot(c.memory)}
                  </div>
                  <strong style={{ color: 'oklch(0.72 0.12 25)' }}>{T.mixTrainer.game4FullMixPlanningGame.pasoDeMas}</strong>
                </div>
              )
            }
            if (c.issues.length === 0) {
              return (
                <div key={index} style={{ marginBottom: 14 }}>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>{T.mixTrainer.game4FullMixPlanningGame.pasoDeMezcla(index + 1)}</div>
                  <strong style={{ color: 'oklch(0.68 0.10 150)' }}>{T.mixTrainer.game4FullMixPlanningGame.recordado}</strong>
                </div>
              )
            }
            return (
              <div key={index} style={{ marginBottom: 14 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>{T.mixTrainer.game4FullMixPlanningGame.pasoDeMezcla(index + 1)}</div>
                <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                  <div style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.original}</div>
                  {c.original && describeMixStepSnapshot(c.original)}
                </div>
                <div style={{ fontSize: 12.5, marginBottom: 4 }}>
                  <div style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.memoria}</div>
                  {c.memory && describeMixStepSnapshot(c.memory)}
                </div>
                <div style={{ fontSize: 12.5, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game4FullMixPlanningGame.diferencias}</div>
                <ul style={{ margin: '2px 0 0 18px', padding: 0 }}>
                  {c.issues.map((issue) => (
                    <li key={issue} style={{ color: 'oklch(0.72 0.12 25)', fontWeight: 700, fontSize: 12.5 }}>
                      {ISSUE_TEXT[issue]}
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
                {comparisons.length === 0 ? <div style={{ color: 'oklch(0.68 0.01 250)', fontSize: 12.5 }}>{T.mixTrainer.game4FullMixPlanningGame.elPlanOriginalNoTiene}</div> : comparisons.map((c, i) => renderMixStepEntry(c, i))}
                {unmatched.length > 0 && (
                  <div style={{ marginTop: 10 }}>
                    <div style={{ fontWeight: 700, fontSize: 12.5 }}>{T.mixTrainer.game4FullMixPlanningGame.seccionesSinEmparejar}</div>
                    {unmatched.map((s) => (
                      <div key={s.id} style={{ fontSize: 12.5, color: 'oklch(0.68 0.01 250)' }}>
                        {T.mixTrainer.game4FullMixPlanningGame.temaSeccion(s.track, s.order)}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          }
          return (
            <>
              <h2 style={{ marginTop: 30 }}>{T.mixTrainer.game4FullMixPlanningGame.precisionDeLaMemoria}</h2>
              <p style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
                {T.mixTrainer.game4FullMixPlanningGame.decisionPorDecisionComoReconstruis}
              </p>
              {renderPhaseSection(T.mixTrainer.game4FullMixPlanningGame.prePivot, memPreMixSteps, 'pre-pivot')}
              {renderPhaseSection(T.mixTrainer.game4FullMixPlanningGame.postPivot, memPostMixSteps, 'post-pivot')}
            </>
          )
        })()}

      {/* §2 (this revision): a reasonable previous screen - Plan Complete,
          where the user can re-choose Memory Test/Final Validation, or
          continue on to Back to Menu below. Nothing is reset by going
          back here; `plan`/`memory` are untouched. */}
      <button onClick={() => setScreen('plan-complete')} style={{ marginTop: 20, padding: '9px 16px', marginRight: 10 }}>
        {T.mixTrainer.game4FullMixPlanningGame.volver}
      </button>
      <button onClick={() => setScreen('menu')} style={{ marginTop: 20, padding: '9px 16px' }}>
        {T.mixTrainer.game4FullMixPlanningGame.volverAlMenu}
      </button>
    </div>
  )
}
