// One release as a row: listen, what it is, what it costs, «Lo quiero» and the cross. «Lo quiero» opens under the row
// what is needed to bring its file in.
import { useRef } from 'react'
import { Check, ExternalLink, Pause, Play, Star, X } from 'lucide-react'
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import { colors, dotEdge, inputStyle, REKORDBOX_COLOR_HEX } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { useTiming } from '../app/useTiming'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'
import { Folding } from '../app/ui/Folding'
import DestinationPicker, { type Destinations } from '../library/DestinationPicker'
import { destinationValue, NO_DESTINATION } from '../library/destinationLogic'
import { T } from '../texts'
import type { OwnedMatch } from './bandcampCollectionProvider'
import type { Choice, Fetching } from './discoverStore'
import { openInBandcampLabel, priceText } from './discoverViewLogic'
import type { DiscoveryResult } from './discoveryProvider'
import InlineAudioPlayer from './InlineAudioPlayer'

const COLOR_ORDER = ['pink', 'red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple'] as const
const label = { fontSize: 11.5, color: colors.textDim, marginBottom: 6 } as const
const clip = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } as const

export interface RowProps {
  result: DiscoveryResult
  choice: Choice | undefined
  fetching: Fetching | undefined
  owned: OwnedMatch | undefined
  opened: boolean
  wanted: boolean
  destinations: Destinations
  /** 'playing' | 'paused' once its audio has been started (the bar stays), else undefined */
  audio: 'playing' | 'paused' | undefined
  embed: boolean
  onToggleAudio: () => void
  registerToggle: (toggle: (() => void) | null) => void
  onPlayingChange: (playing: boolean) => void
  onWant: () => void
  onDiscard: () => void
  onChoose: (patch: Partial<Choice>) => void
  onOpenBandcamp: () => void
  onFile: (file: File) => void
  onDownload: () => void
  onMarkSections: (path: string | undefined) => void
}

export default function ResultRow(p: RowProps) {
  const t = T.discover.discoverView
  const r = p.result
  const { base } = useTiming()
  const file = useRef<HTMLInputElement>(null)
  const c: Choice = p.choice ?? { comment: '' }
  const got = p.fetching?.stage === 'done' ? p.fetching : null
  const failed = p.fetching?.stage === 'error' ? p.fetching : null
  const importing = p.fetching?.stage === 'uploading' || p.fetching?.stage === 'saving'
  const downloading = p.fetching?.stage === 'downloading'
  const owned = p.owned?.status === 'YES'
  const missing = [!c.rating && t.faltaEstrellas, !c.color && t.faltaColor, !destinationValue(c.destination ?? NO_DESTINATION) && t.faltaPlaylist].filter((x): x is string => !!x)
  const playable = !!(r.streamPath || r.previewEmbedUrl)
  const playing = p.audio === 'playing' || p.embed
  const stage = p.fetching?.stage === 'uploading' ? t.copiando(p.fetching.percent) : p.fetching?.stage === 'saving' ? t.guardando : null

  return (
    <m.li layout="position" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={base}
      data-release={r.id} style={{ listStyle: 'none', overflow: 'hidden', borderBottom: `1px solid ${colors.divider}`, background: p.wanted ? colors.card : undefined }}>
      <div className="pha-disc-row">
        <Button className="pha-disc-play" kind={playing ? 'primary' : 'secondary'} disabled={!playable} onClick={p.onToggleAudio}
          aria-label={!playable ? t.sinAudio : playing ? t.pausar(r.title) : t.escuchar(r.title)} title={playable ? undefined : t.sinAudio}
          style={r.artworkUrl && !playing ? { backgroundImage: `url(${r.artworkUrl})`, backgroundSize: 'cover', backgroundPosition: 'center' } : undefined}>
          <span style={r.artworkUrl && !playing ? { background: colors.artworkScrim, color: colors.onArtwork, borderRadius: '50%', display: 'grid', placeItems: 'center', width: 24, height: 24 } : { display: 'grid' }}>
            {playing ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}
          </span>
        </Button>
        <div style={{ minWidth: 0 }}>
          <div data-title style={{ ...clip, fontWeight: 700, fontSize: 14 }} title={r.title}>{r.title}</div>
          <div style={{ ...clip, fontSize: 12, color: colors.textDim }}>{artistLabel(r.artist)}</div>
        </div>
        <div className="pha-disc-middle" data-audio={!!p.audio}>
          {!p.audio && <div style={{ ...clip, fontSize: 12, color: colors.textFaint }} title={[r.tags.join(', '), r.locationText].filter(Boolean).join(' · ')}>{r.tags.slice(0, 3).join(', ') || r.genreText}</div>}
          {r.streamPath && (
            <div style={{ display: p.audio ? undefined : 'none' }}>
              <InlineAudioPlayer bare src={r.streamPath} waveformSrc={r.waveformPath} registerToggle={p.registerToggle} onPlayingChange={p.onPlayingChange} />
            </div>
          )}
        </div>
        <div style={{ fontSize: 12.5 }}>
          {priceText(r)}
          {owned && <div style={{ fontSize: 11, color: colors.textDim }}>{t.yaLoTenes}</div>}
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          {got ? (
            <>
              <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center', fontSize: 12.5, fontWeight: 700 }} title={got.paths.join('\n')}>
                <Check size={14} aria-hidden />{got.how === 'imported' ? t.importado : t.descargado}
              </span>
              <Button small onClick={() => p.onMarkSections(got.paths[0])}>{t.marcarSecciones}</Button>
            </>
          ) : (
            <Button small aria-expanded={p.wanted} onClick={p.onWant}>{t.loQuiero}</Button>
          )}
        </div>
        <Button kind="text" small onClick={p.onDiscard} aria-label={t.noMeInteresa} title={t.noMeInteresa}><X size={15} aria-hidden /></Button>
      </div>

      <AnimatePresence initial={false}>
        {p.embed && r.previewEmbedUrl && (
          <Folding key="embed">
            <iframe title={t.reproductor(r.title)} src={r.previewEmbedUrl} seamless style={{ border: 0, width: '100%', height: 120, borderRadius: 6, marginBottom: 10 }} />
          </Folding>
        )}
        {p.wanted && !got && (
          <Folding key="want">
            <div data-want style={{ padding: '4px 4px 14px 56px', display: 'flex', flexDirection: 'column', gap: 12 }}>
              {owned ? (
                <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                  <Button kind="primary" disabled={downloading} onClick={p.onDownload}>{downloading ? t.descargando : t.descargarDeTuColeccion}</Button>
                </div>
              ) : (
                <>
                  <div className="pha-disc-choose">
                    <div>
                      <div style={label}>{t.estrellas}</div>
                      <div role="group" aria-label={t.estrellas} style={{ display: 'flex' }}>
                        {[1, 2, 3, 4, 5].map((n) => (
                          <button key={n} type="button" aria-label={t.nEstrellas(n)} aria-pressed={c.rating === n} onClick={() => p.onChoose({ rating: n })}
                            style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: '6px 3px', color: (c.rating ?? 0) >= n ? colors.text : colors.checkBorder }}>
                            <Star size={17} aria-hidden fill={(c.rating ?? 0) >= n ? 'currentColor' : 'none'} />
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <div style={label}>{t.color}</div>
                      <div role="group" aria-label={t.color} style={{ display: 'flex', gap: 6, flexWrap: 'wrap', padding: '6px 0' }}>
                        {COLOR_ORDER.map((col) => (
                          <button key={col} type="button" aria-label={t.colores[col]} title={t.colores[col]} aria-pressed={c.color === col} onClick={() => p.onChoose({ color: c.color === col ? null : col })}
                            style={{ width: 18, height: 18, borderRadius: '50%', background: REKORDBOX_COLOR_HEX[col], border: 'none', padding: 0, cursor: 'pointer', boxShadow: c.color === col ? `0 0 0 2px ${colors.bg}, 0 0 0 4px ${colors.text}` : dotEdge }} />
                        ))}
                      </div>
                    </div>
                    <div>
                      <div style={label}>{t.playlist}</div>
                      <DestinationPicker value={c.destination ?? NO_DESTINATION} onChange={(destination) => p.onChoose({ destination })} destinations={p.destinations} />
                    </div>
                    <label>
                      <div style={label}>{t.comentario}</div>
                      <input placeholder={t.opcional} value={c.comment} onChange={(e) => p.onChoose({ comment: e.target.value })} style={{ ...inputStyle, width: '100%', fontSize: 12, height: 32 }} />
                    </label>
                  </div>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Button onClick={p.onOpenBandcamp}><ExternalLink size={14} aria-hidden />{openInBandcampLabel(r.pricing.status, p.opened)}</Button>
                    <Button kind="primary" data-import disabled={importing || missing.length > 0} onClick={() => file.current?.click()} aria-live="polite">{stage ?? t.elegirElArchivo}</Button>
                    <input ref={file} type="file" accept=".wav,.aiff,.aif" hidden disabled={importing || missing.length > 0}
                      onChange={(e) => { const chosen = e.target.files?.[0]; e.target.value = ''; if (chosen) p.onFile(chosen) }} />
                    {!importing && <span data-missing style={{ fontSize: 12, color: colors.textDim }}>{missing.length ? t.faltan(missing) : t.elQueBajaste}</span>}
                  </div>
                </>
              )}
              {failed && (
                <ErrorBox what={failed.message ?? (failed.how === 'imported' ? t.noSePudoImportar : t.noSePudoDescargar)} still={t.nadaSeImporto} detail={failed.detail}
                  onRetry={failed.how === 'downloaded' ? p.onDownload : () => file.current?.click()} />
              )}
            </div>
          </Folding>
        )}
      </AnimatePresence>
    </m.li>
  )
}
