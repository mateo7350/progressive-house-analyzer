// One player of «Encastrar fragmentos»: the CDJ screen every game uses, with what was marked drawn on it. The waveforms
// are the app's own, untouched: marks and ranges go through their existing inputs, the rest is drawn over and under.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { colors, waveMarker } from '../../../app/theme'
import CDJScreen from '../../../dj-ui/CDJScreen'
import type { Marker } from '../../../dj-ui/markers'
import type { WaveformSpan } from '../../../dj-ui/CDJWaveform'
import { T } from '../../../texts'
import { realDeck } from '../../shared/deckState'
import { COLORS } from '../../shared/colorSystem'
import { bloques, type Ronda } from './encastre'
import { toneHex, type FitTrack } from './fitLibrary'
import { field, LOOPS, marks, matchNumbers, turn, type Play } from './fitPlay'
import { cualDe, fragmentName, LIME, sounding, type Correction } from './fitTell'
import { quadAt, timeAt } from './fitTime'

const t = T.mixTrainer.fitFragments

export interface DeckProps {
  round: Ronda
  track: FitTrack
  esA: boolean
  play: Play
  fixes: Correction[]
  /** A touch on the overview, at a point in half quadratures. */
  onTouch: (at: number, phase: 'down' | 'move' | 'up') => void
  onLoop: (loop: number, byKeyboard: boolean) => void
}

interface Range { de: number; a: number; color: string; opacity: number; label: string; stripe: boolean }

/** What is painted behind the overview: the corrections, the marked fragments or the fragments of the mix. */
function ranges({ round, esA, play, fixes }: DeckProps, hover: string): Range[] {
  const painted = (): Range[] => fixes.filter((c) => c.esA === esA && c.a > c.de)
    .map((c) => ({ de: c.de, a: c.a, color: c.color, opacity: play.cor === c.id ? 0.78 : play.cor > 0 ? 0.34 : 0.55, label: '', stripe: true }))
  const lime = (de: number, a: number, opacity: number, label = ''): Range => ({ de, a, color: LIME, opacity, label, stripe: false })
  if (play.step !== 'frag' && play.step !== 'mezcla') return painted()
  if (play.step === 'frag') {
    if (!play.read) return play[esA ? 'ma' : 'mb'].flatMap((y, i) => (y.a === null ? [] : [lime(y.de, y.a, i % 2 ? 0.34 : 0.22, String(i + 1))]))
    return [...play.read[cualDe(esA)].bien.map((p, i) => lime(p.de, p.a, i % 2 ? 0.24 : 0.14)), ...painted()]
  }
  const number = matchNumbers(play.une)
  return bloques(round, marks(play), esA).map((b, i) => {
    const n = number(b.id)
    const on = b.id === play.menu || (esA && b.id === play.sel)
    return lime(b.de, b.a, on ? 0.5 : b.id === hover ? 0.36 : n ? 0.28 : i % 2 ? 0.14 : 0.07, n ? String(n) : '')
  })
}

/** The lines: pivot, play and close, the fragment edges and where each correction goes. */
function lines({ round, track, esA, play, fixes }: DeckProps): Marker[] {
  const step = ['pivot', 'play', 'close', 'frag', 'mezcla'].indexOf(play.step)
  const found = new Map<number, { color: string; solid: boolean }>()
  const put = (h: number, color: string, solid: boolean) => { if (!found.has(h)) found.set(h, { color, solid }) }
  const pivot = esA ? play.pa : play.pb
  if (pivot !== null) found.set(pivot, { color: waveMarker.pivot, solid: step === 0 })
  if (esA && play.p !== null) found.set(play.p, { color: waveMarker.position, solid: step === 1 })
  if (!esA && play.c !== null) found.set(play.c, { color: waveMarker.close, solid: step === 2 })
  const own = fixes.filter((c) => c.esA === esA)
  if (step < 3) {
    for (const c of own) for (const x of c.lin) found.set(x, { color: c.color, solid: true })
  } else if (!play.read) {
    for (const y of play[esA ? 'ma' : 'mb']) {
      put(y.de, LIME, true)
      if (y.a !== null) put(y.a, LIME, true)
    }
  } else {
    if (step === 3) for (const c of own) for (const x of c.lin) put(x, c.color, true)
    const zone = esA ? [play.p!, Math.min(round.A.fin, play.pa! + play.c! - play.pb!)] : [0, play.c!]
    for (const p of step === 3 ? play.read[cualDe(esA)].bien : sounding(round, play, esA)) {
      for (const x of [p.de, p.a]) if (x >= zone[0]! && x <= zone[1]!) put(x, LIME, true)
    }
  }
  return [...found].map(([h, m]) => ({ timeSeconds: timeAt(track.half, h), label: '', color: m.color, style: m.solid ? ('solid' as const) : ('dashed' as const) }))
}

/** The section squares (A to E) and the memory cues, in the strip above each waveform. */
function strip(track: FitTrack): Marker[] {
  const sections = track.game.sec.map((h, i) => ({ timeSeconds: timeAt(track.half, h), label: '', shape: 'section' as const, letter: t.letters[i]!, color: toneHex(track.game.col[h]) }))
  const cues = track.cues.map((c) => ({ timeSeconds: c.time, label: '', shape: 'cue' as const, color: COLORS.find((x) => x.name === c.name)?.hex ?? colors.textFaint }))
  return [...cues, ...sections]
}

function useWidth(): [(el: HTMLDivElement | null) => void, number] {
  const [el, setEl] = useState<HTMLDivElement | null>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    if (!el) return
    const measure = () => setWidth(el.clientWidth)
    measure()
    const seen = new ResizeObserver(measure)
    seen.observe(el)
    return () => seen.disconnect()
  }, [el])
  return [setEl, width]
}

const R = 8.5
const LANE = 24

/** Under the overview: a numbered circle where each correction goes, and a line from where the mark had been put.
 *  Circles that would cover each other are pushed apart; a line still says where each one belongs. */
function Lane({ items, track, picked }: { items: Correction[]; track: FitTrack; picked: number }) {
  const [ref, width] = useWidth()
  const x = (h: number) => (timeAt(track.half, h) / track.real.meta.durationSeconds) * width
  const placed = items.map((c) => ({ c, at: x(c.en), p: Math.max(R, Math.min(width - R, x(c.en))) })).sort((a, b) => a.p - b.p)
  for (let pass = 0; pass < 6; pass++) {
    placed.forEach((o, i) => {
      const before = placed[i - 1]
      if (before && o.p - before.p < 2 * R + 1) {
        const move = (2 * R + 1 - o.p + before.p) / 2
        before.p = Math.max(R, before.p - move)
        o.p = Math.min(width - R, o.p + move)
      }
    })
  }
  const y = LANE - R - 1
  return (
    <div ref={ref} className="fit-lane">
      <svg width={width} height={LANE} aria-hidden>
        {placed.map(({ c, at, p }) => (
          <g key={c.id} stroke={c.color} fill={c.color} strokeWidth="2.5" strokeLinecap="round">
            <path d={`M${at} 0L${p} ${y}`} />
            {c.desde.map((from) => (
              <g key={from}>
                <path d={`M${x(from)} ${y}L${p} ${y}`} />
                <circle cx={x(from)} cy={y} r="3.5" stroke="none" />
              </g>
            ))}
          </g>
        ))}
        {placed.map(({ c, p }) => (
          <g key={c.id} data-fix={c.id}>
            <circle cx={p} cy={y} r={R} fill={c.color} stroke={picked === c.id ? waveMarker.position : 'none'} strokeWidth="2" />
            {c.ok
              ? <path d={`M${p - 3.7} ${y + 0.15}l2.6 2.6 4.8-5.5`} fill="none" stroke={waveMarker.onSectionLight} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              : <text x={p} y={y + 0.5} textAnchor="middle" dominantBaseline="middle" fontSize="11" fontWeight="800" fill={waveMarker.onSectionLight}>{c.n}</text>}
          </g>
        ))}
      </svg>
    </div>
  )
}

/** The loop menu, hanging from the fragment it belongs to. */
function LoopMenu({ props }: { props: DeckProps }) {
  const { round, track, esA, play, onLoop } = props
  const block = bloques(round, marks(play), esA).find((b) => b.id === play.menu)
  if (!block) return null
  const name = t.nombreDeTrack(fragmentName(round, esA, block), cualDe(esA))
  const x = `${(timeAt(track.half, (block.de + block.a) / 2) / track.real.meta.durationSeconds) * 100}%`
  const chosen = play.loops[block.id] ?? 0
  return (
    <div className="fit-menu-at">
      <i className="fit-pointer" style={{ left: x }} />
      <div className="fit-pop" role="group" aria-label={t.loopDeQue(name)} style={{ left: `clamp(152px, ${x}, calc(100% - 152px))` }}>
        <p>
          <b>{name}</b>
          <span>{t.cuantosPulsos}</span>
        </p>
        <div>
          {LOOPS.map((v) => (
            <button type="button" className="pha-fit-loop" key={v} aria-pressed={chosen === v} aria-label={v ? t.loopDe(v) : t.sinLoop} onClick={(e) => onLoop(v, e.detail === 0)}>
              {v || t.sinLoop}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

export default function FitDeck(props: DeckProps) {
  const { round, track, esA, play, fixes, onTouch } = props
  const [hover, setHover] = useState('')
  const duration = track.real.meta.durationSeconds
  const key = field(play, esA)
  const mixing = play.step === 'mezcla'
  const takes = key !== null || (mixing && turn(play) === esA)

  const at = timeAt(track.half, esA ? play.focusA : play.focusB)
  const deck = useMemo(() => realDeck(track.real, track.beats, at), [track, at])
  const painted = ranges(props, hover)
  const percent = (h: number) => `${(timeAt(track.half, h) / duration) * 100}%`
  const span = (r: Range): WaveformSpan => ({ startSeconds: timeAt(track.half, r.de), endSeconds: timeAt(track.half, r.a), color: r.color, opacity: r.opacity })
  // the part of the track that sounds in the mix, lit while its fragments are marked and matched
  const zone: WaveformSpan[] = play.step === 'frag' || mixing
    ? [{ startSeconds: timeAt(track.half, esA ? play.p! : 0), endSeconds: timeAt(track.half, esA ? Math.min(round.A.fin, play.pa! + play.c! - play.pb!) : play.c!), color: waveMarker.position, opacity: 0.2 }]
    : []
  const overviewSpans = [...zone, ...painted.map(span)]
  const markers = [...lines(props), ...strip(track)]
  const own = fixes.filter((c) => c.esA === esA)

  const release = useRef<() => void>(() => {})
  release.current = () => { if (play.hand) onTouch(0, 'up') }
  useEffect(() => {
    // a touch the system takes away (not released): what is marked stays where it is
    const cancel = () => release.current()
    window.addEventListener('pointercancel', cancel)
    return () => window.removeEventListener('pointercancel', cancel)
  }, [])

  const under = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!mixing || e.pointerType !== 'mouse') return
    const canvas = e.target as HTMLElement
    if (!canvas.classList.contains('cdj-overview-canvas')) { setHover(''); return }
    const box = canvas.getBoundingClientRect()
    const h = quadAt(track.half, ((e.clientX - box.left) / box.width) * duration)
    setHover(bloques(round, marks(play), esA).find((b) => h >= b.de && h < b.a)?.id ?? '')
  }

  return (
    <section className="fit-deck" aria-label={esA ? t.trackA : t.trackB} data-deck={cualDe(esA)} data-takes={takes || undefined} data-marks={key !== null || mixing || undefined} onPointerMove={under} onPointerLeave={() => setHover('')}>
      <CDJScreen
        deck={deck}
        mode="threeBand"
        isMaster={esA}
        markers={markers}
        markStrip
        markSections
        minimal
        clockSeconds={0}
        noSourceTag
        overviewSpans={overviewSpans}
        onOverviewPointer={key !== null || mixing ? (frac, phase) => onTouch(quadAt(track.half, frac * duration), phase) : undefined}
        overviewOver={(
          <>
            {painted.filter((r) => r.stripe).map((r, i) => <i key={i} className="fit-stripe" style={{ left: percent(r.de), width: `calc(${percent(r.a)} - ${percent(r.de)})`, background: r.color }} />)}
            {painted.filter((r) => r.label).map((r, i) => <b key={i} className="fit-number" style={{ left: percent(r.de), color: LIME }}>{r.label}</b>)}
          </>
        )}
        overviewUnder={(
          <>
            {/* a deck with nothing to correct keeps the same room, so both stay the same height */}
            {own.length > 0 ? <Lane items={own} track={track} picked={play.cor} /> : fixes.length > 0 && <div className="fit-lane" />}
            {mixing && play.menu.startsWith(cualDe(esA)) && <LoopMenu props={props} />}
          </>
        )}
      />
    </section>
  )
}
