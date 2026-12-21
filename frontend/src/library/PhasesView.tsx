// "Fases": mate's Warm, Groove, Peak and Closing playlists side by side, each in its own Rekordbox order. Read-only.
import { colors, FONT_MONO } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { formatDuration, totalSeconds, type TrackRow } from './playlistView'
import { Dot, HarmonicStrip, Stars } from './trackBits'
import { T } from '../texts'

export interface PhaseColumn {
  phase: string
  /** null = Rekordbox has no playlist with that name. */
  rows: TrackRow[] | null
}

export default function PhasesView({ columns, matches, openKey, onOpen }: {
  columns: PhaseColumn[]
  matches: (row: TrackRow) => boolean
  openKey: string | null
  onOpen: (row: TrackRow) => void
}) {
  return (
    <div data-phases style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 10, alignItems: 'start' }}>
      {columns.map(({ phase, rows }) => {
        const shown = (rows ?? []).filter(matches)
        return (
          <section key={phase} data-phase={phase} style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.bg }}>
            <header style={{ display: 'flex', alignItems: 'baseline', gap: 8, padding: '10px 12px', borderBottom: `1px solid ${colors.divider}` }}>
              <span style={{ fontWeight: 700, fontSize: 13 }}>{phase}</span>
              <span style={{ fontSize: 11, color: colors.textFaint }}>
                {rows === null ? '' : `${shown.length === rows.length ? rows.length : T.library.phasesView.de(shown.length, rows.length)} · ${formatDuration(totalSeconds(rows))}`}
              </span>
            </header>
            {rows === null && <div style={{ padding: 12, fontSize: 12, color: colors.textFaint }}>{T.library.phasesView.rekordboxNoTieneUnaPlaylist(phase)}</div>}
            {shown.map((r) => (
              <button
                key={r.rowKey}
                onClick={() => onOpen(r)}
                aria-pressed={openKey === r.rowKey}
                style={{ display: 'block', width: '100%', textAlign: 'left', padding: '7px 12px', border: 'none', borderBottom: `1px solid ${colors.rowDivider}`, background: openKey === r.rowKey ? colors.accentWash : 'transparent', color: colors.text, cursor: 'pointer', font: 'inherit' }}
              >
                <div style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 12.5, fontWeight: 600 }}>
                  <span style={{ color: colors.textFaint, fontWeight: 500, fontSize: 11, width: 20, flex: 'none' }}>{r.position}</span>
                  <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.title}>{r.title}</span>
                  <Dot color={r.color} />
                </div>
                <div style={{ fontSize: 11, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', paddingLeft: 26 }}>{artistLabel(r.artist)}</div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 11, color: colors.textDim, paddingLeft: 26, margin: '2px 0 4px' }}>
                  <span style={{ fontFamily: FONT_MONO }}>{r.bpm !== null ? Math.round(r.bpm * 10) / 10 : '—'}</span>
                  <span style={{ fontFamily: FONT_MONO }}>{r.tone ?? '—'}</span>
                  <Stars rating={r.rating} />
                </div>
                <div style={{ paddingLeft: 26 }}>
                  <HarmonicStrip segments={r.segments} durationSeconds={r.durationSeconds} pending={r.pending} height={7} />
                </div>
              </button>
            ))}
          </section>
        )
      })}
    </div>
  )
}
