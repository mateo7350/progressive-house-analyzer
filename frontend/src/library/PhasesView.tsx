// "Fases": mate's Warm, Groove, Peak and Closing playlists side by side, each in its own Rekordbox order. Read-only.
// Four columns with lines between the tracks: no boxes inside boxes.
import { colors } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { totalSeconds, type TrackRow } from './playlistView'
import { Dot, HarmonicStrip, Stars } from './trackBits'
import { T } from '../texts'

export interface PhaseColumn {
  phase: string
  /** null = Rekordbox has no playlist with that name. */
  rows: TrackRow[] | null
}

const clip = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } as const

export default function PhasesView({ columns, matches, openKey, onOpen }: {
  columns: PhaseColumn[]
  matches: (row: TrackRow) => boolean
  openKey: string | null
  onOpen: (row: TrackRow) => void
}) {
  const t = T.library.biblio
  return (
    <div data-phases style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 28, alignItems: 'start' }}>
      {columns.map(({ phase, rows }) => {
        const shown = (rows ?? []).filter(matches)
        return (
          <section key={phase} data-phase={phase}>
            <header style={{ display: 'flex', alignItems: 'baseline', gap: 8, paddingBottom: 12, borderBottom: `1px solid ${colors.divider}` }}>
              <h2 style={{ flex: 1, margin: 0, fontSize: 16, fontWeight: 800 }}>{phase}</h2>
              <span style={{ fontSize: 12, color: colors.textFaint }}>
                {rows === null ? '' : `${shown.length === rows.length ? rows.length : T.library.phasesView.de(shown.length, rows.length)} · ${t.minutos(Math.round(totalSeconds(rows) / 60))}`}
              </span>
            </header>
            {rows === null && <div style={{ padding: '12px 0', fontSize: 13, color: colors.textFaint }}>{T.library.phasesView.rekordboxNoTieneUnaPlaylist(phase)}</div>}
            {shown.map((r) => (
              <button
                type="button"
                key={r.rowKey}
                onClick={() => onOpen(r)}
                aria-pressed={openKey === r.rowKey}
                style={{ display: 'block', width: '100%', textAlign: 'left', padding: '12px 6px', border: 'none', borderBottom: `1px solid ${colors.divider}`, background: openKey === r.rowKey ? colors.selected : 'transparent', color: colors.text, cursor: 'pointer', font: 'inherit' }}
              >
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 14, fontWeight: 700 }}>
                  <span style={{ color: colors.textFaint, fontWeight: 500, fontSize: 12 }}>{r.position}</span>
                  <span style={{ ...clip, flex: 1, minWidth: 0 }} title={r.title}>{r.title}</span>
                  <Dot color={r.color} />
                </div>
                <div style={{ display: 'flex', gap: 10, alignItems: 'baseline', fontSize: 12, color: colors.textFaint, margin: '8px 0' }}>
                  <span style={{ ...clip, flex: 1, minWidth: 0 }}>{artistLabel(r.artist)}</span>
                  {r.rating ? <Stars rating={r.rating} /> : null}
                  <span>{r.bpm !== null ? Math.round(r.bpm * 10) / 10 : '—'}</span>
                  <span>{r.tone ?? '—'}</span>
                </div>
                <HarmonicStrip segments={r.segments} durationSeconds={r.durationSeconds} pending={r.pending} height={9} />
              </button>
            ))}
          </section>
        )
      })}
    </div>
  )
}
