// The Library's own detail panel, docked at the bottom of the screen: what the track is, where it stands, its audio,
// the same CDJ waveform Preparar draws, and its cues. Read-only - editing and writing stay in Preparar, one explicit
// button away. A track PHA does not know still shows its waveform and Rekordbox cues (no audio).
import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Trash2, X } from 'lucide-react'
import { colors, buttonSmall, FONT_MONO, waveMarker } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import CDJWaveform from '../dj-ui/CDJWaveform'
import CDJOverview from '../dj-ui/CDJOverview'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from '../prepare/ScrubbablePlayer'
import { reviewApi } from '../prepare/reviewApi'
import { silentWaveformSource, toRealTrackWaveform } from '../prepare/reviewWaveformAdapter'
import { apiGet } from '../api/client'
import { ByPathSchema } from '../api/phaSchemas'
import {
  cdjDetailDragMs, cdjDetailMsAtX, cueClipUrl, cueMarkers, cueSectionSpans, gridMarkers, mmSs, overviewMsAtFrac,
  toThreeBandWaveform, type ReviewPreview, type ThreeBandWaveform,
} from '../prepare/reviewLogic'
import { missingText, trackProgress, type QuestionsByTrack } from '../prepare/steps'
import { SECTIONS_LABEL } from './librarySections'
import type { TrackRow } from './playlistView'
import { Dot, hexOf, Stars } from './trackBits'
import { T } from '../texts'
import { Notice } from '../app/Notice'

const PX_PER_SECOND = 55
const PLAYHEAD_RATIO = 0.27

export default function TrackDetail({ row, questions, playlists, preview, previewError, loadPreview, onClose, onOpenInPrepare, onRemove, onEditPlanningSections }: {
  row: TrackRow
  questions: QuestionsByTrack
  playlists: string[]
  preview: ReviewPreview | undefined
  previewError: string | undefined
  loadPreview: (key: string) => void
  onClose: () => void
  onOpenInPrepare?: () => void
  onRemove?: () => void
  /** Opens the section editor of «Planificar una mezcla» (only for tracks PHA has in its registry). */
  onEditPlanningSections: (registryTrackId: string) => void
}) {
  const { entry, rb } = row
  const waveKey = row.contentId ?? entry?.key ?? null
  // the preview only brings the beat grid here (the cues come from Rekordbox's own list)
  const gridKey = entry?.inRekordbox ? entry.key : null
  useEffect(() => {
    if (gridKey && !preview && !previewError) loadPreview(gridKey)
  }, [gridKey, preview, previewError, loadPreview])

  const [threeBand, setThreeBand] = useState<ThreeBandWaveform | null>(null)
  const [waveError, setWaveError] = useState(false)
  useEffect(() => {
    if (!waveKey) return
    let cancelled = false
    void reviewApi.waveform3Band(waveKey).then((res) => {
      if (cancelled) return
      if (res.ok) setThreeBand(toThreeBandWaveform(res.data))
      else setWaveError(true)
    })
    return () => { cancelled = true }
  }, [waveKey])

  const [registryTrackId, setRegistryTrackId] = useState<string | null>(null)
  useEffect(() => {
    if (!entry?.path) return
    let cancelled = false
    apiGet(`/api/tracks/by-path?path=${encodeURIComponent(entry.path)}`, ByPathSchema)
      .then((body) => { if (!cancelled) setRegistryTrackId(body.registryTrackId) })
      .catch(() => undefined) // not registered: no button
    return () => { cancelled = true }
  }, [entry?.path])

  const player = useRef<ScrubbablePlayerHandle>(null)
  const hasAudio = !!entry && !entry.audioMissing
  const [seconds, setSeconds] = useState(0)
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing) return
    let raf = 0
    const tick = () => {
      setSeconds(player.current?.getCurrentTime() ?? 0)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing])
  const seek = (ms: number) => {
    setSeconds(Math.max(0, ms / 1000))
    player.current?.seekTo(ms / 1000)
  }

  const real = useMemo(() => toRealTrackWaveform(waveKey ?? '', row.title, threeBand), [waveKey, row.title, threeBand])
  const duration = real.meta.durationSeconds || row.durationSeconds || 0
  const source = useMemo(() => silentWaveformSource(duration || 1), [duration])
  const marked = useMemo(() => row.cues.map((c, index) => ({ ms: c.ms, index, color_label: c.color })), [row.cues])
  const cueMks = useMemo(() => cueMarkers(marked, (l) => hexOf(l)), [marked])
  const spans = useMemo(() => cueSectionSpans(marked, (l) => hexOf(l), duration ? duration * 1000 : null), [marked, duration])
  const grid = preview?.grid
  const gridMks = useMemo(() => (grid && entry ? gridMarkers(grid, entry.decision.phase_offset_beats, seconds) : []), [grid, entry, seconds])
  const beatTimes = useMemo(() => (grid ?? []).map(([ms]) => ms / 1000), [grid])

  const drag = useRef<{ x: number; ms: number } | null>(null)
  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    const rect = e.currentTarget.getBoundingClientRect()
    const ms = cdjDetailMsAtX(e.clientX - rect.left, rect.width, seconds, PX_PER_SECOND, PLAYHEAD_RATIO)
    drag.current = { x: e.clientX, ms }
    seek(ms)
  }
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (e.buttons === 1 && drag.current) seek(cdjDetailDragMs(drag.current.ms, e.clientX - drag.current.x, PX_PER_SECOND))
  }

  const missing = entry ? missingText(trackProgress(entry, entry.contentId ? questions[entry.contentId] ?? [] : [])) : ''
  return (
    <aside data-track-detail style={{ borderTop: `1px solid ${colors.buttonBorder}`, background: colors.card, padding: '12px 14px', fontSize: 12, maxHeight: '42vh', overflowY: 'auto' }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'baseline', flexWrap: 'wrap' }}>
        <span style={{ fontSize: 14, fontWeight: 700 }}>{row.title}</span>
        <span style={{ color: colors.textDim }}>{artistLabel(row.artist)}</span>
        <span style={{ color: colors.textDim, fontFamily: FONT_MONO }}>{row.bpm !== null ? row.bpm.toFixed(2) : '—'}{T.library.trackDetail.bpm}{row.tone ?? '—'}</span>
        <Stars rating={row.rating} />
        <Dot color={row.color} />
        <span style={{ flex: 1 }} />
        {onOpenInPrepare && <button style={buttonSmall} onClick={onOpenInPrepare}>{T.library.trackDetail.abrirEnPreparar}</button>}
        {registryTrackId && <button style={buttonSmall} onClick={() => onEditPlanningSections(registryTrackId)}>{T.library.trackDetail.seccionesParaPlanificarUnaMezcla}</button>}
        {onRemove && <button style={{ ...buttonSmall, display: 'inline-flex', alignItems: 'center', gap: 5 }} onClick={onRemove}><Trash2 size={12} aria-hidden />{T.library.trackDetail.sacarTema}</button>}
        <button aria-label={T.library.trackDetail.cerrarDetalle} onClick={onClose} style={{ ...buttonSmall, padding: '3px 6px' }}>
          <X size={12} />
        </button>
      </div>

      {waveKey && !waveError && (
        <>
          <div data-rail="detail" onPointerDown={down} onPointerMove={move} onPointerUp={() => { drag.current = null }}
            style={{ height: 84, marginTop: 8, cursor: 'grab', touchAction: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden' }}>
            <CDJWaveform source={source} real={real} currentTimeSeconds={seconds} beatTimes={beatTimes} phraseSegments={[]} mode="threeBand"
              pxPerSecond={PX_PER_SECOND} playheadRatio={PLAYHEAD_RATIO} spans={spans}
              markers={[...gridMks, ...cueMks, { timeSeconds: seconds, label: '', color: waveMarker.position, style: 'solid', glow: 4 }]} />
          </div>
          <div data-rail="overview" style={{ height: 40, marginTop: 4, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden' }}>
            <CDJOverview source={source} real={real} currentTimeSeconds={seconds} mode="threeBand" pxPerSecond={PX_PER_SECOND}
              playheadRatio={PLAYHEAD_RATIO} markers={cueMks} onOverviewPointer={(frac: number) => seek(overviewMsAtFrac(frac, duration * 1000))} />
          </div>
          {threeBand && !threeBand.available && <Notice kind="warn" style={{ fontSize: 11 }}>{T.library.trackDetail.rekordboxTodaviaNoGeneroLa}</Notice>}
        </>
      )}
      {waveError && <div style={{ color: colors.textFaint, marginTop: 8 }}>{T.library.trackDetail.noSePudoLeerLa}</div>}

      {hasAudio && (
        <div style={{ marginTop: 8 }}>
          <ScrubbablePlayer ref={player} src={cueClipUrl(entry.key, 0, 0, true)} duration={row.durationSeconds ?? undefined} onPlayingChange={setPlaying} onTimeUpdate={setSeconds} />
        </div>
      )}

      <div style={{ display: 'flex', gap: 24, marginTop: 10, flexWrap: 'wrap', alignItems: 'flex-start' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 12, rowGap: 4, flex: '1 1 320px', minWidth: 0 }}>
          <span style={{ color: colors.textFaint }}>{T.library.trackDetail.estado}</span>
          <span style={{ color: colors.textDim }}>{row.status.label}</span>
          <span style={{ color: colors.textFaint }}>{T.library.trackDetail.secciones}</span>
          <span style={{ color: colors.textDim }}>{row.sections ? SECTIONS_LABEL[row.sections] : '—'}</span>
          <span style={{ color: colors.textFaint }}>{T.library.trackDetail.playlists}</span>
          <span style={{ color: colors.textDim }}>{playlists.length ? playlists.join(' · ') : T.library.trackDetail.ninguna}</span>
          <span style={{ color: colors.textFaint }}>{T.library.trackDetail.archivo}</span>
          <span style={{ color: colors.textDim, wordBreak: 'break-all' }}>{entry?.path ?? rb?.path ?? '—'}</span>
          {missing && <span data-track-missing style={{ gridColumn: '1 / -1', color: colors.textDim, lineHeight: 1.5 }}>{missing}</span>}
        </div>
        <div style={{ flex: '1 1 320px', minWidth: 0 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, marginBottom: 4 }}>
            {row.pending ? T.library.trackDetail.cuesDePhaTodaviaSin : T.library.trackDetail.memoryCuesEnRekordbox}
          </div>
          {row.cues.length === 0 && <div style={{ color: colors.textFaint }}>{T.library.trackDetail.ningunoTodavia}</div>}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '3px 14px' }}>
            {row.cues.map((c, i) => (
              <button key={i} onClick={() => seek(c.ms)} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: 0, background: 'transparent', border: 'none', cursor: 'pointer', color: colors.textDim, font: 'inherit' }}>
                <Dot color={c.color} />
                <span style={{ fontFamily: FONT_MONO }}>{mmSs(c.ms / 1000)}</span>
                {c.comment && <span>{c.comment}</span>}
              </button>
            ))}
          </div>
        </div>
      </div>
    </aside>
  )
}
