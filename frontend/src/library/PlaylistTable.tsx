// One playlist (or list) as a table, in its own order unless a column header is clicked: sorting is only a way of
// looking, nothing in Rekordbox changes. In the playlist's own order, a thin line between two tracks puts side by side
// what meets there - BPM difference, both keys, last colour of one and first of the next. Data only, no verdict.
// A narrow window hides the stars first, then the colour and the duration.
import { Fragment, useCallback, useState, type CSSProperties, type ReactNode } from 'react'
import { CircleAlert } from 'lucide-react'
import { colors } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { formatDuration, junction, type Junction, type Sort, type SortColumn, type TrackRow } from './playlistView'
import { Dot, HarmonicStrip, Stars } from './trackBits'
import { T } from '../texts'
import { Checkbox } from '../app/ui/Checkbox'

const th: CSSProperties = { padding: '8px 8px', fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden' }
const td: CSSProperties = { padding: '9px 8px', verticalAlign: 'middle', overflow: 'hidden', whiteSpace: 'nowrap', textOverflow: 'ellipsis' }
const clip: CSSProperties = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }

/** What the width of the table has room for. */
export interface Columns { stars: boolean; extra: boolean; tight: boolean }
const columnsFor = (width: number): Columns => ({ stars: width >= 760, extra: width >= 660, tight: width < 600 })

/** The line under a track: what meets the next one. */
export function JunctionLine({ j }: { j: Junction }) {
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

export default function PlaylistTable({ rows, junctions, sort, onSort, picked, pickId, onToggle, openKey, onOpen, children }: {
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
  const head = (column: SortColumn, label: string) => (
    <button type="button" onClick={() => onSort(column)} style={{ background: 'transparent', border: 'none', padding: 0, cursor: 'pointer', font: 'inherit', color: sort?.column === column ? colors.text : 'inherit' }}>
      {label}{sort?.column === column ? (sort.descending ? ' ↓' : ' ↑') : ''}
    </button>
  )
  return (
    <div ref={measure}>
      <table data-playlist-table className={picking ? 'pha-picking' : undefined} style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, tableLayout: 'fixed' }}>
        <colgroup>
          <col style={{ width: shown.tight ? 42 : 44 }} />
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
            <th style={th}>{head('status', t.columnaEstado)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const id = pickId(r)
            const chosen = id !== null && picked.has(id)
            const next = junctions ? rows[i + 1] : undefined
            const open = () => (picking ? id !== null && onToggle(id) : onOpen(r))
            return (
              <Fragment key={r.rowKey}>
                <tr
                  data-track-row
                  className="pha-lib-row"
                  onClick={open}
                  aria-selected={!picking && openKey === r.rowKey}
                  data-picked={chosen}
                  style={{ borderTop: i > 0 && !junctions ? `1px solid ${colors.divider}` : undefined }}
                >
                  <td style={{ ...td, textAlign: 'center' }}>
                    <Pick number={r.position} label={t.elegir(r.title)} checked={chosen} disabled={id === null} title={id === null ? T.library.playlistTable.phaNoConoceEsteTema : undefined} onChange={() => { if (id !== null) onToggle(id) }} />
                  </td>
                  <td style={td} title={`${r.title} — ${artistLabel(r.artist)}`}>
                    <button type="button" className="pha-title-button" onClick={(e) => { e.stopPropagation(); open() }}>
                      <div style={{ ...clip, fontWeight: 700, fontSize: 14 }}>{r.title}</div>
                      <div style={{ ...clip, color: colors.textDim, fontSize: 12 }}>{artistLabel(r.artist)}</div>
                    </button>
                  </td>
                  <td style={td}>{r.bpm !== null ? Math.round(r.bpm * 10) / 10 : '—'}</td>
                  <td style={td}>{r.tone ?? '—'}</td>
                  <td style={td}><HarmonicStrip segments={r.segments} durationSeconds={r.durationSeconds} pending={r.pending} /></td>
                  {shown.stars && <td style={td}><Stars rating={r.rating} /></td>}
                  {shown.extra && <td style={td}><Dot color={r.color} /></td>}
                  {shown.extra && <td style={td}>{formatDuration(r.durationSeconds)}</td>}
                  <td data-status style={{ ...td, color: r.status.tone === 'neutral' ? colors.textFaint : colors.text }} title={r.status.stale ? `${r.status.label} · ${T.library.libraryPlaylists.desactualizado}` : r.status.label}>
                    {r.status.tone === 'danger' && <CircleAlert size={13} aria-hidden style={{ marginRight: 4, verticalAlign: -2 }} />}
                    {r.status.label}
                    {r.status.stale && r.status.label !== T.library.libraryPlaylists.desactualizado && <div style={{ fontSize: 11, color: colors.textFaint }}>{T.library.libraryPlaylists.desactualizado}</div>}
                  </td>
                </tr>
                {next && (
                  <tr data-junction aria-hidden style={{ borderBottom: `1px solid ${colors.divider}`, color: colors.textFaint, fontSize: 11.5 }}>
                    <td />
                    <td colSpan={columns - 1} style={{ padding: '0 8px 6px' }}><JunctionLine j={junction(r, next)} /></td>
                  </tr>
                )}
              </Fragment>
            )
          })}
          {children?.(columns, shown)}
        </tbody>
      </table>
    </div>
  )
}
