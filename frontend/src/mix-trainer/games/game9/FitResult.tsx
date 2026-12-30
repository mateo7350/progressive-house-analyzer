// The result of one mix: the score, both tracks laid as they sound (with what was marked, and with the best mix there is),
// why each point, the matches, and the one change that would raise it most.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { fitColors } from '../../../app/theme'
import { Button } from '../../../app/ui/Button'
import { ArrowLeft, ArrowRight, Check, Pause, Play as PlayIcon, X } from '../../../app/ui/icons'
import CDJOverview from '../../../dj-ui/CDJOverview'
import CDJWaveform from '../../../dj-ui/CDJWaveform'
import { claimPlayback, releasePlayback } from '../../../discover/audioPlaybackRegistry'
import { T } from '../../../texts'
import { realDeck } from '../../shared/deckState'
import { arreglo, lugar, PESOS, SECC, type Arreglo, type Bloque, type Evaluacion, type Mezcla, type Puntos, type Tramos } from './encastre'
import { RoundHead } from './FitBoard'
import { toneHex, type FitTrack } from './fitLibrary'
import { fragmentCount, marksRight, type Play, type Result } from './fitPlay'
import type { FitRound } from './fitRounds'
import { chunks, type Chunk, type FitPlayer, type Wanted } from './fitSound'
import { cualDe, fragmentName, quads, inQuads, reasons, theChange, type Reason } from './fitTell'
import { timeAt } from './fitTime'
import type { SoundState } from './useFitSound'

const t = T.mixTrainer.fitFragments
const CRITERIA = Object.keys(PESOS) as (keyof Puntos)[]
const STRIP = 64

export type View = 'mine' | 'best'

/** What the sound has to reach for these arrangements to be heard from start to end. */
export function reach(item: FitRound, arrangements: Arreglo[]): Wanted {
  const all = arrangements.flatMap(chunks)
  const lowest = Math.min(...all.filter((c) => c.deck === 0).map((c) => c.from))
  const highest = Math.max(...all.filter((c) => c.deck === 1).map((c) => c.from + c.len))
  return { a: item.a, b: item.b, fromA: Math.max(0, Math.floor(lowest)), toB: Math.min(item.b.game.fin, Math.ceil(highest)) }
}

/** The arrangements of the two views, on one scale so A does not move when going from one to the other. */
export function views(result: Result): { mine: Arreglo | null; best: Arreglo } {
  const { round, mine } = result
  return { mine: mine && arreglo(round, mine.m, [round.top.m]), best: arreglo(round, round.top.m, mine ? [mine.m] : []) }
}

function useWidth(): [(el: HTMLDivElement | null) => void, number] {
  const [el, setEl] = useState<HTMLDivElement | null>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!el) return
    const measure = () => setWidth(el.clientWidth)
    measure()
    const seen = new ResizeObserver(measure)
    seen.observe(el)
    return () => seen.disconnect()
  }, [el])
  return [setEl, width]
}

/** One track's row: its overview drawn once, off screen, by the app's own waveform, and each piece of the mix shown as a
 *  window into it (without the minute line). */
function Picture({ track, windows, perHalf, width }: { track: FitTrack; windows: Chunk[]; perHalf: number; width: number }) {
  const source = useRef<HTMLDivElement>(null)
  const target = useRef<HTMLCanvasElement>(null)
  const duration = track.real.meta.durationSeconds
  const fin = track.game.fin
  const whole = Math.max(1, Math.round((duration / ((track.half[fin]! - track.half[0]!) / fin)) * perHalf))
  const deck = useMemo(() => realDeck(track.real, track.beats, 0), [track])
  const tint = useMemo(() => track.game.sec.map((h, i) => ({ startSeconds: timeAt(track.half, h), endSeconds: timeAt(track.half, track.game.sec[i + 1] ?? track.game.fin), color: fitColors.sections[i]!, opacity: 0.3 })), [track])
  useEffect(() => {
    const from = source.current?.querySelector('canvas')
    const to = target.current
    const ctx = to?.getContext('2d')
    if (!from || !to || !ctx || !width) return
    const dpr = window.devicePixelRatio || 1
    to.width = Math.floor(width * dpr)
    to.height = Math.floor(STRIP * dpr)
    ctx.fillStyle = fitColors.board
    ctx.fillRect(0, 0, to.width, to.height)
    const x = (h: number) => (timeAt(track.half, h) / duration) * from.width
    for (const w of windows) {
      ctx.drawImage(from, x(w.from), 0, x(w.from + w.len) - x(w.from), STRIP * dpr, w.at * perHalf * dpr, 0, w.len * perHalf * dpr, STRIP * dpr)
    }
  }, [track, windows, perHalf, width, whole, duration])
  return (
    <>
      <div ref={source} className="fit-source" style={{ width: whole, height: STRIP + 18 }} aria-hidden>
        <CDJOverview key={whole} source={deck.waveform} real={track.real} currentTimeSeconds={0} mode="threeBand" pxPerSecond={55} playheadRatio={0.27} minimal spans={tint} />
      </div>
      <canvas ref={target} className="fit-picture" style={{ width, height: STRIP }} aria-hidden />
    </>
  )
}

interface Piece { at: number; n: number; size: string; off: boolean; loop: { left: number; width: number; label: string; bad: boolean } | null; colors: (string)[]; aria: string }

/** The fragments of one track where they sound, and the names of its sections over them. */
function lane(result: Result, e: Evaluacion, arr: Arreglo, esA: boolean): { pieces: Piece[]; sections: { at: number; n: number; s: number; off: boolean }[] } {
  const { round } = result
  const game = esA ? round.A : round.B
  const own = esA ? round.pa : round.pb
  const tr: Tramos = esA ? arr.tw : arr.tb
  const shift = esA ? 0 : arr.off
  const pieces = tr.map((p): Piece => {
    const n = p.n + p.x
    const colors = Array.from({ length: n }, (_, k) => game.col[p.x ? lugar(Object.assign([{ ...p, t: 0 }], { dura: n }), k) : p.de + k] ?? null)
    const named = [...new Set(colors)].map((c) => (c ? t.colores[c]! : '')).filter(Boolean).join(t.coma)
    return {
      at: shift + p.t,
      n,
      size: quads(p.n),
      off: esA && p.t >= arr.sale,
      loop: p.x ? { left: (p.q - p.de) / n, width: p.x / n, label: `+${quads(p.x)}`, bad: e.fallas.some((f) => f.quien === cualDe(esA) && f.i === p.i) } : null,
      colors: colors.map((c) => toneHex(c)),
      aria: t.pieza(t.nombreDeTrack(SECC[own[p.i]!.s]!, cualDe(esA)), inQuads(p.n), p.x ? t.loopMas(inQuads(p.x)) : '', named),
    }
  })
  const starts: { at: number; s: number }[] = []
  let last = -1
  for (const p of tr) {
    if (own[p.i]!.s !== last) {
      last = own[p.i]!.s
      starts.push({ at: shift + p.t, s: last })
    }
  }
  const sections = starts.map((x, i) => ({ at: x.at, s: x.s, n: (starts[i + 1]?.at ?? shift + tr.dura) - x.at, off: esA && x.at >= arr.sale }))
  return { pieces, sections }
}

const strip = (colors: string[]): string => `linear-gradient(90deg, ${colors.map((c, i) => `${c} ${(i * 100) / colors.length}% ${((i + 1) * 100) / colors.length}%`).join(', ')})`

/** The point of a track that sounds at `h` of its pieces, -1 past the end. */
function pointIn(tr: Tramos, h: number): number {
  const whole = Math.floor(h)
  const at = lugar(tr, whole)
  return at < 0 ? -1 : at + h - whole
}

interface BoardProps {
  item: FitRound
  result: Result
  e: Evaluacion
  m: Mezcla
  arr: Arreglo
  cursor: number
  onJump: (h: number) => void
}

/** The black board: the two waveforms at the point that sounds, then the whole mix on one ruler. */
function Board({ item, result, e, m, arr, cursor, onJump }: BoardProps) {
  const [ref, width] = useWidth()
  const W = arr.W
  const perHalf = width / W
  const percent = (h: number) => `${(h / W) * 100}%`
  const all = useMemo(() => chunks(arr), [arr])
  const windows = useMemo(() => ({ a: all.filter((c) => c.deck === 0), b: all.filter((c) => c.deck === 1) }), [all])
  const a = cursor < arr.sale ? pointIn(arr.tw, cursor) : pointIn(arr.tw, Math.max(0, arr.sale - 0.001))
  const b = cursor < arr.off ? 0 : pointIn(arr.tb, cursor - arr.off)
  const spacing = (x: FitTrack) => (x.half[x.game.fin]! - x.half[0]!) / x.game.fin
  const zoom = (track: FitTrack, at: number, dim: boolean, scale: number, cual: 'A' | 'B') => {
    const deck = realDeck(track.real, track.beats, timeAt(track.half, at < 0 ? track.game.fin : at))
    return (
      <div className="fit-zoom" data-dim={dim || undefined} role="img" aria-label={t.waveformEnPunto(cual)}>
        <b>{cual}</b>
        <CDJWaveform source={deck.waveform} real={deck.real} currentTimeSeconds={deck.currentTime} beatTimes={deck.beatTimes} phraseSegments={deck.phraseSegments} mode="threeBand" pxPerSecond={55 * scale} playheadRatio={0.27} />
      </div>
    )
  }

  const together = e.k
    ? e.ev.flatMap((v) => [...(v.a ? [arr.en + v.h] : []), ...(v.b ? [arr.off + v.h] : [])]).map((h) => ({ h, both: false, union: false }))
    : e.ev.map((v) => ({ h: arr.en + v.h, both: v.a && v.b, union: e.d === 0 && e.ua === v.h }))
  const clashes: { from: number; to: number }[] = []
  for (let i = 0; i < e.largo;) {
    let j = i
    while (j < e.largo && e.col[j] === 0) j++
    if (j > i) clashes.push({ from: arr.en + i, to: arr.en + j })
    i = Math.max(j, i + 1)
  }

  const jump = (event: MouseEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    onJump(((event.clientX - box.left) / box.width) * W)
  }
  const key = (event: KeyboardEvent) => {
    const d = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
    if (!d) return
    event.preventDefault()
    onJump(Math.round(cursor) + d)
  }

  const row = (esA: boolean) => {
    const { pieces, sections } = lane(result, e, arr, esA)
    const track = esA ? item.a : item.b
    return (
      <div className="fit-row">
        <b>{cualDe(esA)}</b>
        <div className="fit-window">
          <Picture track={track} windows={esA ? windows.a : windows.b} perHalf={perHalf} width={width} />
          {sections.map((s) => <span key={s.at} className="fit-section" data-off={s.off || undefined} style={{ left: percent(s.at), width: percent(s.n), background: fitColors.sections[s.s] }}>{SECC[s.s]}</span>)}
          {pieces.map((p) => (
            <div key={p.at} className="fit-piece" data-off={p.off || undefined} style={{ left: percent(p.at), width: percent(p.n) }} role="img" aria-label={p.aria}>
              {p.loop && <i className="fit-loop" data-bad={p.loop.bad || undefined} style={{ left: `${p.loop.left * 100}%`, width: `${p.loop.width * 100}%` }}><s>{p.loop.label}</s></i>}
              <b>{p.size}</b>
              <u style={{ background: strip(p.colors) }} />
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="fit-board">
      {zoom(item.a, a, cursor >= arr.sale, 1, 'A')}
      {zoom(item.b, b, cursor < arr.off, spacing(item.b) / spacing(item.a), 'B')}
      <div className="fit-mix" ref={ref} data-mix={JSON.stringify([m.p, m.c ?? m.s])}>
        <div className="fit-ruler" role="slider" tabIndex={0} aria-label={t.puntoQueSuena} aria-valuemin={0} aria-valuemax={Math.round(W)} aria-valuenow={Math.round(cursor)} onClick={jump} onKeyDown={key}>
          {Array.from({ length: Math.floor(W / 2) + 1 }, (_, i) => <i key={i} style={{ left: percent(i * 2) }} />)}
        </div>
        <div className="fit-labels">
          <b style={{ left: percent(arr.off) }}>{t.play}</b>
          {arr.sale < arr.tw.dura && <b style={{ left: percent(arr.sale) }}>{t.cierreDeA}</b>}
        </div>
        {row(true)}
        <div className="fit-clashes">{clashes.map((c) => <i key={c.from} style={{ left: percent(c.from), width: percent(c.to - c.from) }} />)}</div>
        {row(false)}
        <div className="fit-foot" />
        {together.map((v, i) => <span key={i} className="fit-change" data-both={v.both || undefined} style={{ left: percent(v.h) }}>{v.union && <b>{t.union}</b>}</span>)}
        <span className="fit-cursor" style={{ left: percent(cursor) }} />
      </div>
    </div>
  )
}

const TONE = { ok: <Check aria-hidden />, ojo: <b aria-hidden>–</b>, mal: <X aria-hidden /> }

function Card({ name, value, of, list }: { name: string; value: number; of: number; list: Reason[] }) {
  return (
    <div className="fit-card">
      <div className="fit-card-head">
        <h3>{name}</h3>
        <span><b>{value}</b> {t.deMaximo(of)}</span>
      </div>
      <div className="pha-game-bar"><div style={{ width: `${(value / of) * 100}%` }} /></div>
      {list.map((r) => (
        <div className="fit-reason" data-tone={r.tone} key={r.text}>
          <span>{TONE[r.tone]}</span>
          <div>
            {r.text}
            {r.pairs?.map((p) => (
              <div className="fit-pair" key={p.text}>
                <i style={{ background: toneHex(p.a) }} />
                <i style={{ background: toneHex(p.b) }} />
                {p.text}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

interface Props {
  item: FitRound
  index: number
  total: number
  play: Play
  result: Result
  sound: SoundState
  player: () => FitPlayer | null
  onRepeat: () => void
  onNext: () => void
}

export default function FitResult({ item, index, total, play, result, sound, player, onRepeat, onNext }: Props) {
  const { round, mine } = result
  const [view, setView] = useState<View>(mine ? 'mine' : 'best')
  const both = useMemo(() => views(result), [result])
  const shown = view === 'mine' && mine ? { ...mine, arr: both.mine! } : { ...round.top, arr: both.best }
  const { m, e, arr } = shown
  const [cursor, setCursor] = useState(arr.union)
  const [sounding, setSounding] = useState(false)
  const [slide, setSlide] = useState<'' | 'right' | 'left'>('')
  const live = useRef({ arr, cursor, sounding })
  live.current = { arr, cursor, sounding }

  const stop = useRef(() => {})
  stop.current = () => {
    player()?.stop()
    setSounding(false)
  }
  const claimed = useRef(() => stop.current())

  const jump = (h: number, on = arr, start = true) => {
    const to = Math.max(0, Math.min(on.hasta - 0.05, h))
    setCursor(to)
    live.current.cursor = to
    if (!start || sound.kind !== 'ready') return
    claimPlayback(claimed.current)
    player()?.play(on, item.a, item.b, to)
    setSounding(true)
  }
  const toggle = () => {
    if (sounding) stop.current()
    else jump(cursor >= arr.hasta - 0.1 ? arr.off - 1 : cursor)
  }
  /** The other mix, at the same place relative to where the two tracks join. */
  const watch = (next: View) => {
    if (next === view || !mine) return
    const from = live.current.sounding ? player()!.position() : cursor
    const other = next === 'mine' ? both.mine! : both.best
    setSlide(next === 'best' ? 'right' : 'left')
    setView(next)
    jump(from - arr.union + other.union, other, live.current.sounding)
  }

  useEffect(() => {
    if (!sounding) return
    let frame = requestAnimationFrame(function follow() {
      const at = player()?.position() ?? 0
      if (at >= live.current.arr.hasta - 0.001) {
        stop.current()
        setCursor(live.current.arr.off)
        return
      }
      setCursor(at)
      frame = requestAnimationFrame(follow)
    })
    return () => cancelAnimationFrame(frame)
  }, [sounding, player])
  useEffect(() => {
    const onHidden = () => { if (document.hidden) stop.current() }
    document.addEventListener('visibilitychange', onHidden)
    const claim = claimed.current
    const halt = stop.current
    return () => {
      document.removeEventListener('visibilitychange', onHidden)
      releasePlayback(claim)
      halt()
    }
  }, [])

  const wins = !!mine && mine.e.total >= round.top.e.total
  const short = view === 'mine' && Object.values(play.loops).some((x) => x > 0 && x < 16)
  const why = reasons(round, m, e, short)
  const count = fragmentCount(play)
  const placed = marksRight(play)
  const falla = result.missing
    ? (result.late ? t.seAcabo : t.noSePuede) + (result.missing === 'apart' ? t.noSeJuntan : t.faltoMarcar({ pivot: t.losPivot, play: t.elPlay, close: t.elCierre }[result.missing]))
    : ''
  const names = (list: Bloque[]) => t.variosDe(list.map((x) => fragmentName(round, x.esA, x)).join(t.mas), cualDe(list[0]!.esA))

  return (
    <div className="fit-result pha-enter">
      <RoundHead energy={round.que} index={index} total={total} />
      <div className="fit-score" role="status">
        <span data-score>
          <span><strong>{mine ? mine.e.total : 0}</strong> {t.de100}</span>
          <small>{t.mezcla}</small>
        </span>
        {placed !== null && (
          <span>
            <span><strong>{placed}</strong> {t.de4}</span>
            <small>{t.marcas}</small>
          </span>
        )}
        {count && (
          <span>
            <span><strong>{count[0]}</strong> {t.deFragmentos(count[1], count[2])}</span>
            <small>{t.fragmentos}</small>
          </span>
        )}
        {wins && <p className="fit-explain">{t.esLoMejor}</p>}
        {falla && <p><b>{falla}</b> <span className="fit-explain">{t.abajoLaMejor}</span></p>}
        {mine && !wins && (
          <div className="fit-tabs" role="group" aria-label={t.queMezclaVer}>
            {([['mine', t.loQueHiciste, mine.e.total], ['best', t.comoDeberia, round.top.e.total]] as const).map(([key, label, points]) => (
              <button type="button" className="pha-fit-tab" key={key} aria-pressed={view === key} onClick={() => watch(key)}>{label}<b>{points}</b></button>
            ))}
          </div>
        )}
      </div>
      <div className="fit-wrap">
        <div key={view} className="fit-slide" data-from={slide || undefined}>
          <Board item={item} result={result} e={e} m={m} arr={arr} cursor={cursor} onJump={(h) => jump(h)} />
        </div>
        {mine && !wins && view === 'mine' && <button type="button" className="pha-fit-arrow right" aria-label={t.verComoDeberia} title={t.comoDeberia} onClick={() => watch('best')}><ArrowRight aria-hidden /></button>}
        {mine && !wins && view === 'best' && <button type="button" className="pha-fit-arrow left" aria-label={t.verLaTuya} title={t.loQueHiciste} onClick={() => watch('mine')}><ArrowLeft aria-hidden /></button>}
      </div>
      <div className="fit-controls">
        <Button data-play disabled={sound.kind !== 'ready'} onClick={toggle}>
          {sounding ? <Pause aria-hidden /> : <PlayIcon aria-hidden />}
          {sound.kind === 'loading' ? t.armando : sounding ? t.pausa : t.escuchar}
        </Button>
        <Button disabled={sound.kind !== 'ready'} onClick={() => jump(arr.union - 1)}>{t.irALaUnion}</Button>
        <span className="pha-game-hint">{t.leyendaLineas}</span>
      </div>
      {sound.kind === 'missing' && <p className="pha-game-hint" role="status">{t.sinArchivo(sound.deck)}</p>}
      {sound.kind === 'error' && <p className="pha-game-hint" role="status">{t.sinSonido}</p>}
      {sound.kind === 'ready' && sound.adrift.map((x) => <p className="pha-game-hint" role="status" key={x.deck}>{t.trackDe(x.deck)}: {t.bombosCorridos(x.ms)}</p>)}
      <div className="fit-cards">
        {CRITERIA.map((k) => <Card key={k} name={t.criterios[k]} value={e.pt[k]} of={PESOS[k]} list={why[k]} />)}
      </div>
      {view === 'mine' && result.matches.length > 0 && (
        <div className="fit-mine">
          <b>{t.tusMatches}</b>
          {result.matches.map((match) => {
            const how = match.ok ? t.encastran : match.toca ? t.noEncastran : t.noSuenanJuntos
            return (
              <div className="fit-reason" data-tone={match.ok ? 'ok' : 'mal'} key={`${match.a[0]!.id}-${match.b[0]!.id}`}>
                <span>{match.ok ? TONE.ok : TONE.mal}</span>
                <div>{t.matchDe(names(match.a), names(match.b), how)}</div>
              </div>
            )
          })}
        </div>
      )}
      <div className="fit-end">
        <div>
          {result.change && view === 'mine' && mine && (
            <div className="fit-change-one">
              <span><span>{mine.e.total}</span><ArrowRight aria-hidden /><b>{result.change.e.total}</b></span>
              <div>
                <p className="pha-game-hint">{t.conUnSoloCambio}</p>
                <p>{theChange(round, result.change)}</p>
              </div>
            </div>
          )}
        </div>
        <Button onClick={() => { stop.current(); onRepeat() }}>{t.corregirEsta}</Button>
        <Button kind="primary" data-next onClick={() => { stop.current(); onNext() }}>{index >= total ? t.verResultado : t.otraMezcla}</Button>
      </div>
    </div>
  )
}
