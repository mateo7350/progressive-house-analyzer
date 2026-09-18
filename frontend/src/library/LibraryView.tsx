// LIBRARY V1 - mock list view. Renders MOCK_TRACKS through the shared
// Track type; no SQLite, no filesystem, no Rekordbox connection yet. Swap
// MOCK_TRACKS for a real data source later without touching this component's
// column logic.
//
// Column priority (confirmed): Title/Artist, Rating, Color, BPM, Key,
// Status are primary and get fixed, tight widths so the table reads as a
// dense real track list, not stretched dashboard cards. Comment and Source
// are secondary - smaller, muted, and truncated.
import { useState, type CSSProperties } from 'react'
import { MOCK_TRACKS } from '../app/mockTracks'
import { colors, inputStyle, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { RatingStars, ColorSwatch, WorkflowStatusPill } from '../app/StatusPill'
import type { Track, TrackLibrary } from '../app/types/track'

const LIBRARY_LABEL: Record<TrackLibrary, string> = { old: 'Old Library', new_official: 'New Official' }

const th: CSSProperties = { padding: '9px 12px', fontWeight: 600, letterSpacing: 0.3, whiteSpace: 'nowrap' }
const td: CSSProperties = { padding: '9px 12px', verticalAlign: 'middle' }
const tdSecondary: CSSProperties = { ...td, color: colors.textFaint, fontSize: 11.5 }

export default function LibraryView() {
  const [libraryFilter, setLibraryFilter] = useState<TrackLibrary | 'all'>('all')
  const [query, setQuery] = useState('')

  const tracks: Track[] = MOCK_TRACKS.filter((t) => {
    if (libraryFilter !== 'all' && t.identity.library !== libraryFilter) return false
    if (query && !`${t.identity.title} ${t.identity.artist}`.toLowerCase().includes(query.toLowerCase())) return false
    return true
  })

  return (
    <div style={pageContentStyle}>
      <SectionHeader title="Library" subtitle={`${tracks.length} of ${MOCK_TRACKS.length} tracks · sample data, not yet connected to a live registry`} />

      <div style={{ display: 'flex', gap: 8, marginBottom: 18, flexWrap: 'wrap', alignItems: 'center' }}>
        <input placeholder="Search title or artist" value={query} onChange={(e) => setQuery(e.target.value)} style={{ ...inputStyle, maxWidth: 240 }} />
        <div style={{ display: 'flex', gap: 2, background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, borderRadius: 4, padding: 2 }}>
          {(['all', 'old', 'new_official'] as const).map((lib) => (
            <button
              key={lib}
              onClick={() => setLibraryFilter(lib)}
              style={{
                background: libraryFilter === lib ? colors.accent : 'transparent',
                border: 'none',
                color: libraryFilter === lib ? '#fff' : colors.textDim,
                fontSize: 11.5,
                fontWeight: 600,
                padding: '6px 12px',
                borderRadius: 3,
                cursor: 'pointer',
              }}
            >
              {lib === 'all' ? 'All' : LIBRARY_LABEL[lib]}
            </button>
          ))}
        </div>
      </div>

      <div style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 6, overflow: 'hidden' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5, tableLayout: 'fixed' }}>
          <colgroup>
            <col style={{ width: '25%' }} />
            <col style={{ width: '14%' }} />
            <col style={{ width: '7%' }} />
            <col style={{ width: '6%' }} />
            <col style={{ width: '9%' }} />
            <col style={{ width: '8%' }} />
            <col style={{ width: '11%' }} />
            <col style={{ width: '12%' }} />
            <col style={{ width: '8%' }} />
          </colgroup>
          <thead>
            <tr style={{ textAlign: 'left', color: colors.textFaint, borderBottom: `1px solid ${colors.cardBorder}`, fontSize: 10.5, textTransform: 'uppercase' }}>
              <th style={th}>Title</th>
              <th style={th}>Artist</th>
              <th style={th}>BPM</th>
              <th style={th}>Key</th>
              <th style={th}>Rating</th>
              <th style={th}>Color</th>
              <th style={th}>Status</th>
              <th style={th}>Comment</th>
              <th style={{ ...th, textAlign: 'right' }}>Source</th>
            </tr>
          </thead>
          <tbody>
            {tracks.map((t) => (
              <tr key={t.identity.id} style={{ borderBottom: `1px solid ${colors.cardBorder}` }}>
                <td style={{ ...td, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.identity.title}</td>
                <td style={{ ...td, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.identity.artist}</td>
                <td style={{ ...td, color: colors.textDim, fontVariantNumeric: 'tabular-nums' }}>{t.djMetadata.bpm?.phaComputed?.toFixed(1) ?? t.djMetadata.bpm?.rekordboxObserved?.toFixed(1) ?? '—'}</td>
                <td style={{ ...td, color: colors.textDim }}>{t.djMetadata.key?.phaComputed ?? t.djMetadata.key?.rekordboxObserved ?? '—'}</td>
                <td style={td}>
                  <RatingStars rating={t.djMetadata.rating} />
                </td>
                <td style={td}>
                  <ColorSwatch color={t.djMetadata.color} />
                </td>
                <td style={td}>
                  <WorkflowStatusPill status={t.workflowStatus} />
                </td>
                <td style={{ ...tdSecondary, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={t.djMetadata.comment}>
                  {t.djMetadata.comment ?? '—'}
                </td>
                <td style={{ ...tdSecondary, textAlign: 'right' }}>{LIBRARY_LABEL[t.identity.library]}</td>
              </tr>
            ))}
            {tracks.length === 0 && (
              <tr>
                <td colSpan={9} style={{ padding: 24, textAlign: 'center', color: colors.textFaint }}>
                  No tracks match this filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
