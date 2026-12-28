// The Library's own detail panel, docked at the bottom of the screen: what the track is, its audio, the same CDJ
// waveform Preparar draws, and where it stands with its cues. Read-only - editing and writing stay in Preparar, one
// explicit button away. A track PHA does not know still shows its waveform and Rekordbox cues (no audio).
import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Ellipsis, X } from 'lucide-react'
import { colors, waveBox, waveMarker } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import CDJWaveform from '../dj-ui/CDJWaveform'
import CDJOverview from '../dj-ui/CDJOverview'
import { DetailMarks, OverviewMarks } from '../dj-ui/MarkStrip'
import { MARK_STRIP_HEIGHT } from '../dj-ui/markStripHeight'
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
import { formatAdded, type TrackRow } from './playlistView'
import { Dot, hexOf, Stars } from './trackBits'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Menu, type MenuItem } from '../app/ui/Menu'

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
  onOpenInPrepare?: (() => void) | undefined
  onRemove?: (() => void) | undefined
  /** Opens the section editor of «Planificar una mezcla» (only for tracks PHA has in its registry). */
  onEditPlanningSections: (registryTrackId: string) => void
}) {
  const t = T.library.biblio
  const { entry, rb } = row
  const waveKey = row.contentId ?? entry?.key ?? null
  // the preview only brings the beat grid here (the cues come from Rekordbox's own list)
  const gridKey = entry?.inRekordbox ? entry.key : null
  useEffect(() => {
    if (gridKey && !preview && !previewError) loadPreview(gridKey)
  }, [gridKey, preview, previewError, loadPreview])

  const [threeBand, setThreeBand] = useState<ThreeBandWaveform | null>(null)
  const [waveError, setWaveError] = useState(false)
  const [waveTry, setWaveTry] = useState(0)
  useEffect(() => {
    if (!waveKey) return
    let cancelled = false
    void reviewApi.waveform3Band(waveKey).then((res) => {
      if (cancelled) return
      if (res.ok) setThreeBand(toThreeBandWaveform(res.data))
      setWaveError(!res.ok)
    })
    return () => { cancelled = true }
  }, [waveKey, waveTry])

  const [registryTrackId, setRegistryTrackId] = useState<string | null>(null)
  useEffect(() => {
    if (!entry?.path) return
    let cancelled = false
    apiGet(`/api/tracks/by-path?path=${encodeURIComponent(entry.path)}`, ByPathSchema)
      .then((body) => { if (!cancelled) setRegistryTrackId(body.registryTrackId) })
      .catch(() => undefined) // not registered: no option in the menu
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

  const [showFile, setShowFile] = useState(false)
  const [copied, setCopied] = useState(false)
  const path = entry?.path ?? rb?.path ?? ''
  const items: MenuItem[] = [
    ...(registryTrackId ? [{ id: 'planificar', label: T.library.trackDetail.seccionesParaPlanificarUnaMezcla, onSelect: () => onEditPlanningSections(registryTrackId) }] : []),
    ...(path ? [{ id: 'archivo', label: showFile ? t.ocultarArchivo : t.mostrarArchivo, onSelect: () => setShowFile((v) => !v) }] : []),
    ...(onRemove ? [{ id: 'sacar', label: t.sacarTrack, onSelect: onRemove }] : []),
  ]

  const missing = entry ? missingText(trackProgress(entry, entry.contentId ? questions[entry.contentId] ?? [] : [])) : ''
  // the box of each waveform is black while it loads; the waveform appears whole, with no movement
  const box = (height: number) => ({ height, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden', background: waveBox.background } as const)
  return (
    <aside data-track-detail aria-label={row.title} style={{ borderTop: `1px solid ${colors.buttonBorder}`, background: colors.card, padding: '14px 24px', fontSize: 13, maxHeight: '54vh', overflowY: 'auto', marginBottom: 'var(--pha-status-h, 0px)' }}>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
        {/* the names give way (and wrap among themselves); the buttons stay on their line */}
        <div style={{ flex: 1, minWidth: 0, display: 'flex', gap: '2px 14px', alignItems: 'baseline', flexWrap: 'wrap' }}>
          <span style={{ fontSize: 17, fontWeight: 800 }}>{row.title}</span>
          <span style={{ color: colors.textDim }}>{artistLabel(row.artist)}</span>
          <span style={{ color: colors.textDim }}>{row.bpm !== null ? Math.round(row.bpm * 10) / 10 : '—'}{T.library.trackDetail.bpm}{row.tone ?? '—'}</span>
        </div>
        {onOpenInPrepare && <Button onClick={onOpenInPrepare}>{t.abrirEnPreparar}</Button>}
        {items.length > 0 && <Menu label={t.masDelTrack} trigger={<Ellipsis size={16} aria-hidden />} items={items} />}
        <Button aria-label={t.cerrarDetalle} title={t.cerrarDetalle} onClick={onClose}><X size={16} aria-hidden /></Button>
      </div>

      {waveKey && !waveError && (
        <>
          <div data-rail="detail" onPointerDown={down} onPointerMove={move} onPointerUp={() => { drag.current = null }}
            style={{ ...box(84 + MARK_STRIP_HEIGHT.cues), marginTop: 10, cursor: 'grab', touchAction: 'none' }}>
            <DetailMarks markers={cueMks} currentTimeSeconds={seconds} pxPerSecond={PX_PER_SECOND} playheadRatio={PLAYHEAD_RATIO} />
            <div style={{ height: 84 }}>
            {threeBand ? (
              <CDJWaveform source={source} real={real} currentTimeSeconds={seconds} beatTimes={beatTimes} phraseSegments={[]} mode="threeBand"
                pxPerSecond={PX_PER_SECOND} playheadRatio={PLAYHEAD_RATIO} spans={spans}
                markers={[...gridMks, ...cueMks, { timeSeconds: seconds, label: '', color: waveMarker.position, style: 'solid', glow: 4 }]} />
            ) : (
              <div role="status" data-wave-loading style={{ height: '100%', display: 'grid', placeItems: 'center', color: waveBox.text }}>{t.cargandoOnda}</div>
            )}
            </div>
          </div>
          <div data-rail="overview" style={{ ...box(40 + MARK_STRIP_HEIGHT.cues), marginTop: 4 }}>
            <OverviewMarks markers={cueMks} durationSeconds={real.meta.durationSeconds} onPointer={(frac) => seek(overviewMsAtFrac(frac, duration * 1000))} />
            <div style={{ height: 40 }}>
            {threeBand && (
              <CDJOverview source={source} real={real} currentTimeSeconds={seconds} mode="threeBand" pxPerSecond={PX_PER_SECOND}
                playheadRatio={PLAYHEAD_RATIO} markers={cueMks} onOverviewPointer={(frac: number) => seek(overviewMsAtFrac(frac, duration * 1000))} />
            )}
            </div>
          </div>
          {threeBand && !threeBand.available && <Notice kind="warn" style={{ fontSize: 12 }}>{T.library.trackDetail.rekordboxTodaviaNoGeneroLa}</Notice>}
        </>
      )}
      {waveError && (
        <div style={{ marginTop: 10, display: 'flex', gap: 10, alignItems: 'center' }}>
          <Notice kind="error">{T.library.trackDetail.noSePudoLeerLa}</Notice>
          <Button small onClick={() => { setWaveError(false); setWaveTry((n) => n + 1) }}>{t.probarOtraVez}</Button>
        </div>
      )}

      {hasAudio && (
        <div style={{ marginTop: 10 }}>
          <ScrubbablePlayer large ref={player} src={cueClipUrl(entry.key, 0, 0, true)} duration={row.durationSeconds ?? undefined} onPlayingChange={setPlaying} onTimeUpdate={setSeconds} />
        </div>
      )}

      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 18px', marginTop: 12 }}>
        <b data-track-status title={missing || undefined}>{row.status.label}</b>
        <span style={{ display: 'inline-flex', flexWrap: 'wrap', alignItems: 'center', gap: '4px 14px' }}>
          <span style={{ color: colors.textFaint }}>{row.cues.length === 0 ? t.sinCues : row.pending ? t.cuesSinEscribir : t.cues}</span>
          {row.cues.map((c, i) => (
            <button type="button" key={i} data-cue onClick={() => seek(c.ms)} title={c.comment || undefined} aria-label={t.irAlCue(mmSs(c.ms / 1000), c.comment ?? '')}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: 0, background: 'transparent', border: 'none', cursor: 'pointer', color: colors.textDim, font: 'inherit' }}>
              <Dot color={c.color} />
              <span>{mmSs(c.ms / 1000)}</span>
            </button>
          ))}
        </span>
        <span style={{ color: colors.textFaint }}>{playlists.length ? t.enPlaylists(playlists.join(' · ')) : t.enNinguna}</span>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '4px 16px', marginTop: 6, fontSize: 12, color: colors.textFaint }}>
        <span>{t.voz(row.voice)}</span>
        <span>{t.secciones(row.sections ? SECTIONS_LABEL[row.sections] : '—')}</span>
        <span>{t.agregado(formatAdded(row.addedDate))}</span>
        <Stars rating={row.rating} />
        <Dot color={row.color} />
        {missing && <span data-track-missing>{missing}</span>}
      </div>
      {showFile && (
        <div data-track-file style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginTop: 8, fontSize: 12 }}>
          <span style={{ color: colors.textFaint }}>{t.archivo}</span>
          <span style={{ color: colors.textDim, wordBreak: 'break-all' }}>{path}</span>
          <Button small onClick={() => { void navigator.clipboard.writeText(path).then(() => setCopied(true)) }}>{copied ? t.copiada : t.copiarRuta}</Button>
        </div>
      )}
    </aside>
  )
}
