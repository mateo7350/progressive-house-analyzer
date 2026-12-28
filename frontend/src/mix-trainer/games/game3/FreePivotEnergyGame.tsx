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
import { realDeck } from '../../shared/deckState'
import { T } from '../../../texts'
import { waveMarker, colors } from '../../../app/theme'
import Verdict from '../../shared/Verdict'
import { Notice } from '../../../app/Notice'
import { Select } from '../../../app/ui/Select'
import { Button } from '../../../app/ui/Button'
import GameFrame, { Choices, Status } from '../../shared/GameFrame'
import { useClock, useMarkKeys } from '../../shared/frameHooks'

const t = T.mixTrainer.game3FreePivotEnergyGame
const frame = T.mixTrainer.frame

type Screen = 'menu' | 'loading' | 'pivot-a' | 'pivot-b' | 'select-launch' | 'reveal'

// Same marker vocabulary Game 2 established: green dashed = a confirmed
// structural pivot, white solid = the in-progress selection, magenta
// solid+glow = the revealed ideal launch. No new marker styles.
const PIVOT_COLOR = waveMarker.pivot
const SELECTION_COLOR = waveMarker.position
const IDEAL_COLOR = waveMarker.ideal

interface TrackData {
  trackId: string
  real: RealTrackWaveform
  halfGrid: HalfQuadratureGrid
  beatGrid: BeatGrid
  bpm: number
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

  // Answer timer - only ticks during phase 3 ('select-launch').
  useClock(screen === 'select-launch' && active, screen, () => {
    setTimeLeft((left) => {
      const next = left - 0.1
      if (next <= 0) {
        setTimedOut(true)
        finishRound(null)
        return 0
      }
      return next
    })
  })

  async function startGame() {
    setMenuError(null)
    if (!trackAId || !trackBId) return
    if (trackAId === trackBId) {
      setMenuError(T.mixTrainer.game3FreePivotEnergyGame.elegiDosTemasDistintosPara)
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
      setMenuError(T.mixTrainer.game3FreePivotEnergyGame.noSePudieronCargarLos)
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

  /** One position to the side of the mark: half a quadrature for a pivot, one beat for the launch (Shift: more). */
  function stepMark(direction: 1 | -1, big: boolean) {
    const s = stateRef.current
    const move = (length: number, at: number, step: number) => Math.max(0, Math.min(length - 1, at < 0 ? 0 : at + direction * step))
    if (screen === 'pivot-a' || screen === 'pivot-b') {
      const a = screen === 'pivot-a'
      const data = a ? s.dataA : s.dataB
      if (!data) return
      const list = a ? data.halfGrid.positions.filter(isPivotACandidate) : data.halfGrid.positions
      const current = a ? s.pivotA : s.pivotB
      const next = list[move(list.length, current ? list.findIndex((p) => p.beatIndex === current.beatIndex) : -1, big ? 2 : 1)]
      if (next) (a ? setPivotA : setPivotB)(next)
      return
    }
    if (!s.dataA) return
    const times = s.dataA.beatGrid.beatTimesSeconds
    const at = s.selectedLaunchBeatTimeSeconds == null ? -1 : times.indexOf(s.selectedLaunchBeatTimeSeconds)
    setSelectedLaunchBeatTimeSeconds(times[move(times.length, at, big ? 16 : 1)] ?? null)
  }

  const marking = screen === 'pivot-a' || screen === 'pivot-b' || screen === 'select-launch'
  useMarkKeys(marking && active, stepMark, () => (screen === 'pivot-a' ? confirmPivotA() : screen === 'pivot-b' ? confirmPivotB() : submitAnswer()))

  const idealLaunch = dataA && pivotA && pivotB ? computeIdealLaunchFromBeatIndex(pivotA, pivotB, dataA.halfGrid) : null

  const deckA = dataA ? realDeck(dataA.real, dataA.beatGrid.beatTimesSeconds, pivotA?.timeSeconds ?? 0) : null
  const deckB = dataB ? realDeck(dataB.real, dataB.beatGrid.beatTimesSeconds, pivotB?.timeSeconds ?? 0) : null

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

  const DIRECTION: Record<string, string> = { RISE: t.sube, DROP: t.baja, NEUTRAL: t.igual }
  const signed = (value: number) => (value >= 0 ? '+' : '') + value.toFixed(1).replace('.', ',')
  const plain = (value: number) => value.toFixed(1).replace('.', ',')

  if (screen === 'menu' || screen === 'loading') {
    const picker = (label: string, value: string, onChange: (id: string) => void) => (
      <div style={{ flex: '1 1 250px', minWidth: 0 }}>
        <div className="pha-game-label">{label}</div>
        <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} style={{ width: '100%' }}>
          {(eligibleTracks ?? []).map((track) => (
            <option key={track.id} value={track.id}>
              {track.name} — {artistLabel(track.artist)}
            </option>
          ))}
        </Select>
      </div>
    )
    return (
      <GameFrame title={t.pivotLibre} width={620}>
        <div className="pha-game-card">
          {screen === 'loading' && <div style={{ color: colors.textDim, fontSize: 13 }}>{t.cargandoLosDosTemas}</div>}
          {screen === 'menu' && (
            <>
              <div style={{ fontSize: 13, color: colors.textDim, marginBottom: 20, lineHeight: 1.5 }}>{t.elegiVos}</div>
              {eligibleTracks === null && <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 20 }}>{t.cargandoTemas}</div>}
              {eligibleTracks !== null && eligibleTracks.length < 2 && <div style={{ fontSize: 12.5, marginBottom: 20 }}>{t.noHaySuficientesTemasQue}</div>}
              {eligibleTracks !== null && eligibleTracks.length >= 2 && (
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
                  {picker(t.trackA, trackAId, setTrackAId)}
                  {picker(t.trackB, trackBId, setTrackBId)}
                </div>
              )}
              <Choices label={t.tiempoParaLanzar} options={TIMER_OPTIONS_SECONDS} value={timerSeconds} onChange={setTimerSeconds} format={(s) => frame.s(String(s))} />
              <Choices label={frame.margen} options={VALID_WINDOW_OPTIONS_BEATS} value={validWindowBeats} onChange={setValidWindowBeats} format={(b) => (b === 0 ? frame.exacto : frame.pulsos(b))} />
              {menuError && <Notice kind="error" style={{ fontSize: 12, marginBottom: 12 }}>{menuError}</Notice>}
              <Button onClick={startGame} disabled={!trackAId || !trackBId} kind="primary">{frame.empezar}</Button>
            </>
          )}
        </div>
      </GameFrame>
    )
  }

  const step = screen === 'pivot-a' ? 1 : screen === 'pivot-b' ? 2 : 3
  const stepName = { 'pivot-a': t.elegiElPivotA, 'pivot-b': t.elegiElPivotB, 'select-launch': t.elLanzamiento, reveal: t.resultado }[screen]
  const pointerA = screen === 'pivot-a' ? handlePivotAPointer : screen === 'select-launch' ? handleLaunchPointer : undefined

  return (
    <GameFrame title={t.pivotLibre} width={1500}>
      {deckA && deckB && (
        <>
          <Status time={screen === 'select-launch' ? timeLeft : null} total={timerSeconds} low={3}>
            {screen !== 'reveal' && <span className="pha-game-count">{t.fase(step)}</span>}
            <span style={{ fontSize: 14, fontWeight: 700 }}>{stepName}</span>
          </Status>

          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 20 }}>
            <div style={{ flex: '1 1 600px', minWidth: 0 }}>
              <CDJScreen deck={deckA} mode="threeBand" isMaster markers={markersA} minimal onOverviewPointer={pointerA} />
            </div>
            <div style={{ flex: '1 1 600px', minWidth: 0 }}>
              <CDJScreen deck={deckB} mode="threeBand" isMaster={false} markers={markersB} minimal onOverviewPointer={screen === 'pivot-b' ? handlePivotBPointer : undefined} />
            </div>
          </div>

          {screen !== 'reveal' && (
            <div className="pha-game-result">
              <span style={{ fontWeight: 600, color: colors.textDim }}>{screen === 'pivot-a' ? t.tocaA : screen === 'pivot-b' ? t.tocaB : t.tocaLanzamiento}</span>
              {screen === 'pivot-a' && <Button onClick={confirmPivotA} disabled={!pivotA} kind="primary">{t.confirmarPivotA}</Button>}
              {screen === 'pivot-b' && <Button onClick={confirmPivotB} disabled={!pivotB} kind="primary">{t.confirmarPivotB}</Button>}
              {screen === 'select-launch' && <Button onClick={submitAnswer} disabled={selectedLaunchBeatTimeSeconds == null} kind="primary">{t.lanzarAca}</Button>}
            </div>
          )}

          {screen === 'reveal' && (
            <div data-gameover>
              <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', justifyContent: 'center', marginBottom: 16 }}>
                <div className="pha-game-card" style={{ flex: '1 1 280px', maxWidth: 420, padding: 16, fontSize: 12.5, lineHeight: 1.8 }}>
                  <div className="pha-game-label">{t.tiempo}</div>
                  {timedOut || !result ? (
                    <Verdict ok={false}>{t.sinTiempoNoLanzasteA}</Verdict>
                  ) : (
                    <>
                      <div style={{ fontSize: 14, fontWeight: 700 }}><Verdict ok={!!lastResultValid}>{lastResultValid ? t.validoBeat(validWindowBeats) : t.fueraDeToleranciaBeat(validWindowBeats)}</Verdict></div>
                      {Math.round(Math.abs(result.errorBeats)) > 0 && <div>{T.mixTrainer.game2PivotMatchGame.lanzaste(Math.round(Math.abs(result.errorBeats)), result.errorBeats < 0)}</div>}
                      <div style={{ color: colors.textDim }}>{t.lanzamientoIdeal}{idealLaunch && frame.s(plain(idealLaunch.timeSeconds))}</div>
                      <div style={{ color: colors.textDim }}>{t.tuLanzamiento}{frame.s(plain(result.snappedBeatTimeSeconds))}</div>
                    </>
                  )}
                </div>
                <div className="pha-game-card" style={{ flex: '1 1 280px', maxWidth: 420, padding: 16, fontSize: 12.5, lineHeight: 1.8 }}>
                  <div className="pha-game-label">{t.energia}</div>
                  {!energyResult || energyResult.direction === 'UNAVAILABLE' ? (
                    <div style={{ color: colors.textFaint }}>{t.sinDatosDeEnergia}</div>
                  ) : (
                    <>
                      <div style={{ fontSize: 14, fontWeight: 700 }}>{DIRECTION[energyResult.direction]}</div>
                      <div style={{ color: colors.textDim }}>{t.aAntes}{t.dbfs(plain(energyResult.beforeDbfs!))}</div>
                      <div style={{ color: colors.textDim }}>{t.bDespues}{t.dbfs(plain(energyResult.afterDbfs!))}</div>
                      <div style={{ color: colors.textDim }}>{t.diferencia}{t.db(signed(energyResult.deltaDb!))}</div>
                    </>
                  )}
                </div>
              </div>
              <div className="pha-game-result">
                <Button onClick={newRound} kind="primary">{t.otraRonda}</Button>
                <Button onClick={() => setScreen('menu')}>{t.cambiarTracks}</Button>
              </div>
            </div>
          )}
        </>
      )}
    </GameFrame>
  )
}
