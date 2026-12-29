// GAME 7: «¿Qué suena?». A made-up loop plays; the player marks every part they hear among the eight, without being told
// how many there are. After answering, a click on a part leaves it alone, also the ones that were not there. The sound
// and what is asked come from shared/sound/ (copied as delivered: calibrated by measurements, not to be edited).
import { useRef, useState } from 'react'
import { TOTAL, nuevoLoop, partesDe, rondaElementos, type Partes, type RondaElementos } from '../../shared/sound/rondas'
import { PARTES, type Parte } from '../../shared/sound/motorSonido'
import GameFrame, { Choices } from '../../shared/GameFrame'
import Verdict from '../../shared/Verdict'
import { Building, FinalCard, ListenList, PauseButton, PlayDisc, RoundHeader, perAnswer } from '../../shared/production/pieces'
import { useFields, useFrame, usePlayer, useRoundKeys } from '../../shared/production/hooks'
import { SOUND_LEVELS, getChoice, loadMemory, reportSoundRecord, saveChoice, saveMemory, soundRecord, type SoundLevel } from '../../shared/production/storage'
import { Button } from '../../../app/ui/Button'
import { Volume2 } from '../../../app/ui/icons'
import { T } from '../../../texts'

const LEVEL_KEY = 'mixtrainer.whatSounds.level'
const RANGE: Record<SoundLevel, readonly [number, number]> = { '2-4': [2, 4], '4-6': [4, 6], '5-8': [5, 8] }

const t = T.mixTrainer.game7WhatSounds
const production = T.mixTrainer.production
const parts = production.parts
const frame = T.mixTrainer.frame

interface Fields {
  screen: 'setup' | 'playing' | 'end'
  level: SoundLevel
  number: number
  perfect: number
  marked: Parte[]
  answered: boolean
  solo: Parte | null
  paused: boolean
  round: RondaElementos | null
  /** The round on screen is sounding; false while it is being made. */
  ready: boolean
  failed: boolean
  preview: string
  missed: Partial<Record<Parte, number>>
  extra: Partial<Record<Parte, number>>
  times: number[]
}

const count = (into: Partial<Record<Parte, number>>, list: Parte[]): Partial<Record<Parte, number>> =>
  list.reduce((all, p) => ({ ...all, [p]: (all[p] ?? 0) + 1 }), into)

export default function WhatSoundsGame() {
  const [memory] = useState(loadMemory)
  const [s, patch, now] = useFields<Fields>(() => ({
    screen: 'setup', level: getChoice(LEVEL_KEY, SOUND_LEVELS, '2-4'), number: 0, perfect: 0, marked: [], answered: false, solo: null, paused: false,
    round: null, ready: false, failed: false, preview: '', missed: {}, extra: {}, times: [],
  }))
  const { player, sound, turn, alive } = usePlayer(silence)
  const next = useRef<{ level: SoundLevel; round: Promise<RondaElementos> } | null>(null)
  const sample = useRef<Promise<Partes> | null>(null)
  const since = useRef(0)
  const bar = useRef<HTMLElement>(null)

  function silence(): void {
    const q = player.current
    if (!q) return
    if (now.current.screen === 'playing') {
      if (!now.current.ready) return // still being made: it arrives paused if the tab is still hidden
      void q.c.suspend()
      patch({ paused: true })
    } else {
      turn.current++
      q.calla()
      patch({ preview: '' })
    }
  }

  async function build(level: SoundLevel): Promise<RondaElementos> {
    const round = await rondaElementos(memory, RANGE[level])
    if (alive.current) saveMemory(memory)
    return round
  }

  /** The next round is made while the current one is being played. */
  function prepare(anew = false): Promise<RondaElementos> {
    const level = now.current.level
    if (anew || next.current?.level !== level) {
      const round = build(level)
      round.catch(() => undefined) // said where it is awaited
      next.current = { level, round }
    }
    return next.current.round
  }

  async function enter(number: number): Promise<void> {
    const mine = ++turn.current
    player.current?.calla()
    patch({ number, marked: [], answered: false, solo: null, ready: false, failed: false, paused: false, round: null })
    try {
      const round = await prepare()
      if (mine !== turn.current) return
      const q = sound()
      q.pone(round.bufs, round.vol, round.lt)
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
    patch({ screen: 'playing', perfect: 0, missed: {}, extra: {}, times: [], preview: '' })
    void enter(1)
  }

  function goOn(): void {
    const { answered, number, level, perfect } = now.current
    if (!answered) return
    if (number >= TOTAL) {
      turn.current++
      player.current?.calla()
      reportSoundRecord(level, perfect)
      patch({ screen: 'end' })
      return
    }
    void enter(number + 1)
  }

  /** Before answering, a part is marked or unmarked; after, it is left alone. */
  function touch(part: Parte): void {
    const { ready, answered, marked, solo, round } = now.current
    if (!ready || !round) return
    if (!answered) {
      patch({ marked: marked.includes(part) ? marked.filter((p) => p !== part) : [...marked, part] })
      return
    }
    const alone = solo === part ? null : part
    sound().mezcla(alone ? { [alone]: round.solo[alone] } : round.vol)
    patch({ solo: alone, paused: false })
  }

  function answer(): void {
    const { ready, answered, marked, round, perfect, missed, extra, times } = now.current
    if (!ready || answered || !round || !marked.length) return
    const missedNow = round.suenan.filter((p) => !marked.includes(p))
    const extraNow = marked.filter((p) => !round.suenan.includes(p))
    void sound()
    patch({
      answered: true, paused: false, perfect: perfect + (missedNow.length + extraNow.length ? 0 : 1),
      missed: count(missed, missedNow), extra: count(extra, extraNow), times: [...times, (performance.now() - since.current) / 1000],
    })
  }

  function togglePause(): void {
    const q = player.current
    if (!q) return
    const paused = !now.current.paused
    void (paused ? q.c.suspend() : q.c.resume())
    patch({ paused })
  }

  function warm(): void {
    if (sample.current) return
    const loop = partesDe(nuevoLoop(memory))
    loop.catch(() => { sample.current = null })
    sample.current = loop
    saveMemory(memory)
  }

  async function listen(key: string): Promise<void> {
    const part = key as Parte
    const q = sound()
    const mine = ++turn.current
    q.calla()
    if (now.current.preview === key) return patch({ preview: '' })
    patch({ preview: key })
    warm()
    try {
      const loop = await sample.current!
      if (mine === turn.current) q.pone({ [part]: loop.bufs[part] }, { [part]: loop.solo[part] }, loop.lt)
    } catch {
      if (mine === turn.current) patch({ preview: '' })
    }
  }

  function chooseLevel(level: SoundLevel): void {
    turn.current++
    player.current?.calla()
    saveChoice(LEVEL_KEY, level)
    patch({ level, preview: '' })
  }

  function backToSetup(): void {
    sample.current = null // another demo loop each time
    patch({ screen: 'setup', preview: '' })
  }

  useRoundKeys(s.screen === 'playing', (key) => {
    if (/^[1-8]$/.test(key)) touch(PARTES[Number(key) - 1]!)
    else if (key === 'enter') {
      if (now.current.answered) goOn()
      else answer()
    }
  })

  useFrame(() => {
    const q = player.current
    if (bar.current) bar.current.style.transform = `scaleX(${q && now.current.ready ? (q.pos % q.lt) / q.lt : 0})`
  })

  if (s.screen === 'setup') {
    const record = soundRecord(s.level)
    return (
      <GameFrame title={t.title} width={720}>
        <div className="pha-prod-rise" onMouseEnter={warm}>
          <p style={{ margin: '0 0 16px', fontSize: 15 }}>{t.intro}</p>
          <div className="pha-game-card">
            <Choices label={t.howMany} options={SOUND_LEVELS} value={s.level} onChange={chooseLevel} format={(level) => t.range(...RANGE[level])} />
            <ListenList
              label={production.listenAlone}
              playing={s.preview}
              onListen={(key) => void listen(key)}
              items={PARTES.map((p) => ({ key: p, name: parts[p].name, description: parts[p].description, icon: <PlayDisc playing={s.preview === p} /> }))}
            />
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
    const failedParts = PARTES.filter((p) => s.missed[p] || s.extra[p])
    return (
      <GameFrame title={t.title} width={560}>
        <FinalCard label={t.perfectRounds} score={s.perfect} total={TOTAL} seconds={perAnswer(s.times)} onAgain={start} onOptions={backToSetup}>
          {failedParts.length > 0 && (
            <table className="pha-prod-table">
              <thead><tr><th>{t.part}</th><th>{t.missed}</th><th>{t.tooMany}</th></tr></thead>
              <tbody>
                {failedParts.map((p) => (
                  <tr key={p}><td>{parts[p].name}</td><td className="is-number">{s.missed[p] ?? t.none}</td><td className="is-number">{s.extra[p] ?? t.none}</td></tr>
                ))}
              </tbody>
            </table>
          )}
        </FinalCard>
      </GameFrame>
    )
  }

  const truth = s.answered ? s.round!.suenan : []
  const missedNow = truth.filter((p) => !s.marked.includes(p))
  const extraNow = s.answered ? s.marked.filter((p) => !truth.includes(p)) : []
  const right = s.answered && !missedNow.length && !extraNow.length

  return (
    <GameFrame title={t.title} width={720}>
      <div className="pha-prod-rise">
        <RoundHeader round={s.number} total={TOTAL} label={t.perfects} score={s.perfect} bump={right} />
        <div className="pha-game-card" data-round data-ready={s.ready || undefined}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, minHeight: 28, marginBottom: 22 }}>
            <PauseButton paused={s.paused} disabled={!s.ready} onClick={togglePause} />
            <span className="pha-prod-bar" aria-hidden><i ref={bar} /></span>
            {!s.ready && <Building failed={s.failed} onRetry={() => void enter(s.number)} />}
          </div>

          <div className="pha-game-label" id="pha-sounds-question">{t.question}</div>
          <div className="pha-prod-options" role="group" aria-labelledby="pha-sounds-question">
            {PARTES.map((p, i) => {
              const marked = s.marked.includes(p)
              const there = truth.includes(p)
              const state = !s.answered ? undefined : there ? (marked ? 'right' : 'missed') : marked ? 'wrong' : 'off'
              const word = state === 'right' ? frame.bien : state === 'missed' ? t.youMissed : state === 'wrong' ? t.notThere : ''
              return (
                <button
                  type="button"
                  key={p}
                  className="pha-prod-option"
                  data-option={p}
                  data-state={state}
                  data-solo={s.solo === p || undefined}
                  aria-pressed={s.answered ? s.solo === p : marked}
                  aria-label={s.answered ? t.listenAlone(parts[p].name, word) : parts[p].name}
                  disabled={!s.ready}
                  onClick={() => touch(p)}
                >
                  <em aria-hidden>{i + 1}</em>
                  {s.solo === p && <span className="speaker"><Volume2 aria-hidden /></span>}
                  <span>{parts[p].name}</span>
                  {word && <small>{word}</small>}
                </button>
              )
            })}
          </div>

          <div className={s.answered ? 'pha-prod-result pha-prod-rise' : 'pha-prod-result'}>
            {!s.answered && (
              <div style={{ width: '100%', textAlign: 'center' }}>
                <Button onClick={answer} disabled={!s.ready || !s.marked.length} kind="primary" style={{ minWidth: 160 }}>{frame.contestar}</Button>
              </div>
            )}
            {s.answered && (
              <>
                <div style={{ flex: '1 1 auto', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 8 }} role="status">
                  <b className="pha-prod-verdict"><Verdict ok={right}>{right ? t.perfect : t.said(missedNow.map((p) => parts[p].withArticle), extraNow.map((p) => parts[p].withArticle))}</Verdict></b>
                  <span className="pha-prod-dim" style={{ fontSize: 13 }}>{t.tapToListen}</span>
                </div>
                <Button onClick={goOn} onKeyDown={(e) => { if (e.repeat) e.preventDefault() }} kind="primary">{s.number >= TOTAL ? production.seeResult : frame.siguiente}</Button>
              </>
            )}
          </div>
        </div>
        <p className="pha-prod-faint" style={{ marginTop: 10 }}>{t.keys}</p>
      </div>
    </GameFrame>
  )
}
