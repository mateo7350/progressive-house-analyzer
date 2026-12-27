// One row of «Listos para escribir»: mark, name, «Nuevo» / «Cambia», the colours from start to end and what happens to
// the loop playlists; opened, today against how it will be and only what changes.
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import { Check, ChevronDown } from 'lucide-react'
import type { ReactNode } from 'react'
import { REKORDBOX_COLOR_HEX, colors, dotEdge, transitionOf } from '../app/theme'
import { useTiming } from '../app/useTiming'
import { Checkbox } from '../app/ui/Checkbox'
import { Button } from '../app/ui/Button'
import { Notice } from '../app/Notice'
import { T } from '../texts'
import type { LoopKey, WriteTrack } from '../api/reviewSchemas'
import { changeLines, colourWord, labelPlaces, loopColour, segments, slidingSegments, type PlaylistLine, type Segment } from './writeScreenLogic'

const t = T.prepare.writeScreen
const fill = (colour: string | null): string => (colour ? REKORDBOX_COLOR_HEX[colour] : undefined) ?? colors.stripEmpty
const piece = (s: { left: number; width: number; colour: string | null }) => ({ left: `${s.left}%`, width: `calc(${s.width}% - ${s.width > 0 ? 2 : 0}px)`, backgroundColor: fill(s.colour) })
/** the dark ground the colours sit on, with a rim: only seen in the light mode (yellow is not visible on white) */
const frame = { background: colors.stripBase, borderRadius: 3, boxShadow: `0 0 0 3px ${colors.stripBase}` }

/** `isNew`: a colour that was not there before grows into its place (a strip that never changes does not move at all). */
export function Strip({ pieces, height = 8, label, dimmed = false, isNew }: { pieces: Segment[]; height?: number; label?: string; dimmed?: boolean; isNew?: (i: number) => boolean }) {
  const { explain } = useTiming()
  return (
    <span data-write-strip role="img" aria-label={label ?? t.tira(pieces.map((p) => colourWord(p.colour)).join(', '))}
      style={{ display: 'block', position: 'relative', flex: '1 1 260px', minWidth: 0, height, ...frame }}>
      {pieces.map((p, i) => (isNew
        ? <m.span key={p.left} data-new-cue={isNew(i) ? '' : undefined} initial={isNew(i) ? { scaleX: 0 } : false} animate={{ scaleX: 1 }} transition={explain}
            style={{ position: 'absolute', top: 0, bottom: 0, borderRadius: 2, ...piece(p), originX: 0 }} />
        : <span key={i} style={{ position: 'absolute', top: 0, bottom: 0, borderRadius: 2, ...piece(p), opacity: dimmed ? 0.6 : 1 }} />))}
    </span>
  )
}

function Dot({ colour }: { colour: string }) {
  return <span aria-hidden="true" style={{ flex: 'none', width: 10, height: 10, borderRadius: 3, background: fill(colour), boxShadow: dotEdge }} />
}

function Group({ word, loops, nameOf }: { word: string; loops: LoopKey[]; nameOf: (l: LoopKey) => string }) {
  if (!loops.length) return null
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
      <span style={{ color: colors.textFaint }}>{word}</span>
      {loops.map((l) => <span key={String(l)} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600 }}><Dot colour={loopColour(l)} />{nameOf(l)}</span>)}
    </span>
  )
}

/** «Entra a», «Sale de», or where it stays. `line` null = not worked out yet. */
export function Playlists({ line, pending, nameOf }: { line: PlaylistLine | null; pending: boolean; nameOf: (l: LoopKey) => string }) {
  const none = line && !line.enters.length && !line.leaves.length && !line.stays.length
  return (
    <span data-write-playlists style={{ flex: '0 1 300px', display: 'flex', flexWrap: 'wrap', gap: '4px 16px', fontSize: 14 }}>
      {pending && <span style={{ color: colors.textFaint }}>{t.calculandoPlaylists}</span>}
      {line && <span data-loops-enter style={{ display: 'contents' }}><Group word={t.entraA} loops={line.enters} nameOf={nameOf} /></span>}
      {line && <span data-loops-leave style={{ display: 'contents' }}><Group word={t.saleDe} loops={line.leaves} nameOf={nameOf} /></span>}
      {line && !line.enters.length && !line.leaves.length && <Group word={t.sigueEn} loops={line.stays} nameOf={nameOf} />}
      {none && <span style={{ color: colors.textFaint }}>{t.sinPlaylist}</span>}
    </span>
  )
}

function Detail({ x, ownCues, onOpen }: { x: WriteTrack; ownCues: number; onOpen: () => void }) {
  const { explain } = useTiming()
  const label = (text: string, strong: boolean) => <span style={{ flex: '0 0 92px', fontSize: 14, color: strong ? colors.text : colors.textFaint, fontWeight: strong ? 700 : 500 }}>{text}</span>
  return (
    <div data-write-detail style={{ padding: '6px 18px 18px 56px', display: 'flex', flexDirection: 'column', gap: 14 }}>
      {x.kind === 'change' && (
        <div data-write-today style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          {label(t.hoy, false)}
          <Strip pieces={segments(x.today.strip, x.durationMs)} height={22} dimmed />
        </div>
      )}
      <div data-write-after style={{ display: 'flex', alignItems: 'flex-end', gap: 16 }}>
        {label(t.vaAQuedar, true)}
        <span role="img" aria-label={t.tira(x.after.strip.map((c) => colourWord(c.color)).join(', '))} style={{ position: 'relative', flex: 1, minWidth: 0, height: 42 }}>
          {labelPlaces(x.after.sections, x.durationMs).map((s) => <span key={s.name} data-write-section={s.name} style={{ position: 'absolute', top: 0, left: `${s.left}%`, fontSize: 12, whiteSpace: 'nowrap', color: colors.textDim }}>{s.name}</span>)}
          <span style={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: 22, ...frame }}>
            {slidingSegments(x).map((s, i) => <m.span key={i} initial={piece(s.from)} animate={piece(s)} transition={explain} style={{ position: 'absolute', top: 0, bottom: 0, borderRadius: 2 }} />)}
          </span>
        </span>
      </div>
      <ul data-write-changes style={{ listStyle: 'none', margin: 0, padding: '0 0 0 108px', display: 'flex', flexDirection: 'column', gap: 5, fontSize: 14 }}>
        {changeLines(x, ownCues).map((line, i) => (
          <li key={i} style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
            <span style={{ flex: '0 0 168px', color: colors.textFaint }}>{line.what}</span><span>{line.how}</span>
          </li>
        ))}
      </ul>
      <div style={{ paddingLeft: 108 }}><Button kind="text" data-row-open onClick={onOpen}>{t.abrirTrack}</Button></div>
    </div>
  )
}

export function Tick() {
  return (
    <span role="img" aria-label={t.escritoYRevisado} data-write-tick style={{ display: 'grid', placeItems: 'center', width: 22, height: 22, borderRadius: '50%', background: colors.lime, color: colors.onLime }}>
      <Check size={14} strokeWidth={3} aria-hidden />
    </span>
  )
}

interface RowProps {
  x: WriteTrack
  marked: boolean
  open: boolean
  /** Rekordbox not read yet: the row shows the saved plan, and nothing can be chosen or opened. */
  comparing?: boolean
  /** null: not writing. */
  writing: null | 'waiting' | 'verified'
  ownCues: number
  notes: string[]
  playlists: ReactNode
  onMark: (on: boolean) => void
  onToggle: () => void
  onOpen: () => void
}

export function WriteRow({ x, comparing = false, marked, open, writing, ownCues, notes, playlists, onMark, onToggle, onOpen }: RowProps) {
  const writable = x.status === 'WOULD_WRITE'
  return (
    <m.li data-write-row={x.key} data-write-kind={x.kind} exit={{ height: 0, opacity: 0 }} style={{ overflow: 'hidden', borderBottom: `1px solid ${colors.divider}` }}>
      <div className="pha-write-row" style={{ display: 'flex', alignItems: 'flex-start' }}>
        <span style={{ flex: 'none', width: 24, padding: '15px 0 0 18px', display: 'flex', justifyContent: 'center' }}>
          {writing === null ? <Checkbox data-write-mark aria-label={t.escribir(x.name)} checked={writable && marked} disabled={!writable || comparing} onChange={(e) => onMark(e.target.checked)} />
            : writing === 'verified' ? <Tick />
              : marked && <span role="img" aria-label={t.escribiendoFila} style={{ width: 8, height: 8, marginTop: 6, borderRadius: '50%', background: colors.lime }} />}
        </span>
        <button type="button" data-write-toggle aria-expanded={open} disabled={writing !== null || comparing} onClick={onToggle}
          style={{ flex: 1, minWidth: 0, padding: '14px 18px 15px 14px', border: 0, background: 'transparent', color: colors.text, fontFamily: 'inherit', textAlign: 'left', cursor: writing === null && !comparing ? 'pointer' : 'default', display: 'flex', flexDirection: 'column', gap: 10, opacity: writable && !marked ? 0.7 : 1 }}>
          <span style={{ display: 'flex', alignItems: 'baseline', gap: 14 }}>
            <span data-write-name style={{ flex: 1, minWidth: 0, fontSize: 15, fontWeight: 700 }}>{x.name}</span>
            {/* «Nuevo» or «Cambia» is only known once compared: its place is kept, so nothing moves when it arrives */}
            <span style={{ flex: 'none', visibility: comparing ? 'hidden' : 'visible', fontSize: 14, fontWeight: x.kind === 'change' ? 800 : 500, color: x.kind === 'change' ? colors.text : colors.textFaint }}>{x.kind === 'change' ? t.cambia : t.nuevo}</span>
            <ChevronDown size={16} aria-hidden style={{ flex: 'none', alignSelf: 'center', transform: open ? 'rotate(180deg)' : 'none', transition: transitionOf('transform') }} />
          </span>
          <span style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 24px' }}>
            <Strip pieces={segments(x.after.strip, x.durationMs)} />
            {playlists}
          </span>
        </button>
      </div>
      {notes.map((n) => <Notice kind="warn" key={n} data-write-note style={{ fontSize: 13, padding: '0 18px 12px 56px' }}>{n}</Notice>)}
      <AnimatePresence initial={false}>
        {open && writing === null && (
          <m.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} style={{ overflow: 'hidden' }}>
            <Detail x={x} ownCues={ownCues} onOpen={onOpen} />
          </m.div>
        )}
      </AnimatePresence>
    </m.li>
  )
}
