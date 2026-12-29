// One playlist (or list) as a table, in its own order unless a column header is clicked: sorting is only a way of
// looking, nothing in Rekordbox changes. In the playlist's own order, a thin line between two tracks puts side by side
// what meets there - BPM difference, both keys, last colour of one and first of the next. Data only, no verdict.
// A narrow window hides the stars first, then the colour and the duration.
// «Cambiar el orden» is this same table in another mode: the rows stay where they are, with their height; the number
// gets a handle, «Estado» gives its place to up, down and take out, and a row can be dragged from anywhere on it.
import { Fragment, memo, useCallback, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import * as m from 'motion/react-m'
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, CircleAlert, GripVertical, X } from '../app/ui/icons'
import { colors } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { formatDuration, junction, type Junction, type Sort, type SortColumn, type TrackRow } from './playlistView'
import { Dot, HarmonicStrip, Stars } from './trackBits'
import { T } from '../texts'
import { Checkbox } from '../app/ui/Checkbox'
import { Button } from '../app/ui/Button'

const th: CSSProperties = { padding: '8px 8px', fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden' }
const td: CSSProperties = { padding: '9px 8px', verticalAlign: 'middle', overflow: 'hidden', whiteSpace: 'nowrap', textOverflow: 'ellipsis' }
const clip: CSSProperties = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }

/** What the width of the table has room for. */
export interface Columns { stars: boolean; extra: boolean; tight: boolean }
const columnsFor = (width: number): Columns => ({ stars: width >= 760, extra: width >= 660, tight: width < 600 })

/** The line under a track: what meets the next one. */
function JunctionLine({ j }: { j: Junction }) {
  const t = T.library.playlistTable
  return (
    <span style={{ display: 'inline-flex', gap: 16, alignItems: 'center' }}>
      <span>{j.bpmDiff === null ? t.bpm2 : t.bpm(j.bpmDiff > 0 ? '+' : '', j.bpmDiff)}</span>
      <span>{j.toneA ?? '—'} → {j.toneB ?? '—'}</span>
      <span style={{ display: 'inline-flex', gap: 5, alignItems: 'center' }}>
        <Dot color={j.lastColorA} title={t.ultimoColorDelDeArriba} /> <Dot color={j.firstColorB} title={t.primerColorDelDeAbajo} />
      </span>
    </span>
  )
}

/** The place of a row, which turns into its box under the pointer, with the keyboard or once something is chosen. */
export function Pick({ number, label, checked, disabled, title, onChange }: { number: number | null; label: string; checked: boolean; disabled: boolean; title?: string | undefined; onChange: () => void }) {
  return (
    <span className="pha-pick" title={title} onClick={(e) => e.stopPropagation()}>
      <Checkbox aria-label={label} checked={checked} disabled={disabled} onChange={onChange} />
      <span aria-hidden style={{ color: colors.textFaint, fontSize: 12 }}>{number ?? ''}</span>
    </span>
  )
}

/** What the table needs while the order is being changed. */
export interface Ordering {
  /** nothing can be touched: the new order is being written */
  busy: boolean
  /** the track under the pointer's drag (Rekordbox's id) */
  dragging: string | null
  onDragStart: (index: number, id: string) => void
  onDragEnd: () => void
  onMove: (index: number, by: -1 | 1) => void
  onTake: (index: number) => void
}

function OrderButton({ label, disabled, onClick, children }: { label: string; disabled: boolean; onClick: () => void; children: ReactNode }) {
  return <Button kind="text" className="pha-order-btn" aria-label={label} title={label} disabled={disabled} onClick={onClick}>{children}</Button>
}

/** One track: its row and the line to the next one. `order` while the order is being changed, `choose` otherwise. */
interface LinesProps {
  r: TrackRow
  next: TrackRow | undefined
  junctions: boolean
  index: number
  columns: number
  shown: Columns
  order?: { busy: boolean; dragging: boolean; last: boolean; on: Pick<Ordering, 'onDragStart' | 'onDragEnd' | 'onMove' | 'onTake'> }
  choose?: { id: string | null; chosen: boolean; expanded: boolean; open: () => void; toggle: () => void }
}

function TrackLines({ r, next, junctions, index: i, columns, shown, order, choose }: LinesProps) {
  const t = T.library.biblio
  const o = T.library.playlistOrderEditor
  const moving = order && !order.busy ? order : null
  const name = (
    <>
      <div style={{ ...clip, fontWeight: 700, fontSize: 14 }}>{r.title}</div>
      <div style={{ ...clip, color: colors.textDim, fontSize: 12 }}>{artistLabel(r.artist)}</div>
    </>
  )
  return (
    <Fragment>
      <tr
        data-track-row
        data-order-row={order ? r.contentId : undefined}
        className={order ? 'pha-lib-row pha-order-row' : 'pha-lib-row'}
        draggable={moving ? true : undefined}
        onDragStart={moving ? (e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', r.contentId ?? ''); moving.on.onDragStart(i, r.contentId ?? '') } : undefined}
        onDragEnd={moving?.on.onDragEnd}
        onClick={choose?.open}
        aria-selected={choose?.expanded ?? false}
        data-picked={choose?.chosen ?? false}
        data-dragging={order?.dragging ? true : undefined}
        style={{ borderTop: i > 0 && !junctions ? `1px solid ${colors.divider}` : undefined }}
      >
        <td style={{ ...td, textAlign: 'center', padding: '9px 4px' }}>
          {order ? (
            <span className="pha-order-place" title={t.arrastrar(r.title)}>
              <GripVertical aria-hidden />
              <span>{r.position}</span>
            </span>
          ) : choose && (
            <Pick number={r.position} label={t.elegir(r.title)} checked={choose.chosen} disabled={choose.id === null} title={choose.id === null ? T.library.playlistTable.phaNoConoceEsteTema : undefined} onChange={choose.toggle} />
          )}
        </td>
        <td style={td} title={`${r.title} — ${artistLabel(r.artist)}`}>
          {order
            ? <div className="pha-title-still">{name}</div>
            : <button type="button" className="pha-title-button" onClick={(e) => { e.stopPropagation(); choose?.open() }}>{name}</button>}
        </td>
        <td style={td}>{r.bpm !== null ? Math.round(r.bpm * 10) / 10 : '—'}</td>
        <td style={td}>{r.tone ?? '—'}</td>
        <td style={td}><HarmonicStrip segments={r.segments} durationSeconds={r.durationSeconds} pending={r.pending} /></td>
        {shown.stars && <td style={td}><Stars rating={r.rating} /></td>}
        {shown.extra && <td style={td}><Dot color={r.color} /></td>}
        {shown.extra && <td style={td}>{formatDuration(r.durationSeconds)}</td>}
        {order ? (
          <td data-order-actions style={{ ...td, padding: '0 4px', textAlign: 'right' }}>
            <span style={{ display: 'inline-flex', gap: 8, verticalAlign: 'middle' }}>
              <OrderButton label={o.subir} disabled={order.busy || i === 0} onClick={() => order.on.onMove(i, -1)}><ChevronUp aria-hidden /></OrderButton>
              <OrderButton label={o.bajar} disabled={order.busy || order.last} onClick={() => order.on.onMove(i, 1)}><ChevronDown aria-hidden /></OrderButton>
              <OrderButton label={o.sacarDeLaPlaylist} disabled={order.busy} onClick={() => order.on.onTake(i)}><X aria-hidden /></OrderButton>
            </span>
          </td>
        ) : (
          <td data-status style={{ ...td, color: r.status.tone === 'neutral' ? colors.textFaint : colors.text }} title={r.status.stale ? `${r.status.label} · ${T.library.libraryPlaylists.desactualizado}` : r.status.label}>
            {r.status.tone === 'danger' && <CircleAlert aria-hidden style={{ marginRight: 4, verticalAlign: -2 }} />}
            {r.status.label}
            {r.status.stale && r.status.label !== T.library.libraryPlaylists.desactualizado && <div style={{ fontSize: 11, color: colors.textFaint }}>{T.library.libraryPlaylists.desactualizado}</div>}
          </td>
        )}
      </tr>
      {next && (
        <tr data-junction aria-hidden style={{ borderBottom: `1px solid ${colors.divider}`, color: colors.textFaint, fontSize: 11.5 }}>
          <td />
          <td colSpan={columns - 1} style={{ padding: '0 8px 6px' }}><JunctionLine j={junction(r, next)} /></td>
        </tr>
      )}
    </Fragment>
  )
}

const sameTrack = (a: TrackRow | undefined, b: TrackRow | undefined): boolean =>
  a === b || (!!a && !!b && (Object.keys(a) as Array<keyof TrackRow>).every((k) => a[k] === b[k]))

/** A body per track, so that the others can be seen making room. Drawn again only when what it shows changes: with a
 *  hundred tracks, drawing them all on every move is felt. A row that changes place gets a new `index`, so it slides. */
const OrderBody = memo(function OrderBody(props: LinesProps) {
  return <m.tbody layout="position"><TrackLines {...props} /></m.tbody>
}, (a, b) => sameTrack(a.r, b.r) && sameTrack(a.next, b.next) && a.index === b.index && a.junctions === b.junctions && a.columns === b.columns && a.shown === b.shown
  && a.order?.busy === b.order?.busy && a.order?.dragging === b.order?.dragging && a.order?.last === b.order?.last && a.order?.on === b.order?.on)

export default function PlaylistTable({ rows, junctions, sort, onSort, picked, pickId, onToggle, openKey, onOpen, ordering, children }: {
  rows: TrackRow[]
  junctions: boolean
  sort: Sort | null
  onSort: (column: SortColumn) => void
  /** what is chosen, by `pickId` */
  picked: ReadonlySet<string>
  /** null = this row cannot be chosen (PHA does not know it and Rekordbox gives no id) */
  pickId: (row: TrackRow) => string | null
  onToggle: (id: string) => void
  openKey: string | null
  onOpen: (row: TrackRow) => void
  /** «Cambiar el orden»: `rows` are the draft, in its order */
  ordering?: Ordering | undefined
  /** Extra rows after the tracks (imports PHA has not analyzed, nothing found). */
  children?: (columns: number, shown: Columns) => ReactNode
}) {
  const [shown, setShown] = useState<Columns>({ stars: true, extra: true, tight: false })
  const measure = useCallback((el: HTMLDivElement | null) => {
    if (!el) return
    const observer = new ResizeObserver(() => {
      const next = columnsFor(el.clientWidth)
      setShown((now) => (now.stars === next.stars && now.extra === next.extra && now.tight === next.tight ? now : next))
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const columns = 6 + (shown.stars ? 1 : 0) + (shown.extra ? 2 : 0)
  const picking = picked.size > 0
  const t = T.library.biblio
  const head = (column: SortColumn, label: string) => ordering ? label : (
    <button type="button" onClick={() => onSort(column)} style={{ background: 'transparent', border: 'none', padding: 0, cursor: 'pointer', font: 'inherit', color: sort?.column === column ? colors.text : 'inherit' }}>
      {label}{sort?.column === column && (sort.descending ? <ArrowDown style={{ verticalAlign: -4, marginLeft: 2 }} /> : <ArrowUp style={{ verticalAlign: -4, marginLeft: 2 }} />)}
    </button>
  )
  // what the order rows are given stays the same between renders, so a move only draws again the rows it changes
  const latest = useRef(ordering)
  useLayoutEffect(() => { latest.current = ordering })
  const [on] = useState(() => ({
    onDragStart: (index: number, id: string) => latest.current?.onDragStart(index, id),
    onDragEnd: () => latest.current?.onDragEnd(),
    onMove: (index: number, by: -1 | 1) => latest.current?.onMove(index, by),
    onTake: (index: number) => latest.current?.onTake(index),
  }))
  const lines = (r: TrackRow, i: number): ReactNode => {
    const id = pickId(r)
    const chosen = id !== null && picked.has(id)
    const open = () => (picking ? id !== null && onToggle(id) : onOpen(r))
    return (
      <TrackLines key={r.rowKey} r={r} next={junctions ? rows[i + 1] : undefined} junctions={junctions} index={i} columns={columns} shown={shown}
        choose={{ id, chosen, expanded: !picking && openKey === r.rowKey, open, toggle: () => { if (id !== null) onToggle(id) } }} />
    )
  }
  return (
    <div ref={measure}>
      <table data-playlist-table className={picking ? 'pha-picking' : undefined} style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, tableLayout: 'fixed' }}>
        <colgroup>
          <col style={{ width: shown.tight ? 46 : 56 }} />
          <col />
          <col style={{ width: shown.tight ? 44 : 56 }} />
          <col style={{ width: shown.tight ? 44 : 52 }} />
          <col style={{ width: shown.tight ? '17%' : '22%' }} />
          {shown.stars && <col style={{ width: 92 }} />}
          {shown.extra && <col style={{ width: 28 }} />}
          {shown.extra && <col style={{ width: 62 }} />}
          <col style={{ width: shown.tight ? 130 : 158 }} />
        </colgroup>
        <thead>
          <tr style={{ textAlign: 'left', color: colors.textFaint, borderBottom: `1px solid ${colors.divider}`, fontSize: 12, background: colors.bg, position: 'sticky', top: 0, zIndex: 1 }}>
            <th style={th} aria-label="#" />
            <th style={th}>{head('title', t.columnaTitulo)}</th>
            <th style={th}>{head('bpm', 'BPM')}</th>
            <th style={th}>{head('tone', t.columnaTono)}</th>
            <th style={th}>{t.columnaArmonia}</th>
            {shown.stars && <th style={th}>{head('rating', t.columnaEstrellas)}</th>}
            {shown.extra && <th style={th} />}
            {shown.extra && <th style={th}>{head('duration', t.columnaDura)}</th>}
            <th style={th}>{!ordering && head('status', t.columnaEstado)}</th>
          </tr>
        </thead>
        {ordering
          // a body per track, so that the others can be seen making room
          ? rows.map((r, i) => (
            <OrderBody key={r.contentId} r={r} next={junctions ? rows[i + 1] : undefined} junctions={junctions} index={i} columns={columns} shown={shown}
              order={{ busy: ordering.busy, dragging: ordering.dragging === r.contentId, last: i === rows.length - 1, on }} />
          ))
          : <tbody>{rows.map(lines)}{children?.(columns, shown)}</tbody>}
      </table>
    </div>
  )
}
