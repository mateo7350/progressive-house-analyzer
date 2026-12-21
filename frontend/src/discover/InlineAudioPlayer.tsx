// Minimal in-app preview player for Discover cards with a real public
// Bandcamp stream. `src` is the server's stable proxy path (never a signed
// Bandcamp URL) - the proxy re-resolves the signed stream at request time
// and supports Range, so seeking works and an expired signed URL is
// recovered server-side. No autoplay, and no network request at all until
// the user presses play. Unmounting (page navigation, pagination, a new
// search) always pauses and releases the audio - no zombie playback.
import { useEffect, useRef, useState } from 'react'
import { Play, Pause } from 'lucide-react'
import { colors, FONT_MONO } from '../app/theme'
import { claimPlayback, releasePlayback } from './audioPlaybackRegistry'
import { applyPlaybackRate, cyclePlaybackRate, getPlaybackRate, playbackRateLabel } from '../app/playbackRate'
import { usePlaybackRate } from '../app/usePlaybackRate'
import PreviewWaveform from './PreviewWaveform'
import { apiGetOptional } from '../api/client'
import { WaveformEnvelopeSchema } from '../api/phaSchemas'
import { T } from '../texts'

function fmt(sec: number): string {
  if (!isFinite(sec) || sec < 0) sec = 0
  return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, '0')}`
}

export default function InlineAudioPlayer({
  src,
  waveformSrc,
  registerToggle,
  onPlayingChange,
}: {
  src: string
  /** Stable server path for the mini waveform sparkline (buildWaveformPath) - undefined means no preview waveform
   * for this card (same presence rule as `src` itself). Fetched once, the first time the user presses play - never
   * eagerly on render (same "nothing until play" policy `src` already follows via preload='none'). */
  waveformSrc?: string
  /** Lets the card's large artwork Play button drive this same player. */
  registerToggle?: (toggle: (() => void) | null) => void
  onPlayingChange?: (playing: boolean) => void
}) {
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const stopRef = useRef<() => void>(() => {})
  const [playing, setPlaying] = useState(false)
  const [loading, setLoading] = useState(false)
  const [failed, setFailed] = useState(false)
  const [current, setCurrent] = useState(0)
  const [duration, setDuration] = useState(0)
  const [waveformEnvelope, setWaveformEnvelope] = useState<number[] | null>(null)
  const [waveformDurationSeconds, setWaveformDurationSeconds] = useState(0)
  const waveformRequestedRef = useRef(false)

  function loadWaveformOnce() {
    if (!waveformSrc || waveformRequestedRef.current) return
    waveformRequestedRef.current = true
    apiGetOptional(waveformSrc, WaveformEnvelopeSchema)
      .then((data) => {
        if (data?.ok && data.envelope) {
          setWaveformEnvelope(data.envelope)
          if (typeof data.durationMs === 'number') setWaveformDurationSeconds(data.durationMs / 1000)
        }
      })
      .catch(() => {
        // Best-effort only - a failed waveform fetch never affects playback itself, so the player stays usable
        // with just no sparkline shown.
      })
  }
  // Playback speed (x1 / x1.5 / x2), shared with every other player of the app and kept outside this component.
  const rate = usePlaybackRate()
  useEffect(() => applyPlaybackRate(audioRef.current, rate), [rate])

  function ensureAudio(): HTMLAudioElement {
    if (audioRef.current) return audioRef.current
    const audio = new Audio()
    audio.preload = 'none'
    audio.addEventListener('play', () => {
      setPlaying(true)
      onPlayingChange?.(true)
      loadWaveformOnce()
    })
    audio.addEventListener('pause', () => {
      setPlaying(false)
      onPlayingChange?.(false)
    })
    audio.addEventListener('ended', () => {
      setPlaying(false)
      onPlayingChange?.(false)
      releasePlayback(stopRef.current)
    })
    audio.addEventListener('waiting', () => setLoading(true))
    audio.addEventListener('playing', () => {
      setLoading(false)
      setFailed(false)
    })
    audio.addEventListener('loadedmetadata', () => {
      applyPlaybackRate(audio, getPlaybackRate()) // the browser resets the speed when a source loads
      setDuration(audio.duration)
    })
    audio.addEventListener('timeupdate', () => setCurrent(audio.currentTime))
    audio.addEventListener('error', () => {
      setLoading(false)
      setPlaying(false)
      setFailed(true)
    })
    audio.src = src
    applyPlaybackRate(audio, getPlaybackRate())
    audioRef.current = audio
    stopRef.current = () => audio.pause()
    return audio
  }

  async function togglePlay() {
    const audio = ensureAudio()
    if (!audio.paused) {
      audio.pause()
      return
    }
    setFailed(false)
    setLoading(true)
    claimPlayback(stopRef.current)
    try {
      await audio.play()
    } catch {
      setLoading(false)
      setFailed(true)
      releasePlayback(stopRef.current)
    }
  }

  function retry() {
    const audio = audioRef.current
    if (audio) {
      audio.removeAttribute('src')
      audio.load()
      audioRef.current = null
    }
    setFailed(false)
    setCurrent(0)
    setDuration(0)
    void togglePlay()
  }

  const togglePlayRef = useRef(togglePlay)
  togglePlayRef.current = togglePlay
  useEffect(() => {
    registerToggle?.(() => void togglePlayRef.current())
    return () => {
      registerToggle?.(null)
      const audio = audioRef.current
      if (audio) {
        audio.pause()
        audio.removeAttribute('src')
        audio.load()
        audioRef.current = null
      }
      releasePlayback(stopRef.current)
    }
  }, [])

  if (failed) {
    return (
      <div style={{ fontSize: 10.5, color: colors.textFaint, display: 'flex', gap: 8, alignItems: 'center' }}>
        {T.discover.inlineAudioPlayer.elAudioNoEstaDisponible}
        <button onClick={retry} style={{ background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, borderRadius: 6, fontSize: 10.5, padding: '2px 8px', cursor: 'pointer' }}>
          {T.discover.inlineAudioPlayer.reintentar}
        </button>
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      {waveformEnvelope && <PreviewWaveform envelope={waveformEnvelope} height={28} durationSeconds={waveformDurationSeconds} />}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <button
        onClick={togglePlay}
        aria-label={playing ? T.discover.inlineAudioPlayer.pausar : T.discover.inlineAudioPlayer.escuchar}
        style={{ background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, color: colors.text, borderRadius: 6, width: 30, height: 26, display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', flex: 'none' }}
      >
        {playing ? <Pause size={13} /> : <Play size={13} />}
      </button>
      <input
        type="range"
        min={0}
        max={1000}
        value={duration > 0 ? Math.round((current / duration) * 1000) : 0}
        disabled={duration <= 0}
        onChange={(e) => {
          const audio = audioRef.current
          if (audio && duration > 0) audio.currentTime = (Number(e.target.value) / 1000) * duration
        }}
        style={{ flex: 1, minWidth: 0, accentColor: colors.accent }}
      />
      <span style={{ fontSize: 10.5, color: colors.textFaint, fontVariantNumeric: 'tabular-nums', fontFamily: FONT_MONO, flex: 'none' }}>
        {loading ? '…' : `${fmt(current)} / ${fmt(duration)}`}
      </span>
      <button
        onClick={() => cyclePlaybackRate()}
        aria-label={T.discover.inlineAudioPlayer.velocidad(playbackRateLabel(rate))}
        title={T.discover.inlineAudioPlayer.velocidadX1X15X2}
        data-playback-rate={rate}
        style={{ flex: 'none', minWidth: 38, height: 24, padding: '0 6px', borderRadius: 6, cursor: 'pointer', fontFamily: FONT_MONO, fontSize: 10.5, fontWeight: 700,
          background: rate === 1 ? 'transparent' : colors.accent, color: rate === 1 ? colors.textDim : colors.accentText, border: `1px solid ${rate === 1 ? colors.inputBorder : colors.accent}` }}
      >
        {playbackRateLabel(rate)}
      </button>
      </div>
    </div>
  )
}
