// GAME 3: FREE PIVOT / ENERGY CONTINUITY - main UI.
//
// Track A and Track B are shown side by side using the SAME CDJScreen
// component as Game 1/Game 2 - no new waveform renderer, no new marker
// style beyond what Game 2 already added (solid/glow) to the shared Marker
// type. The only functional wiring is CDJScreen's existing
// `onOverviewPointer` prop, reused exactly as Game 2 already established it.
//
// FLOW (confirmed):
//   Phase 1 'pivot-a'      - click/drag on Track A's overview, snap to the
//                            nearest real HALF-QUADRATURE position (16
//                            beats / 4 bars - either a quadrature start or
//                            its midpoint), not a plain beat.
//   Phase 2 'pivot-b'      - same, on Track B's overview.
//   Phase 3 'select-launch'- click/drag on Track A's overview again, this
//                            time snapping to the nearest real BEAT - this
//                            phase is a direct reuse of Game 2's launch
//                            mechanic (same snapToNearestBeat/classifyClick,
//                            same two-step select-then-ENVIAR pattern). The
//                            answer timer only runs during this phase -
//                            there is no "correct" pivot to race against in
//                            phases 1/2, so timing them would be arbitrary.
//   Phase 4 'reveal'       - shows TIMING (reusing Game 2's engine
//                            verbatim) and ENERGY CONTINUITY (new, see
//                            freePivotEnergyEngine.ts) side by side.
//
// No score/high-score system exists for this game - the spec for GAME 3
// never defines a pass/fail or point value for a freely-chosen pivot pair,
// unlike Game 2's PSSI-anchored questions. This is a deliberate choice, not
// an oversight: inventing scoring semantics that weren't specified would
// violate the same "don't invent thresholds/rules" principle the spec
// applies to ENERGY CONTINUITY's categories.
import { artistLabel } from '../../../app/trackLabel'
import { useEffect, useRef, useState } from 'react'
import { loadRealTrackWaveform, type RealTrackWaveform } from '../../../data/realWaveformData'
import { loadEligibleTracks, pickTwoDistinct, type EligibleTrack } from '../../shared/gameData'
import { loadBeatGrid } from '../../shared/beatGridData'
import { loadHalfQuadratureGrid, type HalfQuadratureGrid } from '../../../data/halfQuadratureGridData'
import { classifyClick, DEFAULT_TIMER_SECONDS, DEFAULT_VALID_WINDOW_BEATS, isWithinValidWindow, snapToNearestBeat, TIMER_OPTIONS_SECONDS, VALID_WINDOW_OPTIONS_BEATS } from '../game2/pivotMatchEngine'
import { computeEnergyContinuity, computeIdealLaunchFromBeatIndex, findNearestHalfQuadraturePosition, isPivotACandidate, type EnergyContinuityResult, type FreePivot } from './freePivotEnergyEngine'
import type { BeatGrid, PivotMatchResult } from '../../shared/pivotMatchTypes'
import type { Marker } from '../../../dj-ui/markers'
import CDJScreen from '../../../dj-ui/CDJScreen'
import { TRACKS, makeDeckState, type DeckState } from '../../../dj-ui/mockData'

type Screen = 'menu' | 'loading' | 'pivot-a' | 'pivot-b' | 'select-launch' | 'reveal'

// Same marker vocabulary Game 2 established: green dashed = a confirmed
// structural pivot, white solid = the in-progress selection, magenta
// solid+glow = the revealed ideal launch. No new marker styles.
const PIVOT_COLOR = '#22ff66'
const SELECTION_COLOR = '#ffffff'
const IDEAL_COLOR = '#ff36e0'

interface TrackData {
  trackId: string
  real: RealTrackWaveform
  halfGrid: HalfQuadratureGrid
  beatGrid: BeatGrid
  bpm: number
}

function buildDeck(real: RealTrackWaveform, trackId: string, atTimeSeconds: number): DeckState {
  const trackIndex = Math.max(0, TRACKS.findIndex((t) => t.id === trackId))
  const base = makeDeckState(trackIndex, 'threeBand', 0)
  return {
    ...base,
    real,
    trackName: real.meta.title,
    artist: real.meta.artist,
    bpm: real.meta.bpm,
    key: real.meta.key,
    durationSeconds: real.meta.durationSeconds,
    currentTime: atTimeSeconds,
  }
}

interface Props {
  active?: boolean
}

export default function FreePivotEnergyGame({ active = true }: Props) {
  const [screen, setScreen] = useState<Screen>('menu')
  const [menuError, setMenuError] = useState<string | null>(null)

  // Live pool from the Track Registry (real Rekordbox import + ANLZ +
  // analysis READY) - never a hardcoded list. null while loading, [] is a
  // valid "nothing eligible yet" result.
  const [eligibleTracks, setEligibleTracks] = useState<EligibleTrack[] | null>(null)
  // Randomized so A/B don't always land on the same two tracks in the same
  // order by default - players can still change either via its dropdown.
  // Empty until the eligible pool loads.
  const [trackAId, setTrackAId] = useState('')
  const [trackBId, setTrackBId] = useState('')

  useEffect(() => {
    void loadEligibleTracks().then((tracks) => {
      setEligibleTracks(tracks)
      if (tracks.length > 0) {
        const [defaultA, defaultB] = pickTwoDistinct(tracks)
        setTrackAId((current) => current || defaultA.id)
        if (tracks.length > 1) setTrackBId((current) => current || defaultB.id)
      }
    })
  }, [])
  const [timerSeconds, setTimerSeconds] = useState<number>(DEFAULT_TIMER_SECONDS)
  const [validWindowBeats, setValidWindowBeats] = useState<number>(DEFAULT_VALID_WINDOW_BEATS)

  const [dataA, setDataA] = useState<TrackData | null>(null)
  const [dataB, setDataB] = useState<TrackData | null>(null)

  const [pivotA, setPivotA] = useState<FreePivot | null>(null)
  const [pivotB, setPivotB] = useState<FreePivot | null>(null)
  const [selectedLaunchBeatTimeSeconds, setSelectedLaunchBeatTimeSeconds] = useState<number | null>(null)
  const [timeLeft, setTimeLeft] = useState(DEFAULT_TIMER_SECONDS)
  const [timedOut, setTimedOut] = useState(false)

  const [result, setResult] = useState<PivotMatchResult | null>(null)
  const [energyResult, setEnergyResult] = useState<EnergyContinuityResult | null>(null)

  const stateRef = useRef({ dataA, dataB, pivotA, pivotB, selectedLaunchBeatTimeSeconds, timerSeconds, validWindowBeats })
  stateRef.current = { dataA, dataB, pivotA, pivotB, selectedLaunchBeatTimeSeconds, timerSeconds, validWindowBeats }

  // Answer timer - only ticks during phase 3 ('select-launch'), and only
  // while this game is the active one (see MixTrainerApp's pause fix).
  useEffect(() => {
    if (screen !== 'select-launch' || !active) return
    const interval = setInterval(() => {
      setTimeLeft((t) => {
        const next = t - 0.1
        if (next <= 0) {
          setTimedOut(true)
          finishRound(null)
          return 0
        }
        return next
      })
    }, 100)
    return () => clearInterval(interval)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, active])

  async function startGame() {
    setMenuError(null)
    if (!trackAId || !trackBId) return
    if (trackAId === trackBId) {
      setMenuError('Elegí dos tracks distintos para Track A y Track B.')
      return
    }
    setScreen('loading')
    const [realA, halfGridA, beatGridA, realB, halfGridB, beatGridB] = await Promise.all([
      loadRealTrackWaveform(trackAId),
      loadHalfQuadratureGrid(trackAId),
      loadBeatGrid(trackAId),
      loadRealTrackWaveform(trackBId),
      loadHalfQuadratureGrid(trackBId),
      loadBeatGrid(trackBId),
    ])
    if (!realA || !halfGridA || !beatGridA || !realB || !halfGridB || !beatGridB) {
      setMenuError('No se pudieron cargar los datos reales completos de ambos tracks.')
      setScreen('menu')
      return
    }
    setDataA({ trackId: trackAId, real: realA, halfGrid: halfGridA, beatGrid: beatGridA, bpm: realA.meta.bpm })
    setDataB({ trackId: trackBId, real: realB, halfGrid: halfGridB, beatGrid: beatGridB, bpm: realB.meta.bpm })
    resetRoundState()
    setScreen('pivot-a')
  }

  function resetRoundState() {
    setPivotA(null)
    setPivotB(null)
    setSelectedLaunchBeatTimeSeconds(null)
    setTimedOut(false)
    setResult(null)
    setEnergyResult(null)
    setTimeLeft(stateRef.current.timerSeconds)
  }

  function newRound() {
    resetRoundState()
    setScreen('pivot-a')
  }

  // Phase 1: free Pivot A selection - snaps to the nearest real
  // half-quadrature position (16 beats), excluding the track's very first
  // position (isPivotACandidate) since Pivot A always needs a preceding
  // 16-beat window for ENERGY CONTINUITY's "before" reading.
  function handlePivotAPointer(frac: number) {
    const s = stateRef.current
    if (!s.dataA) return
    const durationA = s.dataA.real.meta.durationSeconds
    const rawTime = frac * durationA
    const snapped = findNearestHalfQuadraturePosition(s.dataA.halfGrid, rawTime, isPivotACandidate)
    if (snapped) setPivotA(snapped)
  }

  // Phase 2: free Pivot B selection - snaps to the nearest real
  // half-quadrature position on Track B (no restriction - any position,
  // including the first, is a valid Pivot B).
  function handlePivotBPointer(frac: number) {
    const s = stateRef.current
    if (!s.dataB) return
    const durationB = s.dataB.real.meta.durationSeconds
    const rawTime = frac * durationB
    const snapped = findNearestHalfQuadraturePosition(s.dataB.halfGrid, rawTime)
    if (snapped) setPivotB(snapped)
  }

  // Phase 3: launch point selection - identical mechanic to Game 2 (snap to
  // the nearest real BEAT, not a quadrature start). Never evaluated here.
  function handleLaunchPointer(frac: number) {
    const s = stateRef.current
    if (!s.dataA) return
    const durationA = s.dataA.real.meta.durationSeconds
    const rawTime = frac * durationA
    const snapped = snapToNearestBeat(s.dataA.beatGrid, rawTime)
    setSelectedLaunchBeatTimeSeconds(snapped)
  }

  function confirmPivotA() {
    if (stateRef.current.pivotA) setScreen('pivot-b')
  }

  function confirmPivotB() {
    if (stateRef.current.pivotB) setScreen('select-launch')
  }

  // Phase 4: ENVIAR - the only place TIMING is evaluated. `launchTime` is
  // null on a timeout (no selection made in time).
  function finishRound(launchTimeOverride: number | null | undefined) {
    const s = stateRef.current
    if (!s.dataA || !s.dataB || !s.pivotA || !s.pivotB) return
    const launchTime = launchTimeOverride !== undefined ? launchTimeOverride : s.selectedLaunchBeatTimeSeconds
    const idealLaunch = computeIdealLaunchFromBeatIndex(s.pivotA, s.pivotB, s.dataA.halfGrid)
    if (launchTime != null && idealLaunch) {
      const r = classifyClick(launchTime, idealLaunch.timeSeconds, s.dataA.beatGrid, s.dataA.bpm)
      setResult(r)
    } else {
      setResult(null)
    }
    const energy = computeEnergyContinuity(s.pivotA, s.pivotB)
    setEnergyResult(energy)
    setScreen('reveal')
  }

  function submitAnswer() {
    if (stateRef.current.selectedLaunchBeatTimeSeconds == null) return
    finishRound(undefined)
  }

  const idealLaunch = dataA && pivotA && pivotB ? computeIdealLaunchFromBeatIndex(pivotA, pivotB, dataA.halfGrid) : null

  const deckA = dataA ? buildDeck(dataA.real, dataA.trackId, pivotA?.timeSeconds ?? 0) : null
  const deckB = dataB ? buildDeck(dataB.real, dataB.trackId, pivotB?.timeSeconds ?? 0) : null

  const markersA: Marker[] = []
  const markersB: Marker[] = []
  if (pivotA) markersA.push({ timeSeconds: pivotA.timeSeconds, label: '', color: PIVOT_COLOR })
  if (pivotB) markersB.push({ timeSeconds: pivotB.timeSeconds, label: '', color: PIVOT_COLOR })
  if (screen === 'select-launch' && selectedLaunchBeatTimeSeconds != null) {
    markersA.push({ timeSeconds: selectedLaunchBeatTimeSeconds, label: '', color: SELECTION_COLOR, style: 'solid' })
  }
  if (screen === 'reveal') {
    if (selectedLaunchBeatTimeSeconds != null) markersA.push({ timeSeconds: selectedLaunchBeatTimeSeconds, label: '', color: SELECTION_COLOR, style: 'solid' })
    if (idealLaunch) markersA.push({ timeSeconds: idealLaunch.timeSeconds, label: '', color: IDEAL_COLOR, style: 'solid', glow: 10 })
  }

  const lastResultValid = result ? isWithinValidWindow(result.errorBeats, validWindowBeats) : null

  const BUCKET_LABEL: Record<string, string> = { exact: 'EXACT', oneBeat: '±1 BEAT', oneBar: '±1 BAR', wrong: 'WRONG' }
  const BUCKET_COLOR: Record<string, string> = { exact: 'oklch(0.68 0.10 150)', oneBeat: '#8bd450', oneBar: '#ffd166', wrong: 'oklch(0.72 0.12 25)' }
  const DIRECTION_COLOR: Record<string, string> = { RISE: '#8bd450', DROP: 'oklch(0.70 0.11 80)', NEUTRAL: 'oklch(0.68 0.01 250)', UNAVAILABLE: 'oklch(0.52 0.012 250)' }

  const phaseLabel: Record<Screen, string> = {
    menu: '',
    loading: '',
    'pivot-a': 'FASE 1 — Elegí Pivot A sobre Track A (snap a media cuadratura, 16 beats)',
    'pivot-b': 'FASE 2 — Elegí Pivot B sobre Track B (snap a media cuadratura, 16 beats)',
    'select-launch': 'FASE 3 — Elegí dónde lanzar Track B sobre Track A (snap a beat real)',
    reveal: 'RESULTADO',
  }

  return (
    <div style={{ minHeight: '100vh', background: 'oklch(0.16 0.012 250)', fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: 'oklch(0.95 0.006 60)', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 1500, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>PIVOT LIBRE Y ENERGÍA</div>
        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 20 }}>Mix Trainer — Game 3. Autosync ON. Elegí tus propios pivots y evaluá timing + continuidad de energía.</div>

        {screen === 'menu' && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24, maxWidth: 640 }}>
            {eligibleTracks === null && <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 18 }}>Cargando temas...</div>}
            {eligibleTracks !== null && eligibleTracks.length < 2 && (
              <div style={{ fontSize: 12, color: 'oklch(0.72 0.12 25)', marginBottom: 18 }}>
                No hay suficientes tracks elegibles todavía (necesitan estar importados a Rekordbox con ANLZ real).
              </div>
            )}
            {eligibleTracks !== null && eligibleTracks.length >= 2 && (
              <>
                <div style={{ marginBottom: 18 }}>
                  <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>TEMA A</div>
                  <select
                    value={trackAId}
                    onChange={(e) => setTrackAId(e.target.value)}
                    style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontSize: 13, padding: '8px 10px', borderRadius: 6, width: '100%' }}
                  >
                    {eligibleTracks.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} — {artistLabel(t.artist)}
                      </option>
                    ))}
                  </select>
                </div>

                <div style={{ marginBottom: 18 }}>
                  <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>TEMA B</div>
                  <select
                    value={trackBId}
                    onChange={(e) => setTrackBId(e.target.value)}
                    style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontSize: 13, padding: '8px 10px', borderRadius: 6, width: '100%' }}
                  >
                    {eligibleTracks.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} — {artistLabel(t.artist)}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}

            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>TIEMPO PARA EL LAUNCH (FASE 3)</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {TIMER_OPTIONS_SECONDS.map((secs) => (
                  <button
                    key={secs}
                    onClick={() => setTimerSeconds(secs)}
                    style={{
                      flex: '1 1 80px',
                      padding: '10px 8px',
                      borderRadius: 4,
                      border: '1px solid ' + (timerSeconds === secs ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                      background: timerSeconds === secs ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                      color: timerSeconds === secs ? '#fff' : 'oklch(0.68 0.01 250)',
                      fontWeight: 700,
                      fontSize: 12,
                      cursor: 'pointer',
                    }}
                  >
                    {secs}s
                  </button>
                ))}
              </div>
            </div>

            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>TOLERANCIA (VENTANA VÁLIDA)</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {VALID_WINDOW_OPTIONS_BEATS.map((beats) => (
                  <button
                    key={beats}
                    onClick={() => setValidWindowBeats(beats)}
                    style={{
                      flex: '1 1 80px',
                      padding: '10px 8px',
                      borderRadius: 4,
                      border: '1px solid ' + (validWindowBeats === beats ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                      background: validWindowBeats === beats ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                      color: validWindowBeats === beats ? '#fff' : 'oklch(0.68 0.01 250)',
                      fontWeight: 700,
                      fontSize: 12,
                      cursor: 'pointer',
                    }}
                  >
                    ±{beats} pulso
                  </button>
                ))}
              </div>
            </div>

            {menuError && <div style={{ color: 'oklch(0.72 0.12 25)', fontSize: 12, marginBottom: 12 }}>{menuError}</div>}
            <button
              onClick={startGame}
              disabled={!trackAId || !trackBId}
              style={
                trackAId && trackBId
                  ? { background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'pointer', letterSpacing: 0.5 }
                  : { background: 'oklch(0.30 0.02 250)', border: 'none', color: 'oklch(0.55 0.01 250)', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'default', letterSpacing: 0.5 }
              }
            >
              EMPEZAR
            </button>
          </div>
        )}

        {screen === 'loading' && <div style={{ color: 'oklch(0.68 0.01 250)' }}>Cargando datos reales de ambos tracks...</div>}

        {screen !== 'menu' && screen !== 'loading' && deckA && deckB && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 18 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ fontSize: 13, color: 'oklch(0.68 0.01 250)', fontWeight: 700 }}>{phaseLabel[screen]}</div>
              {screen === 'select-launch' && (
                <div style={{ fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace', fontSize: 22, fontWeight: 700, color: timeLeft <= 3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)' }}>
                  {timeLeft.toFixed(1)}s
                </div>
              )}
            </div>
            {screen === 'select-launch' && (
              <div style={{ height: 4, background: 'oklch(0.23 0.014 250)', borderRadius: 2, marginBottom: 16, overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${Math.max(0, (timeLeft / timerSeconds) * 100)}%`, background: timeLeft <= 3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)', transition: 'width 0.1s linear' }} />
              </div>
            )}

            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 16 }}>
              <div style={{ flex: '1 1 640px' }}>
                <CDJScreen
                  deck={deckA}
                  mode="threeBand"
                  isMaster
                  markers={markersA}
                  minimal
                  onOverviewPointer={screen === 'pivot-a' ? handlePivotAPointer : screen === 'select-launch' ? handleLaunchPointer : undefined}
                />
              </div>
              <div style={{ flex: '1 1 640px' }}>
                <CDJScreen deck={deckB} mode="threeBand" isMaster={false} markers={markersB} minimal onOverviewPointer={screen === 'pivot-b' ? handlePivotBPointer : undefined} />
              </div>
            </div>

            {screen === 'pivot-a' && (
              <div style={{ textAlign: 'center' }}>
                <button
                  onClick={confirmPivotA}
                  disabled={!pivotA}
                  style={{ background: pivotA ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)', border: 'none', color: pivotA ? '#fff' : 'oklch(0.52 0.012 250)', fontWeight: 700, fontSize: 13, padding: '10px 24px', borderRadius: 6, cursor: pivotA ? 'pointer' : 'not-allowed' }}
                >
                  CONFIRMAR PIVOT A
                </button>
              </div>
            )}

            {screen === 'pivot-b' && (
              <div style={{ textAlign: 'center' }}>
                <button
                  onClick={confirmPivotB}
                  disabled={!pivotB}
                  style={{ background: pivotB ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)', border: 'none', color: pivotB ? '#fff' : 'oklch(0.52 0.012 250)', fontWeight: 700, fontSize: 13, padding: '10px 24px', borderRadius: 6, cursor: pivotB ? 'pointer' : 'not-allowed' }}
                >
                  CONFIRMAR PIVOT B
                </button>
              </div>
            )}

            {screen === 'select-launch' && (
              <div style={{ textAlign: 'center' }}>
                <div style={{ fontSize: 13, color: 'oklch(0.68 0.01 250)', marginBottom: 12 }}>Click o arrastrá sobre el overview de Track A para elegir el beat de lanzamiento, luego confirmá.</div>
                <button
                  onClick={submitAnswer}
                  disabled={selectedLaunchBeatTimeSeconds == null}
                  style={{
                    background: selectedLaunchBeatTimeSeconds == null ? 'oklch(0.23 0.014 250)' : 'oklch(0.60 0.135 280)',
                    border: 'none',
                    color: selectedLaunchBeatTimeSeconds == null ? 'oklch(0.52 0.012 250)' : '#fff',
                    fontWeight: 700,
                    fontSize: 13,
                    padding: '10px 24px',
                    borderRadius: 4,
                    cursor: selectedLaunchBeatTimeSeconds == null ? 'not-allowed' : 'pointer',
                  }}
                >
                  ENVIAR
                </button>
              </div>
            )}

            {screen === 'reveal' && (
              <div>
                <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 18 }}>
                  <div style={{ flex: '1 1 320px', background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 16 }}>
                    <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: 1, color: 'oklch(0.68 0.01 250)', marginBottom: 10 }}>TIEMPOS</div>
                    {timedOut || !result ? (
                      <div style={{ color: 'oklch(0.72 0.12 25)', fontSize: 13 }}>TIMEOUT — no se envió un launch a tiempo.</div>
                    ) : (
                      <>
                        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 4 }}>
                          Lanzamiento ideal: <strong>{idealLaunch ? idealLaunch.timeSeconds.toFixed(2) : '—'}s</strong>
                        </div>
                        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 4 }}>
                          Tu launch: <strong>{result.snappedBeatTimeSeconds.toFixed(2)}s</strong>
                        </div>
                        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 8 }}>
                          Error: <strong>{result.errorBeats >= 0 ? '+' : ''}{result.errorBeats.toFixed(2)} pulsos</strong>
                        </div>
                        <div style={{ fontSize: 14, fontWeight: 700, color: BUCKET_COLOR[result.bucket] }}>{BUCKET_LABEL[result.bucket]}</div>
                        <div style={{ fontSize: 12, marginTop: 4, color: lastResultValid ? 'oklch(0.68 0.10 150)' : 'oklch(0.72 0.12 25)' }}>
                          {lastResultValid ? `VÁLIDO (±${validWindowBeats} beat)` : `FUERA DE TOLERANCIA (±${validWindowBeats} beat)`}
                        </div>
                      </>
                    )}
                  </div>

                  <div style={{ flex: '1 1 320px', background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 16 }}>
                    <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: 1, color: 'oklch(0.68 0.01 250)', marginBottom: 10 }}>CONTINUIDAD DE ENERGÍA</div>
                    {!energyResult || energyResult.direction === 'UNAVAILABLE' ? (
                      <div style={{ color: 'oklch(0.52 0.012 250)', fontSize: 13 }}>SIN DATOS DE ENERGÍA</div>
                    ) : (
                      <>
                        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 4 }}>
                          A antes: <strong>{energyResult.beforeDbfs!.toFixed(2)} dBFS</strong>
                        </div>
                        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 8 }}>
                          B después: <strong>{energyResult.afterDbfs!.toFixed(2)} dBFS</strong>
                        </div>
                        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 4 }}>DIFERENCIA:</div>
                        <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>
                          {energyResult.deltaDb! >= 0 ? '+' : ''}
                          {energyResult.deltaDb!.toFixed(2)} dB
                        </div>
                        <div style={{ fontSize: 14, fontWeight: 700, color: DIRECTION_COLOR[energyResult.direction] }}>{energyResult.direction}</div>
                      </>
                    )}
                  </div>
                </div>

                <div style={{ textAlign: 'center', display: 'flex', gap: 10, justifyContent: 'center' }}>
                  <button onClick={newRound} style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '10px 24px', borderRadius: 6, cursor: 'pointer' }}>
                    NUEVA RONDA
                  </button>
                  <button
                    onClick={() => setScreen('menu')}
                    style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontWeight: 700, fontSize: 13, padding: '10px 24px', borderRadius: 6, cursor: 'pointer' }}
                  >
                    CAMBIAR TRACKS
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
