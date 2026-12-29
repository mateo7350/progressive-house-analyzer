// GAME 8: «¿Qué cambió?». A and B are almost the same loop and take turns, one loop each; the player says what differs
// with one tap: which part is missing from one side, or which knob of a synth sound moved. The sound and what is asked
// come from shared/sound/ (copied as delivered: calibrated by measurements, not to be edited).
import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Equipo, PERILLAS_4, PERILLAS_8, TOTAL, anotaFallo, habriaHecho, nuevoLoop, partesDe, rondaPartes, rondaPerillas, suenaPerillas, volumenPar,
  type Partes, type RondaPartes, type RondaPerillas, type Volumenes,
} from '../../shared/sound/rondas'
import { BASE, PARTES, PUNTAS, type Parte, type Perilla, type Tema } from '../../shared/sound/motorSonido'
import GameFrame, { Choices } from '../../shared/GameFrame'
import Verdict from '../../shared/Verdict'
import { Building, FinalCard, Knob, ListenList, PauseButton, PlayDisc, RoundHeader, perAnswer } from '../../shared/production/pieces'
import { useFields, useFrame, usePlayer, useRoundKeys } from '../../shared/production/hooks'
import { changeRecord, getChoice, loadMemory, reportChangeRecord, saveChoice, saveMemory, type ChangeKind } from '../../shared/production/storage'
import { Button } from '../../../app/ui/Button'
import { Repeat } from '../../../app/ui/icons'
import { T } from '../../../texts'

const MODE_KEY = 'mixtrainer.whatChanged.mode'
const KNOBS_KEY = 'mixtrainer.whatChanged.knobs'
const MODES = ['parts', 'knobs'] as const
const KNOB_COUNTS = ['4', '8'] as const

const t = T.mixTrainer.game8WhatChanged
const production = T.mixTrainer.production
const parts = production.parts
const knobs = production.knobs
const frame = T.mixTrainer.frame

type Mode = (typeof MODES)[number]
type KnobCount = (typeof KNOB_COUNTS)[number]
type Side = 0 | 1
type Option = Parte | Perilla
type Round = ({ mode: 'parts' } & RondaPartes) | ({ mode: 'knobs' } & RondaPerillas)

interface Fields {
  screen: 'setup' | 'playing' | 'end'
  mode: Mode
  count: KnobCount
  number: number
  score: number
  /** The side that sounds. */
  side: Side
  /** The side the player stayed on; null while A and B take turns. */
  fixed: Side | null
  chosen: Option | null
  paused: boolean
  /** A part left alone, to hear it. */
  solo: Parte | null
  /** The wrong knob being played in B's place, to compare. */
  compare: Perilla | null
  /** That sound is ready. */
  compareReady: boolean
  round: Round | null
  ready: boolean
  failed: boolean
  preview: string
  mistakes: [Option, Option][]
  times: number[]
}

const knobsOf = (count: KnobCount): readonly Perilla[] => (count === '4' ? PERILLAS_4 : PERILLAS_8)
const kindOf = (mode: Mode, count: KnobCount): ChangeKind => (mode === 'parts' ? 'parts' : count === '4' ? 'knobs4' : 'knobs8')
/** A knob is always named with its section: there are two Attack. */
const knobName = (k: Perilla): string => production.knobName(knobs[k].name, k === 'la' ? knobs[k].section : knobs[k].section.toLowerCase())
const optionName = (mode: Mode, k: Option): string => (mode === 'parts' ? parts[k as Parte].name : knobName(k as Perilla))

/** What each side plays: the wrong knob takes B's place while it is being compared. */
const mixOf = (round: Round, side: Side, compare: Perilla | null): Volumenes =>
  compare && round.mode === 'knobs' && side === 1 ? { c: round.g } : round.ab[side]

export default function WhatChangedGame() {
  const [memory] = useState(loadMemory)
  const [s, patch, now] = useFields<Fields>(() => ({
    screen: 'setup', mode: getChoice(MODE_KEY, MODES, 'parts'), count: getChoice(KNOBS_KEY, KNOB_COUNTS, '4'), number: 0, score: 0, side: 0, fixed: null,
    chosen: null, paused: false, solo: null, compare: null, compareReady: false, round: null, ready: false, failed: false, preview: '', mistakes: [], times: [],
  }))
  const { player, sound, turn, alive } = usePlayer(silence)
  const next = useRef<{ kind: ChangeKind; round: Promise<Round> } | null>(null)
  const sample = useRef<Promise<Partes> | null>(null)
  const sampleTheme = useRef<Tema | null>(null)
  /** The change of side already sent to the player, not yet heard. */
  const coming = useRef<{ t: number; side: Side } | null>(null)
  /** The knob being tried in the setup: its two ends take turns every bar. */
  const trying = useRef<{ gain: number; step: number } | null>(null)
  /** From where to where the wrong knob would have gone. */
  const wouldMove = useRef<[number, number] | null>(null)
  const since = useRef(0)
  const barA = useRef<HTMLElement>(null)
  const barB = useRef<HTMLElement>(null)

  function silence(): void {
    const q = player.current
    if (!q) return
    if (now.current.screen === 'playing') {
      if (!now.current.ready) return // still being made: it arrives paused if the tab is still hidden
      void q.c.suspend()
      patch({ paused: true })
    } else {
      stopPreview(q)
    }
  }

  function stopPreview(q: Equipo | null): void {
    turn.current++
    trying.current = null
    q?.calla()
    patch({ preview: '' })
  }

  async function build(mode: Mode, count: KnobCount): Promise<Round> {
    const round: Round = mode === 'parts'
      ? { mode: 'parts', ...(await rondaPartes(memory)) }
      : { mode: 'knobs', ...(await rondaPerillas(memory, knobsOf(count))) }
    if (alive.current) saveMemory(memory)
    return round
  }

  /** The next round is made while the current one is being played. */
  function prepare(anew = false): Promise<Round> {
    const { mode, count } = now.current
    const kind = kindOf(mode, count)
    if (anew || next.current?.kind !== kind) {
      const round = build(mode, count)
      round.catch(() => undefined) // said where it is awaited
      next.current = { kind, round }
    }
    return next.current.round
  }

  async function enter(number: number): Promise<void> {
    const mine = ++turn.current
    player.current?.calla()
    coming.current = null
    wouldMove.current = null
    patch({ number, side: 0, fixed: null, chosen: null, paused: false, solo: null, compare: null, compareReady: false, round: null, ready: false, failed: false })
    try {
      const round = await prepare()
      if (mine !== turn.current) return
      const q = sound()
      q.pone(round.bufs, round.ab[0], round.lt)
      if (document.hidden) void q.c.suspend()
      since.current = performance.now()
      patch({ round, ready: true, paused: document.hidden })
      void prepare(true)
    } catch {
      if (mine !== turn.current) return
      next.current = null
      patch({ failed: true })
    }
  }

  function start(): void {
    sound().calla()
    trying.current = null
    patch({ screen: 'playing', score: 0, mistakes: [], times: [], preview: '' })
    void enter(1)
  }

  function goOn(): void {
    const { chosen, number, mode, count, score } = now.current
    if (!chosen) return
    if (number >= TOTAL) {
      turn.current++
      player.current?.calla()
      reportChangeRecord(kindOf(mode, count), score)
      patch({ screen: 'end' })
      return
    }
    void enter(number + 1)
  }

  /** Stays on that side at once; with `fixed` null they take turns again. */
  function goSide(side: Side, fixed: Side | null = side): void {
    const { ready, round, compare } = now.current
    if (!ready || !round) return
    coming.current = null
    sound().mezcla(mixOf(round, side, compare))
    patch({ side, fixed, solo: null, paused: false })
  }

  function togglePause(): void {
    const q = player.current
    if (!q) return
    const paused = !now.current.paused
    void (paused ? q.c.suspend() : q.c.resume())
    patch({ paused })
  }

  function answer(option: Option): void {
    const { ready, chosen, round, mode, score, mistakes, times } = now.current
    if (!ready || chosen || !round) return
    const right = option === round.k
    void sound()
    patch({
      chosen: option, paused: false, score: score + (right ? 1 : 0), compare: null,
      times: [...times, (performance.now() - since.current) / 1000],
      mistakes: right ? mistakes : [...mistakes, [round.k, option]],
    })
    if (right) return
    anotaFallo(memory, mode === 'parts' ? 'partes' : 'perillas', round.k)
    saveMemory(memory)
    if (round.mode === 'knobs') {
      const mine = turn.current
      habriaHecho(round, option as Perilla).then(({ de, a, buf }) => {
        if (mine !== turn.current) return
        wouldMove.current = [de, a]
        player.current?.suma('c', buf, 0)
        patch({ compareReady: true })
      }, () => undefined) // without it the button stays off
    }
  }

  function alone(part: Parte): void {
    const { round, solo, side, compare } = now.current
    if (!round || round.mode !== 'parts') return
    const one = solo === part ? null : part
    coming.current = null
    sound().mezcla(one ? { [one]: round.solo[one] } : mixOf(round, side, compare))
    patch({ solo: one, paused: false })
  }

  function compareWith(knob: Perilla | null): void {
    const { round, side } = now.current
    if (!round) return
    coming.current = null
    sound().mezcla(mixOf(round, side, knob))
    patch({ compare: knob, fixed: null, paused: false })
  }

  function warm(): void {
    if (now.current.mode !== 'parts' || sample.current) return
    const loop = partesDe(nuevoLoop(memory))
    loop.catch(() => { sample.current = null })
    sample.current = loop
    saveMemory(memory)
  }

  async function listen(key: string): Promise<void> {
    const q = sound()
    const mine = ++turn.current
    q.calla()
    trying.current = null
    if (now.current.preview === key) return patch({ preview: '' })
    patch({ preview: key, side: 0 })
    try {
      if (now.current.mode === 'parts') {
        const part = key as Parte
        warm()
        const loop = await sample.current!
        if (mine === turn.current) q.pone({ [part]: loop.bufs[part] }, { [part]: loop.solo[part] }, loop.lt)
        return
      }
      const knob = key as Perilla
      if (!sampleTheme.current) {
        sampleTheme.current = nuevoLoop(memory)
        saveMemory(memory)
      }
      const theme = sampleTheme.current
      const { o, P } = BASE.pluck[0]!
      const [a, b] = await Promise.all(PUNTAS[knob].map((v) => suenaPerillas(theme, 'pluck', { ...P, [knob]: v }, o)))
      if (mine !== turn.current) return
      const gain = volumenPar(a!, b!)
      q.pone({ a: a!, b: b! }, { a: gain }, theme.lt)
      trying.current = { gain, step: 0 }
    } catch {
      if (mine === turn.current) patch({ preview: '' })
    }
  }

  function choose(changes: Partial<Pick<Fields, 'mode' | 'count'>>): void {
    if (changes.mode) saveChoice(MODE_KEY, changes.mode)
    if (changes.count) saveChoice(KNOBS_KEY, changes.count)
    stopPreview(player.current)
    patch(changes)
  }

  function backToSetup(): void {
    sample.current = null // another demo loop each time
    sampleTheme.current = null
    patch({ screen: 'setup', preview: '' })
  }

  const options: readonly Option[] = s.mode === 'parts' ? PARTES : knobsOf(s.count)

  useRoundKeys(s.screen === 'playing', (key) => {
    if (key === 'a' || key === 'b') goSide(key === 'a' ? 0 : 1)
    else if (key === 'enter') goOn()
    else if (/^[1-8]$/.test(key)) {
      const option = options[Number(key) - 1]
      if (option) answer(option)
    }
  })

  // the two sides take turns: the change is sent just before the first beat, so no kick lands on the wrong side
  const tick = useRef(() => {})
  tick.current = () => {
    const q = player.current
    const { screen, ready, fixed, solo, side, compare, round, preview } = now.current
    if (!q || q.c.state !== 'running') return
    if (screen === 'setup' && preview && trying.current) {
      const half = q.lt / 2
      const step = Math.floor(q.pos / half)
      const heard: Side = step % 2 ? 1 : 0
      if (heard !== side) patch({ side: heard })
      const knob = trying.current
      if (knob.step !== step + 1) {
        knob.step = step + 1
        q.mezcla([{ a: knob.gain }, { b: knob.gain }][knob.step % 2]!, q.t0 + knob.step * half)
      }
      return
    }
    if (screen !== 'playing' || !ready || !round || fixed !== null || solo) return
    const at = coming.current
    if (at) {
      if (q.c.currentTime >= at.t) {
        coming.current = null
        patch({ side: at.side })
      }
      return
    }
    const boundary = q.t0 + (Math.floor(q.pos / q.lt) + 1) * q.lt
    if (boundary - q.c.currentTime < 0.2) {
      const other: Side = side ? 0 : 1
      coming.current = { t: boundary, side: other }
      q.mezcla(mixOf(round, other, compare), boundary)
    }
  }
  useEffect(() => {
    const interval = window.setInterval(() => tick.current(), 40)
    return () => clearInterval(interval)
  }, [])

  useFrame(() => {
    const q = player.current
    const at = q ? (q.pos % q.lt) / q.lt : 0
    const { side, solo, ready } = now.current
    ;[barA, barB].forEach((bar, i) => {
      if (bar.current) bar.current.style.transform = `scaleX(${ready && !solo && side === i ? at : 0})`
    })
  })

  if (s.screen === 'setup') {
    const record = changeRecord(kindOf(s.mode, s.count))
    return (
      <GameFrame title={t.title} width={720}>
        <div className="pha-prod-rise" onMouseEnter={warm}>
          <p style={{ margin: '0 0 16px', fontSize: 15 }}>{t.intro}</p>
          <div className="pha-game-card">
            <Choices label={t.whatToTrain} options={MODES} value={s.mode} onChange={(mode) => choose({ mode })} format={(mode) => (mode === 'parts' ? t.theParts : t.theKnobs)} />
            {s.mode === 'knobs' && <Choices label={t.howManyKnobs} options={KNOB_COUNTS} value={s.count} onChange={(count) => choose({ count })} format={(count) => (count === '4' ? t.basicFour : t.allEight)} />}
            {s.mode === 'parts' ? (
              <ListenList
                label={production.listenAlone}
                playing={s.preview}
                onListen={(key) => void listen(key)}
                items={PARTES.map((p) => ({ key: p, name: parts[p].name, description: parts[p].description, icon: <PlayDisc playing={s.preview === p} /> }))}
              />
            ) : (
              <ListenList
                label={t.hearEach}
                playing={s.preview}
                onListen={(key) => void listen(key)}
                items={knobsOf(s.count).map((k) => ({
                  key: k, name: knobs[k].name, section: knobs[k].section, description: knobs[k].description,
                  icon: <Knob value={s.preview === k ? PUNTAS[k][s.side] : 50} />,
                }))}
              />
            )}
            <div className="pha-game-start">
              <Button onClick={start} onMouseEnter={() => void prepare()} onFocus={() => void prepare()} kind="primary">{frame.empezar}</Button>
              <span className="pha-prod-faint">{production.tenRounds}</span>
              {record > 0 && <span className="pha-game-record">{frame.tuRecord(record)}</span>}
            </div>
          </div>
        </div>
      </GameFrame>
    )
  }

  if (s.screen === 'end') {
    const confused = new Map<Option, Set<Option>>()
    for (const [was, chosen] of s.mistakes) confused.set(was, (confused.get(was) ?? new Set()).add(chosen))
    return (
      <GameFrame title={t.title} width={560}>
        <FinalCard label={t.youGot} score={s.score} total={TOTAL} seconds={perAnswer(s.times)} onAgain={start} onOptions={backToSetup}>
          {confused.size > 0 && (
            <>
              <table className="pha-prod-table">
                <thead><tr><th>{t.itWas}</th><th>{t.youChose}</th></tr></thead>
                <tbody>
                  {[...confused].map(([was, chosen]) => (
                    <tr key={was}><td>{optionName(s.mode, was)}</td><td className="is-dim">{[...chosen].map((c) => optionName(s.mode, c)).join(', ')}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="pha-prod-faint" style={{ marginTop: 14 }}>{t.comesBack}</p>
            </>
          )}
        </FinalCard>
      </GameFrame>
    )
  }

  const { round, chosen } = s
  const answered = chosen !== null
  const right = answered && chosen === round?.k
  const question = s.mode === 'parts' ? t.whichPart : round?.mode === 'knobs' ? t.whichKnobOf(t.of[round.son]) : t.whichKnob

  /** After answering: what happened, in words, with the buttons to hear it. */
  function reveal(): ReactNode {
    if (!round || !chosen) return null
    let said: string
    let buttons: ReactNode
    let knob: ReactNode = null
    let verdict: string = frame.bien
    if (round.mode === 'parts') {
      const what = parts[round.k].withArticle
      if (!right) verdict = t.itWasThe(what)
      said = round.enB ? t.cameIn(what) : t.wentAway(what)
      buttons = [round.k, ...(right ? [] : [chosen as Parte])].map((p) => (
        <Button small key={p} className="pha-prod-chip" aria-pressed={s.solo === p} onClick={() => alone(p)}>{t.only(parts[p].withArticle)}</Button>
      ))
    } else {
      if (!right) verdict = t.itWasThe(knobName(round.k))
      const shown = s.compare ?? round.k
      const [from, to] = s.compare && wouldMove.current ? wouldMove.current : [round.va, round.vb]
      const up = to > from
      const effect = up ? knobs[shown].ifUp : knobs[shown].ifDown
      const words = s.compare ? (up ? t.wouldGoUp : t.wouldGoDown) : up ? t.wentUp : t.wentDown
      said = words(knobName(shown), effect)
      knob = <Knob size={56} value={s.side ? to : from} />
      buttons = right ? null : (
        <>
          <Button small className="pha-prod-chip" aria-pressed={s.compare === null} onClick={() => compareWith(null)}>{t.whatItDid(knobName(round.k))}</Button>
          <Button small className="pha-prod-chip" aria-pressed={s.compare !== null} disabled={!s.compareReady} onClick={() => compareWith(chosen as Perilla)}>{t.whatItWouldDo(knobName(chosen as Perilla))}</Button>
        </>
      )
    }
    return (
      <>
        {knob}
        <div style={{ flex: '1 1 auto', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 8 }} role="status">
          <b className="pha-prod-verdict"><Verdict ok={right}>{verdict}</Verdict></b>
          <span data-said style={{ fontSize: 13 }}>{said}</span>
          <span style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{buttons}</span>
        </div>
        <Button onClick={goOn} onKeyDown={(e) => { if (e.repeat) e.preventDefault() }} kind="primary">{s.number >= TOTAL ? production.seeResult : frame.siguiente}</Button>
      </>
    )
  }

  return (
    <GameFrame title={t.title} width={720}>
      <div className="pha-prod-rise">
        <RoundHeader round={s.number} total={TOTAL} label={t.hits} score={s.score} bump={right} />
        <div className="pha-game-card" data-round data-ready={s.ready || undefined}>
          <div className="pha-prod-sides">
            {([0, 1] as const).map((side) => (
              <button
                type="button"
                key={side}
                className="pha-prod-side"
                data-sounding={(s.ready && !s.solo && !s.paused && s.side === side) || undefined}
                aria-pressed={s.fixed === side}
                disabled={!s.ready}
                onClick={() => goSide(side)}
              >
                {side ? 'B' : 'A'}
                <i ref={side ? barB : barA} aria-hidden />
              </button>
            ))}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '10px 0 22px', minHeight: 28 }}>
            <PauseButton paused={s.paused} disabled={!s.ready} onClick={togglePause} />
            <Button small className="pha-prod-chip" aria-pressed={s.ready && s.fixed === null && !s.solo} disabled={!s.ready} onClick={() => goSide(s.side, null)}>
              <Repeat aria-hidden />
              {t.takeTurns}
            </Button>
            {!s.ready && <Building failed={s.failed} onRetry={() => void enter(s.number)} />}
          </div>

          <div className="pha-game-label" id="pha-changed-question">{question}</div>
          <div className="pha-prod-options" role="group" aria-labelledby="pha-changed-question">
            {options.map((k, i) => (
              <button
                type="button"
                key={k}
                className="pha-prod-option"
                data-option={k}
                data-state={!answered ? undefined : k === round?.k ? 'right' : k === chosen ? 'wrong' : 'off'}
                aria-pressed={chosen === k}
                disabled={answered || !s.ready}
                onClick={() => answer(k)}
              >
                <em aria-hidden>{i + 1}</em>
                <span>{s.mode === 'parts' ? parts[k as Parte].name : knobs[k as Perilla].name}</span>
                {s.mode === 'knobs' && <small>{knobs[k as Perilla].section}</small>}
              </button>
            ))}
          </div>

          <div className={answered ? 'pha-prod-result pha-prod-rise' : 'pha-prod-result'}>{reveal()}</div>
        </div>
        <p className="pha-prod-faint" style={{ marginTop: 10 }}>{t.keys(options.length)}</p>
      </div>
    </GameFrame>
  )
}
