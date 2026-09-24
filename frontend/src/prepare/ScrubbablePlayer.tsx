// Reusable scrubbable audio fragment player: play/pause + a draggable/clickable seek bar + current/total time.
// Same interaction as Discover's InlineAudioPlayer, rebuilt here (frontend/src/prepare is a separate scope) for
// every place Prepare plays a fragment - currently the "Vocales" question clip (VocalSection.tsx).
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { Pause, Play } from 'lucide-react'
import { colors, buttonPrimary, FONT_MONO } from '../app/theme'
import { formatTime, isValidDuration, seekBarToTime, seekBarValue, SEEK_BAR_MAX } from './audioPlayerLogic'

export interface ScrubbablePlayerHandle {
  /** Jumps to ``seconds`` into the clip and starts playing - e.g. "Ir a donde detectó voz". */
  seekTo: (seconds: number) => void
  /** Pauses playback without moving the seek position - used to keep only one "Vocales" clip playing at a time. */
  pause: () => void
  /** The <audio> element's own currentTime, read directly (not through React state/onTimeUpdate, which only fires
   * a few times a second) - for a caller that wants to sample it every animation frame for a smooth playhead. */
  getCurrentTime: () => number
}

interface Props {
  src: string
  /** Authoritative clip length in seconds, when the caller already knows it (e.g. vocalLogic's clipDuration()).
   * A piped/streamed clip's own container often has no reliable duration, so <audio>'s `loadedmetadata` value is
   * NOT trusted once this is given - it is only used as a fallback while this prop is absent. */
  duration?: number
  onPlayingChange?: (playing: boolean) => void
  /** Current playback position (seconds into the clip) on every `timeupdate` - e.g. so a waveform can draw a
   * playhead in sync with this player, without duplicating its own `<audio>` element. */
  onTimeUpdate?: (seconds: number) => void
}

const ScrubbablePlayer = forwardRef<ScrubbablePlayerHandle, Props>(function ScrubbablePlayer({ src, duration: knownDuration, onPlayingChange, onTimeUpdate }, handleRef) {
  const ref = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [current, setCurrent] = useState(0)
  const [browserDuration, setBrowserDuration] = useState(0)
  const duration = isValidDuration(knownDuration ?? NaN) ? (knownDuration as number) : browserDuration

  // A new fragment (different question) always starts paused, at the beginning.
  useEffect(() => {
    setPlaying(false)
    setCurrent(0)
    setBrowserDuration(0)
  }, [src])

  useImperativeHandle(handleRef, () => ({
    seekTo: (seconds: number) => {
      const a = ref.current
      if (!a) return
      const target = Math.max(0, seconds)
      a.currentTime = target
      setCurrent(target) // instant feedback; the next `timeupdate` will confirm it
      void a.play()
    },
    pause: () => {
      ref.current?.pause()
    },
    getCurrentTime: () => ref.current?.currentTime ?? 0,
  }), [])

  const toggle = () => {
    const a = ref.current
    if (!a) return
    if (a.paused) void a.play()
    else a.pause()
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <button
        onClick={toggle}
        aria-label={playing ? 'Pausar' : 'Reproducir'}
        style={{ ...buttonPrimary, display: 'flex', alignItems: 'center', justifyContent: 'center', width: 34, height: 30, padding: 0, flex: 'none' }}
      >
        {playing ? <Pause size={14} /> : <Play size={14} />}
      </button>
      <input
        type="range"
        min={0}
        max={SEEK_BAR_MAX}
        value={seekBarValue(current, duration)}
        disabled={!isValidDuration(duration)}
        onChange={(e) => {
          const a = ref.current
          if (a && isValidDuration(duration)) a.currentTime = seekBarToTime(Number(e.target.value), duration)
        }}
        style={{ flex: 1, minWidth: 0, accentColor: colors.accent }}
      />
      <span style={{ fontSize: 10.5, color: colors.textFaint, fontVariantNumeric: 'tabular-nums', fontFamily: FONT_MONO, flex: 'none' }}>
        {formatTime(current)} / {formatTime(duration)}
      </span>
      <audio
        ref={ref}
        src={src}
        // "metadata" (a lightweight partial fetch just to resolve duration) is fine for a small pad-bounded clip,
        // but the server has no Range-request support (a plain 200 + the full re-transcoded body every time, no
        // Content-Length) - for a full-track stream (no `duration` prop given, e.g. "Escuchar completo") the
        // browser's metadata-only probe never resolves against that, and playback can get stuck even after
        // play() is called. "auto" (eager loading) avoids that: only kicks in when the caller doesn't already
        // know the duration, so the normal clip case is unaffected.
        preload={isValidDuration(knownDuration ?? NaN) ? 'metadata' : 'auto'}
        onPlay={() => {
          setPlaying(true)
          onPlayingChange?.(true)
        }}
        onPause={() => {
          setPlaying(false)
          onPlayingChange?.(false)
        }}
        onEnded={() => {
          setPlaying(false)
          onPlayingChange?.(false)
        }}
        onLoadedMetadata={(e) => setBrowserDuration(e.currentTarget.duration)}
        onTimeUpdate={(e) => {
          const t = e.currentTarget.currentTime
          setCurrent(t)
          onTimeUpdate?.(t)
        }}
      />
    </div>
  )
})

export default ScrubbablePlayer
