// Reusable scrubbable audio fragment player: play/pause + a draggable/clickable seek bar + current/total time.
// Same interaction as Discover's InlineAudioPlayer, rebuilt here (frontend/src/prepare is a separate scope) for
// every place Prepare plays a fragment - currently the "Vocales" question clip (VocalSection.tsx).
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { Pause, Play } from 'lucide-react'
import { colors } from '../app/theme'
import { formatTime, isValidDuration, seekBarToTime, seekBarValue, SEEK_BAR_MAX } from './audioPlayerLogic'
import { useWholeAudio } from './wholeAudio'
import { applyPlaybackRate, cyclePlaybackRate, playbackRateLabel } from '../app/playbackRate'
import { usePlaybackRate } from '../app/usePlaybackRate'
import LoadingIndicator from '../app/LoadingIndicator'
import SeekBar from '../app/SeekBar'
import { T } from '../texts'
import { Button } from '../app/ui/Button'

export interface ScrubbablePlayerHandle {
  /** Jumps to ``seconds`` into the clip and starts playing - e.g. "Ir a donde detectó voz". */
  seekTo: (seconds: number) => void
  /** Moves the position WITHOUT starting playback (unlike seekTo) - e.g. "Para revisar"'s CUE button, which must
   * do nothing to play state while paused (and be a no-op entirely while playing). */
  seekToSilent: (seconds: number) => void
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
  /** Where playback starts (seconds into the clip), the first time and again after it ends. The part before it stays
   * reachable with the bar. */
  startAt?: number
  onPlayingChange?: (playing: boolean) => void
  /** Current playback position (seconds into the clip) on every `timeupdate` - e.g. so a waveform can draw a
   * playhead in sync with this player, without duplicating its own `<audio>` element. */
  onTimeUpdate?: (seconds: number) => void
  /** Only the audio (and "Preparando audio…"): for a screen that draws its own button and reads the position on its waveform. */
  bare?: boolean
  /** Biblioteca's open track: a bigger play button and the time said as «0:00 de 5:59». */
  large?: boolean
}

const NOTICE_AFTER_MS = 400

const ScrubbablePlayer = forwardRef<ScrubbablePlayerHandle, Props>(function ScrubbablePlayer({ src, duration: knownDuration, startAt = 0, onPlayingChange, onTimeUpdate, bare = false, large = false }, handleRef) {
  const ref = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [current, setCurrent] = useState(0)
  const [browserDuration, setBrowserDuration] = useState(0)
  // Reactive twin of wantsPlayRef (2026-10-07) - only for the "Preparando audio…" indicator below; the ref itself
  // stays the source of truth play()/toggle() actually act on, untouched.
  const [preparing, setPreparing] = useState(false)
  const duration = isValidDuration(knownDuration ?? NaN) ? (knownDuration as number) : browserDuration

  const playPromiseRef = useRef<Promise<void> | null>(null)
  const wantsPlayRef = useRef(false)
  const soughtRef = useRef(false) // someone already placed the playhead in this source: startAt must not move it
  const pendingSeekRef = useRef<number | null>(null) // placed before the audio arrived: applied when it does
  const file = useWholeAudio(src)
  // said only when a play was asked for and the audio is still not there a moment later
  const [late, setLate] = useState(false)
  useEffect(() => {
    if (!preparing) return
    const id = setTimeout(() => setLate(true), NOTICE_AFTER_MS)
    return () => { clearTimeout(id); setLate(false) }
  }, [preparing])

  // Playback speed (x1 / x1.5 / x2): shared by every player and kept outside this component, so a new question or cue
  // (a remount, or a new `src`) keeps the speed that was chosen. Re-applied on every source load, since the browser
  // resets it then.
  const rate = usePlaybackRate()
  useEffect(() => applyPlaybackRate(ref.current, rate), [rate, src])

  // A new fragment (different question) always starts paused, at the beginning. Only when `src` really CHANGES: on mount
  // everything is already fresh, and React's development double-run of this effect used to wipe a play request made right
  // after mounting - "Escuchar el tramo" sought to the spot and stayed paused (2026-12-10).
  const lastSrcRef = useRef(src)
  useEffect(() => {
    if (lastSrcRef.current === src) return
    lastSrcRef.current = src
    soughtRef.current = false
    pendingSeekRef.current = null
    setPlaying(false)
    setCurrent(0)
    setBrowserDuration(0)
    playPromiseRef.current = null
    wantsPlayRef.current = false
    setPreparing(false)
  }, [src])

  // "Escuchar completo" (the full track) takes several seconds to transcode server-side before ANY data arrives -
  // calling play() during that window (readyState 0, nothing buffered yet) reliably made Chrome give up on the
  // source entirely ("Failed to load because no supported source was found"), permanently, even though the HTML
  // spec says play() on an unready element should just queue and start once data shows up. Confirmed directly: the
  // exact same tap, issued only after readyState had already reached "canplay" (metadata + enough data buffered),
  // always worked; issued any earlier, it always eventually failed - repeated taps only added noise on top; a
  // single early tap was already enough to break it. The short clip player (loads in well under a second) never
  // hits this, since it's always past "canplay" before a real user could tap. Deferring the actual play() call to
  // the browser's own `canplay` event when it isn't ready yet is what avoided the failure in testing.
  const safePlay = (a: HTMLAudioElement) => {
    wantsPlayRef.current = false
    setPreparing(false)
    const p = a.play()
    playPromiseRef.current = p
    p.catch(() => {}).finally(() => {
      if (playPromiseRef.current === p) playPromiseRef.current = null
    })
  }
  const safePause = (a: HTMLAudioElement) => {
    wantsPlayRef.current = false
    if (playPromiseRef.current) void playPromiseRef.current.finally(() => a.pause())
    else a.pause()
  }
  /** play(), but deferred to `canplay` (see the <audio onCanPlay> below) if the element isn't there yet. */
  const requestPlay = (a: HTMLAudioElement) => {
    if (!a.paused) return // already playing: a jump goes on from the new place by itself
    if (a.readyState >= 3) safePlay(a)
    else {
      wantsPlayRef.current = true
      // right after a jump the element is briefly "not ready" with the audio already here: nothing to announce
      setPreparing(a.readyState === 0)
    }
  }
  const place = (a: HTMLAudioElement, seconds: number) => {
    const target = Math.max(0, seconds)
    soughtRef.current = true
    pendingSeekRef.current = a.readyState === 0 ? target : null
    a.currentTime = target
    setCurrent(target) // instant feedback; the next `timeupdate` will confirm it
  }

  useImperativeHandle(handleRef, () => ({
    seekTo: (seconds: number) => {
      const a = ref.current
      if (!a) return
      place(a, seconds)
      requestPlay(a)
    },
    seekToSilent: (seconds: number) => {
      const a = ref.current
      if (a) place(a, seconds)
    },
    pause: () => {
      const a = ref.current
      if (a) safePause(a)
    },
    getCurrentTime: () => pendingSeekRef.current ?? ref.current?.currentTime ?? 0,
  }), [])

  const toggle = () => {
    const a = ref.current
    if (!a) return
    if (playPromiseRef.current) return // a play() is already settling - ignore extra taps rather than racing a pause() against it
    if (wantsPlayRef.current) {
      wantsPlayRef.current = false // still waiting on canplay - a second tap cancels the pending intent
      setPreparing(false)
      return
    }
    if (a.paused) requestPlay(a)
    else safePause(a)
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, position: 'relative' }}>
      {!bare && <>
      <Button
        onClick={toggle}
        aria-label={playing ? T.prepare.scrubbablePlayer.pausar : T.prepare.scrubbablePlayer.reproducir}
        kind="primary" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: large ? 44 : 34, height: large ? 40 : 30, padding: 0, flex: 'none' }}
      >
        {playing ? <Pause size={14} /> : <Play size={14} />}
      </Button>
      <SeekBar
        max={SEEK_BAR_MAX}
        value={seekBarValue(current, duration)}
        disabled={!isValidDuration(duration)}
        onChange={(e) => {
          const a = ref.current
          if (a && isValidDuration(duration)) a.currentTime = seekBarToTime(Number(e.target.value), duration)
        }}
      />
      <span data-audio-time style={{ fontSize: large ? 13 : 10.5, color: colors.textFaint, fontVariantNumeric: 'tabular-nums', flex: 'none' }}>
        {large ? T.prepare.scrubbablePlayer.tiempoDe(formatTime(current), formatTime(duration)) : `${formatTime(current)} / ${formatTime(duration)}`}
      </span>
      </>}
      {/* out of the flow: it never pushes the screen */}
      {preparing && late && (
        <span data-audio-loading style={{ position: 'absolute', left: 0, pointerEvents: 'none', whiteSpace: 'nowrap', ...(bare ? { bottom: '100%' } : { top: '100%' }) }}>
          <LoadingIndicator label={T.prepare.scrubbablePlayer.preparandoAudio} />
        </span>
      )}
      {!bare && <button
        onClick={() => cyclePlaybackRate()}
        aria-label={T.prepare.scrubbablePlayer.velocidadDeReproduccion(playbackRateLabel(rate))}
        title={T.prepare.scrubbablePlayer.velocidadDeReproduccionX1X1}
        data-playback-rate={rate}
        style={{ flex: 'none', minWidth: 38, height: 24, padding: '0 6px', borderRadius: 6, cursor: 'pointer', fontSize: 10.5, fontWeight: 700,
          background: rate === 1 ? 'transparent' : colors.selected, color: rate === 1 ? colors.textDim : colors.text, border: `1px solid ${rate === 1 ? colors.buttonBorder : colors.text}` }}
      >
        {playbackRateLabel(rate)}
      </button>}
      <audio
        ref={ref}
        src={file}
        preload="metadata"
        onPlay={() => {
          setPlaying(true)
          onPlayingChange?.(true)
        }}
        onPause={() => {
          setPlaying(false)
          onPlayingChange?.(false)
        }}
        onEnded={(e) => {
          if (startAt > 0) e.currentTarget.currentTime = startAt
          setPlaying(false)
          onPlayingChange?.(false)
        }}
        onLoadedMetadata={(e) => {
          applyPlaybackRate(e.currentTarget, rate)
          setBrowserDuration(e.currentTarget.duration)
          if (pendingSeekRef.current !== null) e.currentTarget.currentTime = pendingSeekRef.current
          else if (startAt > 0 && !soughtRef.current) e.currentTarget.currentTime = startAt
          pendingSeekRef.current = null
        }}
        onCanPlay={(e) => { if (wantsPlayRef.current) safePlay(e.currentTarget) }}
        // audio that cannot be loaded must not leave a play request (and its "Preparando audio…") waiting forever
        onError={() => { wantsPlayRef.current = false; setPreparing(false); setPlaying(false); onPlayingChange?.(false) }}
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
