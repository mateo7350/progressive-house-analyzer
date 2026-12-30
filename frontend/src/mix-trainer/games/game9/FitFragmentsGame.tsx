// «Encastrar fragmentos»: two of your tracks and an energy to lower, keep or raise. You mark the pivot, the play, the
// close and the fragments, then which fragment goes with which and how much it loops. The rules are encastre.js's; the
// screen reads the tracks, never writes anything.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '../../../app/ui/Button'
import { fitCssVars } from '../../../app/theme'
import { T } from '../../../texts'
import { useClock } from '../../shared/frameHooks'
import GameFrame, { Choices } from '../../shared/GameFrame'
import { PESOS, UNION, type Puntos } from './encastre'
import FitBoard, { ENERGY_ICON } from './FitBoard'
import { loadFitTracks, type FitTrack } from './fitLibrary'
import { again, evaluate, fragmentCount, marksRight, newPlay, type Play, type Result } from './fitPlay'
import FitResult, { reach, views } from './FitResult'
import { buildRounds, ENERGIES, MIXES, type FitRound } from './fitRounds'
import type { Wanted } from './fitSound'
import { useFitSound } from './useFitSound'
import './fit.css'

const t = T.mixTrainer.fitFragments
const TIMES = [0, 300, 180, 120, 60] as const
const TIME_KEY = 'mixtrainer.fitFragments.time'
const CRITERIA = Object.keys(PESOS) as (keyof Puntos)[]

function savedTime(): number {
  try {
    const saved = localStorage.getItem(TIME_KEY)
    const value = Number(saved)
    return saved !== null && (TIMES as readonly number[]).includes(value) ? value : 180
  } catch {
    return 180
  }
}

/** What one mix left, for the end of the game. */
interface Note { points: Puntos | null; total: number; top: number; topPoints: Puntos; fragments: [number, number] | null; marks: number | null }

interface Live { index: number; play: Play; result: Result | null; repeating: boolean }
const start = (index: number): Live => ({ index, play: newPlay(), result: null, repeating: false })

function Setup({ time, onTime, rounds, tracks, failed, onStart, onRetry }: { time: number; onTime: (v: number) => void; rounds: FitRound[] | null; tracks: number; failed: boolean; onStart: () => void; onRetry: () => void }) {
  const bold = (parts: string[]) => parts.map((part, i) => (i % 2 ? <b key={part}>{part}</b> : part))
  return (
    <section className="pha-game-card pha-enter">
      <div className="fit-how">
        {[t.paso1, t.paso2, t.paso3, t.paso4, t.paso5].map((parts, i) => (
          <div key={parts[0]}>
            <b aria-hidden>{i + 1}</b>
            <span>{bold(parts)}</span>
          </div>
        ))}
      </div>
      <div className="pha-game-label">{t.queSeJunta}</div>
      <div className="fit-cases">
        {ENERGIES.map((energy) => {
          const Icon = ENERGY_ICON[energy]
          const lit = UNION[energy]
          return (
            <div key={energy}>
              <h2><Icon aria-hidden />{t.energias[energy]}</h2>
              <div className="fit-mini" aria-hidden>
                {(['a', 'b'] as const).map((side, i) => [
                  <b key={side}>{side.toUpperCase()}</b>,
                  ...t.junta[energy][side].map((section) => <span key={`${side}${section}`} data-on={section === lit[i] || undefined}>{t.sections[section]}</span>),
                ])}
              </div>
              <p>{t.junta[energy].texto}</p>
            </div>
          )
        })}
      </div>
      <Choices label={t.tiempoPorMezcla} options={TIMES} value={time as (typeof TIMES)[number]} onChange={onTime} format={(v) => t.tiempos[v]!} />
      {failed ? (
        <div className="pha-game-start" role="alert">
          <span>{t.noSePudoCargar}</span>
          <Button onClick={onRetry}>{t.reintentar}</Button>
        </div>
      ) : rounds && !rounds.length ? (
        <div role="status">
          <p className="fit-explain">{t.paraJugar}</p>
          <p className="pha-game-hint">{t.tracksListos(tracks)}</p>
        </div>
      ) : (
        <div className="pha-game-start">
          <Button kind="primary" disabled={!rounds} onClick={onStart}>{t.empezar}</Button>
          <span className="pha-game-record" role="status">{rounds ? t.mezclas(rounds.length) : t.buscando}</span>
        </div>
      )}
    </section>
  )
}

function End({ notes, rounds, onAgain, onTime }: { notes: Note[]; rounds: FitRound[] | null; onAgain: () => void; onTime: () => void }) {
  const sum = (of: (n: Note) => number) => notes.reduce((a, n) => a + of(n), 0)
  const lost = CRITERIA.map((k) => [sum((n) => n.topPoints[k] - (n.points?.[k] ?? 0)), k] as const).sort((a, b) => b[0] - a[0])[0]!
  const read = notes.flatMap((n) => (n.fragments ? [n.fragments] : []))
  const marked = notes.flatMap((n) => (n.marks === null ? [] : [n.marks]))
  return (
    <section className="pha-game-card fit-final pha-enter">
      <p className="pha-game-label">{t.sacaste}</p>
      <p data-score><strong>{sum((n) => n.total)}</strong> {t.dePosibles(sum((n) => n.top))}</p>
      <p>{lost[0] > 0 ? t.dondePerdiste(t.criterios[lost[1]].toLowerCase()) : t.nadaPerdido}</p>
      {read.length > 0 && <p className="fit-explain">{t.fraMarcados(read.reduce((a, x) => a + x[0], 0), read.reduce((a, x) => a + x[1], 0))}</p>}
      {marked.length > 0 && <p className="fit-explain">{t.marcasPuestas(marked.reduce((a, x) => a + x, 0), marked.length * 4)}</p>}
      <div className="fit-bars">
        {CRITERIA.map((k) => {
          const got = sum((n) => n.points?.[k] ?? 0)
          const of = sum((n) => n.topPoints[k])
          return (
            <div key={k}>
              <span>{t.criterios[k]}</span>
              <div className="pha-game-bar"><div style={{ width: `${of ? Math.min(1, got / of) * 100 : 0}%` }} /></div>
              <span>{got} {t.deMaximo(of)}</span>
            </div>
          )
        })}
      </div>
      <div className="pha-game-start">
        <Button kind="primary" disabled={!rounds} onClick={onAgain}>{rounds ? t.otrasN(rounds.length) : t.buscando}</Button>
        <Button onClick={onTime}>{t.cambiarTiempo}</Button>
      </div>
    </section>
  )
}

export default function FitFragmentsGame() {
  const [tracks, setTracks] = useState<FitTrack[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [rounds, setRounds] = useState<FitRound[] | null>(null)
  const [next, setNext] = useState<FitRound[] | null>(null)
  const [time, setTime] = useState(savedTime)
  const [screen, setScreen] = useState<'setup' | 'play' | 'end'>('setup')
  const [live, setLive] = useState<Live>(() => start(0))
  const [notes, setNotes] = useState<Note[]>([])
  const [left, setLeft] = useState(0)
  const deadline = useRef(0)
  const now = useRef(live)
  now.current = live

  useEffect(() => {
    let alive = true
    setFailed(false)
    loadFitTracks().then(
      async (loaded) => {
        const first = await buildRounds(loaded)
        if (!alive) return
        setTracks(loaded)
        setRounds(first)
      },
      (error: unknown) => {
        console.error(error)
        if (alive) setFailed(true)
      },
    )
    return () => { alive = false }
  }, [attempt])

  const item = screen === 'play' ? rounds?.[live.index] ?? null : null
  const total = rounds?.length ?? MIXES

  // the next game's mixes are searched while the last one of this game is played
  const lastMix = screen !== 'setup' && !!rounds && live.index === rounds.length - 1
  useEffect(() => {
    if (!lastMix || !tracks) return
    let alive = true
    setNext(null)
    void buildRounds(tracks).then((found) => { if (alive) setNext(found) })
    return () => { alive = false }
  }, [lastMix, tracks])

  // the sound is brought while the mix is marked: enough for any usual play, and more if the marks ask for it
  const wanted = useMemo((): Wanted | null => {
    if (!item) return null
    if (live.result) {
      const both = views(live.result)
      return reach(item, both.mine ? [both.mine, both.best] : [both.best])
    }
    const { A, B, pa, top, que } = item.ronda
    const from = Math.max(0, Math.min(A.sec[2]!, top.m.p, A.sec[3]! - 8))
    return { a: item.a, b: item.b, fromA: [...pa].reverse().find((p) => p.de <= from)!.de, toB: Math.min(B.fin, B.sec[UNION[que][1]]! + 32) }
  }, [item, live.result])
  const { sound, player } = useFitSound(item ? `${live.index} ${item.a.id} ${item.b.id}` : '', wanted)

  const begin = (index: number) => {
    setLive(start(index))
    deadline.current = Date.now() + time * 1000
    setLeft(time)
  }
  const play = (mixes: FitRound[]) => {
    setRounds(mixes)
    setNotes([])
    setScreen('play')
    begin(0)
  }

  const finish = useCallback((late: boolean) => {
    const { index, play: marked, repeating, result: done } = now.current
    const mix = rounds?.[index]
    if (!mix || done) return
    const result = evaluate(mix.ronda, marked, late)
    now.current = { ...now.current, result }
    setLive((l) => ({ ...l, result }))
    if (result.round !== mix.ronda) setRounds((all) => all!.map((r, i) => (i === index ? { ...r, ronda: result.round } : r)))
    if (repeating) return
    const fragments = fragmentCount(marked)
    setNotes((all) => [...all, {
      points: result.mine?.e.pt ?? null,
      total: result.mine?.e.total ?? 0,
      top: result.round.top.e.total,
      topPoints: result.round.top.e.pt,
      fragments: fragments ? [fragments[0], fragments[1]] : null,
      marks: marksRight(marked),
    }])
  }, [rounds])

  const timed = time > 0 && !live.repeating
  useClock(screen === 'play' && !live.result && timed, live.index, () => {
    const remaining = (deadline.current - Date.now()) / 1000
    setLeft(Math.max(0, remaining))
    if (remaining <= 0) finish(true)
  })

  const change = useCallback((to: (p: Play) => Play) => setLive((l) => (l.result ? l : { ...l, play: to(l.play) })), [])
  const chooseTime = (value: number) => {
    setTime(value)
    try { localStorage.setItem(TIME_KEY, String(value)) } catch { /* private window: it lasts until the game is left */ }
  }

  const width = screen === 'play' ? (live.result ? 1240 : 1760) : 760

  return (
    <div style={fitCssVars()}>
      <GameFrame title={t.titulo} width={width}>
        {screen === 'setup' && (
          <Setup time={time} onTime={chooseTime} rounds={rounds} tracks={tracks?.length ?? 0} failed={failed} onStart={() => play(rounds!)} onRetry={() => setAttempt((n) => n + 1)} />
        )}
        {screen === 'end' && <End notes={notes} rounds={next} onAgain={() => play(next!)} onTime={() => { setRounds(next ?? rounds); setScreen('setup') }} />}
        {item && !live.result && (
          <FitBoard key={live.index} item={item} index={live.index + 1} total={total} play={live.play} time={timed ? { left, of: time } : null} onPlay={change} onEvaluate={() => finish(false)} />
        )}
        {item && live.result && (
          <FitResult
            key={live.index}
            item={item}
            index={live.index + 1}
            total={total}
            play={live.play}
            result={live.result}
            sound={sound}
            player={player}
            onRepeat={() => setLive((l) => ({ ...l, result: null, repeating: true, play: again(l.play) }))}
            onNext={() => (live.index + 1 >= total ? setScreen('end') : begin(live.index + 1))}
          />
        )}
      </GameFrame>
    </div>
  )
}
