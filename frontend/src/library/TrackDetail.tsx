// The Library's own detail panel: what the track is, where it stands, its audio and its cues. Read-only - editing and
// writing stay in Preparar, one explicit button away.
import { useEffect } from 'react'
import { X } from 'lucide-react'
import { colors, buttonSmall, cardStyle, FONT_MONO, REKORDBOX_COLOR_HEX } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import LoadingIndicator from '../app/LoadingIndicator'
import ScrubbablePlayer from '../prepare/ScrubbablePlayer'
import { avisoOf, avisoWhy, cueClipUrl, mmSs, splitArtistTitle, type QuestionIndex, type ReviewEntry, type ReviewPreview } from '../prepare/reviewLogic'
import { SECTIONS_LABEL, sectionsOf, type SectionsState } from './librarySections'
import { libraryStatus } from './libraryPlaylists'

/** Rekordbox's memory cue colour indexes (djmdCue.Color 0-7, see src/rekordbox_memorycue_colors.py). */
const CUE_HEX = ['pink', 'red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple'].map((name) => REKORDBOX_COLOR_HEX[name])

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <span style={{ color: colors.textFaint }}>{label}</span>
      <span style={{ color: colors.textDim, wordBreak: 'break-word' }}>{children}</span>
    </>
  )
}

export default function TrackDetail({ entry, qi, playlists, preview, previewError, loadPreview, onClose, onOpenInPrepare, onRemove }: {
  entry: ReviewEntry
  qi: QuestionIndex
  playlists: string[]
  preview: ReviewPreview | undefined
  previewError: string | undefined
  loadPreview: (key: string) => void
  onClose: () => void
  onOpenInPrepare?: () => void
  onRemove?: () => void
}) {
  useEffect(() => {
    if (!preview && !previewError) loadPreview(entry.key)
  }, [entry.key, preview, previewError, loadPreview])
  const { artist, title } = splitArtistTitle(entry.name)
  const aviso = avisoOf(entry, qi)
  const cues = preview?.currentInRekordbox ?? []
  return (
    <aside data-track-detail style={{ ...cardStyle, width: 340, flex: 'none', alignSelf: 'flex-start', position: 'sticky', top: 12, padding: 16, borderRadius: 12, fontSize: 12, maxHeight: 'calc(100vh - 24px)', overflowY: 'auto', boxSizing: 'border-box' }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 14, fontWeight: 700 }}>{title}</div>
          <div style={{ color: colors.textDim }}>{artistLabel(artist)}</div>
        </div>
        <button aria-label="Cerrar detalle" onClick={onClose} style={{ ...buttonSmall, padding: '3px 6px' }}>
          <X size={12} />
        </button>
      </div>

      {!entry.audioMissing && (
        <div style={{ margin: '12px 0' }}>
          <ScrubbablePlayer src={cueClipUrl(entry.key, 0, 0, true)} />
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 12, rowGap: 5, margin: '12px 0' }}>
        <Field label="Estado">{libraryStatus(entry, qi).label}</Field>
        <Field label="Secciones">{SECTIONS_LABEL[sectionsOf(entry) as SectionsState] ?? '—'}</Field>
        <Field label="Playlists">{playlists.length ? playlists.join(' · ') : 'Ninguna'}</Field>
        <Field label="Archivo">{entry.path}</Field>
      </div>
      {aviso && <div style={{ padding: '8px 10px', borderRadius: 8, background: colors.neutralWash, color: colors.textDim, lineHeight: 1.5, marginBottom: 12 }}>{avisoWhy(entry, aviso)}</div>}

      <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, marginBottom: 6 }}>Memory cues en Rekordbox</div>
      {!preview && !previewError && <LoadingIndicator label="Leyendo cues…" />}
      {previewError && <div style={{ color: colors.textFaint }}>{previewError}</div>}
      {preview && cues.length === 0 && <div style={{ color: colors.textFaint }}>Ninguno todavía.</div>}
      {cues.map((c) => (
        <div key={`${c.ms}-${c.color}`} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0', borderBottom: `1px solid ${colors.rowDivider}` }}>
          <span style={{ width: 8, height: 8, borderRadius: '50%', flex: 'none', background: CUE_HEX[c.color] ?? colors.textFaint }} />
          <span style={{ fontFamily: FONT_MONO, color: colors.textDim, flex: 'none' }}>{mmSs(c.ms / 1000)}</span>
          <span style={{ flex: 1, minWidth: 0, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.comment}</span>
        </div>
      ))}
      {preview && preview.after.length > 0 && entry.wouldWrite === true && (
        <div style={{ color: colors.textFaint, marginTop: 6 }}>PHA tiene {preview.after.length} cues para escribir.</div>
      )}

      <div style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
        {onOpenInPrepare && <button style={buttonSmall} onClick={onOpenInPrepare}>Abrir en Preparar</button>}
        {onRemove && <button style={{ ...buttonSmall, color: colors.danger }} onClick={onRemove}>Quitar de PHA</button>}
      </div>
    </aside>
  )
}
