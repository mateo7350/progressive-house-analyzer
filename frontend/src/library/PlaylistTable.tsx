// One playlist (or list) as a table, in its own order unless a column header is clicked: sorting is only a way of
// looking, nothing in Rekordbox changes. In the playlist's own order, a thin line between two tracks puts side by side
// what meets there - BPM difference, both keys, last colour of one and first of the next. Data only, no verdict.
import { Fragment, type CSSProperties, type ReactNode } from 'react'
import { colors, FONT_MONO } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { SECTIONS_LABEL } from './librarySections'
import { formatAdded, formatDuration, junction, type Sort, type SortColumn, type TrackRow } from './playlistView'
import { Dot, HarmonicStrip, Stars } from './trackBits'
import { T } from '../texts'
import { Check, CircleAlert, TriangleAlert } from 'lucide-react'
import { Checkbox } from '../app/ui/Checkbox'

const th: CSSProperties = { padding: '9px 6px', fontWeight: 700, letterSpacing: '0.04em', whiteSpace: 'nowrap' }
const td: CSSProperties = { padding: '7px 6px', verticalAlign: 'middle', overflow: 'hidden', whiteSpace: 'nowrap', textOverflow: 'ellipsis' }
const mono: CSSProperties = { ...td, fontFamily: FONT_MONO, color: colors.textDim, fontSize: 11.5 }

// the tone of a status is its icon, not a colour
const TONES = { danger: CircleAlert, warn: TriangleAlert, good: Check, neutral: null }
function StatusIcon({ tone }: { tone: keyof typeof TONES }) {
  const Icon = TONES[tone]
  return Icon ? <Icon size={12} aria-hidden style={{ marginRight: 4, verticalAlign: -2 }} /> : null
}

export default function PlaylistTable({ rows, numbered, junctions, sort, onSort, selectMode, selected, selectable, onToggle, openKey, onOpen, children }: {
  rows: TrackRow[]
  numbered: boolean
  junctions: boolean
  sort: Sort | null
  onSort: (column: SortColumn) => void
  selectMode: boolean
  selected: Set<string>
  selectable: (row: TrackRow) => boolean
  onToggle: (row: TrackRow) => void
  openKey: string | null
  onOpen: (row: TrackRow) => void
  /** Extra rows after the tracks (imports PHA has not analyzed, loading, nothing found). */
  children?: (columns: number) => ReactNode
}) {
  const columns = 11 + (numbered ? 1 : 0) + (selectMode ? 1 : 0)
  const head = (column: SortColumn, label: string) => (
    <button onClick={() => onSort(column)} style={{ background: 'transparent', border: 'none', padding: 0, cursor: 'pointer', font: 'inherit', letterSpacing: 'inherit', color: sort?.column === column ? colors.text : 'inherit' }}>
      {label}{sort?.column === column ? (sort.descending ? ' ↓' : ' ↑') : ''}
    </button>
  )
  return (
    <table data-playlist-table style={{ width: '100%', minWidth: 820, borderCollapse: 'collapse', fontSize: 12.5, tableLayout: 'fixed' }}>
      <colgroup>
        {selectMode && <col style={{ width: 32 }} />}
        {numbered && <col style={{ width: 36 }} />}
        <col />
        <col style={{ width: 52 }} />
        <col style={{ width: 46 }} />
        <col style={{ width: 64 }} />
        <col style={{ width: 36 }} />
        <col style={{ width: 48 }} />
        <col style={{ width: 82 }} />
        <col style={{ width: '15%' }} />
        <col style={{ width: 32 }} />
        <col style={{ width: 70 }} />
        <col style={{ width: 118 }} />
      </colgroup>
      <thead>
        <tr style={{ textAlign: 'left', color: colors.textFaint, borderBottom: `1px solid ${colors.divider}`, fontSize: 10.5, background: colors.bg, position: 'sticky', top: 0, zIndex: 1 }}>
          {selectMode && <th style={th} />}
          {numbered && <th style={th}>#</th>}
          <th style={th}>{head('title', T.library.playlistTable.titulo)} · {head('artist', T.library.playlistTable.artista)}</th>
          <th style={th}>{head('bpm', 'BPM')}</th>
          <th style={th}>{head('tone', T.library.playlistTable.tono)}</th>
          <th style={th}>{head('rating', T.library.playlistTable.estrellas)}</th>
          <th style={th}>{head('color', T.library.playlistTable.color)}</th>
          <th style={th}>{head('duration', T.library.playlistTable.dur)}</th>
          <th style={th}>{head('added', T.library.playlistTable.agregado)}</th>
          <th style={th}>{T.library.playlistTable.armonia}</th>
          <th style={th}>{head('voice', T.library.playlistTable.voz)}</th>
          <th style={th}>{head('sections', T.library.playlistTable.secciones)}</th>
          <th style={th}>{head('status', T.library.playlistTable.estado)}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => {
          const can = selectable(r)
          const next = junctions ? rows[i + 1] : undefined
          const j = next ? junction(r, next) : null
          return (
            <Fragment key={r.rowKey}>
              <tr
                data-track-row
                onClick={() => (selectMode ? can && onToggle(r) : onOpen(r))}
                aria-selected={!selectMode && openKey === r.rowKey}
                style={{ borderBottom: `1px solid ${colors.divider}`, cursor: selectMode && !can ? 'default' : 'pointer', background: !selectMode && openKey === r.rowKey ? colors.selected : undefined }}
              >
                {selectMode && (
                  <td style={td} onClick={(ev) => ev.stopPropagation()}>
                    <Checkbox disabled={!can} checked={!!r.entry && selected.has(r.entry.key)} onChange={() => onToggle(r)} title={can ? undefined : T.library.playlistTable.phaNoConoceEsteTema} />
                  </td>
                )}
                {numbered && <td style={{ ...td, color: colors.textFaint, fontSize: 11 }}>{r.position}</td>}
                <td style={td} title={`${r.title} — ${artistLabel(r.artist)}`}>
                  <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis' }}>{r.title}</div>
                  <div style={{ color: colors.textDim, fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis' }}>{artistLabel(r.artist)}</div>
                </td>
                <td style={mono}>{r.bpm !== null ? Math.round(r.bpm * 10) / 10 : '—'}</td>
                <td style={mono}>{r.tone ?? '—'}</td>
                <td style={td}><Stars rating={r.rating} /></td>
                <td style={td}><Dot color={r.color} /></td>
                <td style={mono}>{formatDuration(r.durationSeconds)}</td>
                <td style={mono}>{formatAdded(r.addedDate)}</td>
                <td style={td}><HarmonicStrip segments={r.segments} durationSeconds={r.durationSeconds} pending={r.pending} /></td>
                <td style={{ ...td, color: colors.textDim }}>{r.voice === null ? '—' : r.voice ? T.library.playlistTable.si : T.library.playlistTable.no}</td>
                <td style={{ ...td, color: colors.textFaint, fontSize: 11.5 }}>{r.sections ? SECTIONS_LABEL[r.sections] : '—'}</td>
                <td style={{ ...td, color: r.status.tone === 'neutral' ? colors.textFaint : colors.text, fontSize: 11.5 }} title={r.status.label}><StatusIcon tone={r.status.tone} />{r.status.label}</td>
              </tr>
              {j && (
                <tr data-junction aria-hidden style={{ borderBottom: `1px solid ${colors.divider}`, color: colors.textFaint, fontSize: 10.5 }}>
                  <td colSpan={columns} style={{ padding: '1px 6px 1px 60px' }}>
                    <span style={{ display: 'inline-flex', gap: 14, alignItems: 'center', fontFamily: FONT_MONO }}>
                      <span>{j.bpmDiff === null ? T.library.playlistTable.bpm2 : T.library.playlistTable.bpm(j.bpmDiff > 0 ? '+' : '', j.bpmDiff)}</span>
                      <span>{j.toneA ?? '—'} → {j.toneB ?? '—'}</span>
                      <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                        <Dot color={j.lastColorA} title={T.library.playlistTable.ultimoColorDelDeArriba} /> <Dot color={j.firstColorB} title={T.library.playlistTable.primerColorDelDeAbajo} />
                      </span>
                    </span>
                  </td>
                </tr>
              )}
            </Fragment>
          )
        })}
        {children?.(columns)}
      </tbody>
    </table>
  )
}
