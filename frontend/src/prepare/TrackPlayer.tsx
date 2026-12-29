// The track's audio and its waveform. The player is there whenever the track has audio - with or without a plan, cues or a
// grid - and always plays the whole track; a question's stretch starts exactly where it starts (no lead-in) and stops at its
// end. What the buttons say comes only from what the <audio> element really does.
import { waveMarker } from '../app/theme'
import { Pause, Play } from '../app/ui/icons'
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode } from 'react'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from './ScrubbablePlayer'
import Timeline, { type RailSpan } from './Timeline'
import { Button } from '../app/ui/Button'
import { T } from '../texts'
import { reviewApi } from './reviewApi'
import { cueClipUrl, jumpByPulses, toThreeBandWaveform, type ReviewEntry, type ReviewPreview, type sectionBands, type ThreeBandWaveform } from './reviewLogic'

export interface Stretch {
  start: number
  end: number
}

export interface TrackPlayerHandle {
  /** Space: play / pause the stretch when there is one, else from where it is. */
  toggle: () => void
  /** The stretch again, from its start. */
  replay: () => void
  /** ±32 pulses = 8 bars. */
  jumpBars: (direction: -1 | 1) => void
}

interface Props {
  entry: ReviewEntry
  preview: ReviewPreview | null
  stretch?: Stretch | null
  sections?: { bands: ReturnType<typeof sectionBands>; marks: Array<{ ms: number; letter: string }> } | undefined
  onPlayingChange?: (playing: boolean) => void
  /** where the white line is, in seconds of the whole track */
  onSeconds?: (seconds: number) => void
  /** only the whole track with its cues (the result screens) */
  overview?: boolean
  /** no waveform at all: only the sound and its button */
  waveless?: boolean
  /** a listen button of its own, with these words, for the screens that draw none */
  listen?: { label: string; primary?: boolean }
  /** what goes on the same line as that button */
  beside?: ReactNode
}

const TrackPlayer = forwardRef<TrackPlayerHandle, Props>(function TrackPlayer({ entry, preview, stretch = null, sections, onPlayingChange, onSeconds, overview = false, waveless = false, listen, beside }, handle) {
  const player = useRef<ScrubbablePlayerHandle>(null)
  const [playing, setPlaying] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const stopAt = useRef<number | null>(null)
  const [threeBand, setThreeBand] = useState<ThreeBandWaveform | null>(null)

  useEffect(() => {
    if (!entry.inRekordbox || waveless) return
    let alive = true
    void reviewApi.waveform3Band(entry.key).then((res) => { if (alive && res.ok) setThreeBand(toThreeBandWaveform(res.data)) })
    return () => { alive = false }
  }, [entry.key, entry.inRekordbox, waveless])

  const report = useRef(onSeconds)
  report.current = onSeconds
  useEffect(() => { report.current?.(seconds) }, [seconds])

  // a smooth playhead while it plays, and the stop at the end of the stretch
  useEffect(() => {
    if (!playing) return
    let raf = 0
    const tick = () => {
      const t = player.current?.getCurrentTime() ?? 0
      setSeconds(t)
      if (stopAt.current !== null && t >= stopAt.current) {
        stopAt.current = null
        player.current?.pause()
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing])

  // a new question: the waveform and the audio go to where its stretch starts
  const start = stretch?.start ?? null
  useEffect(() => {
    stopAt.current = null
    if (start === null) return
    player.current?.pause()
    player.current?.seekToSilent(start)
    setSeconds(start)
  }, [start])

  const playStretch = () => {
    if (!stretch) return
    stopAt.current = stretch.end
    setSeconds(stretch.start) // at once: until the next timeupdate it would still read "at the end" and pause itself
    player.current?.seekTo(stretch.start)
  }
  const go = (target: number) => {
    stopAt.current = null
    setSeconds(target)
    if (playing) player.current?.seekTo(target)
    else player.current?.seekToSilent(target)
  }
  const toggle = () => {
    if (playing) player.current?.pause()
    else if (stretch) playStretch()
    else player.current?.seekTo(player.current.getCurrentTime())
  }
  useImperativeHandle(handle, () => ({
    toggle,
    replay: playStretch,
    jumpBars: (direction) => {
      const target = preview ? jumpByPulses(preview.grid, seconds * 1000, direction * 32) : null
      if (target !== null) go(target / 1000)
    },
  }))

  const focusSpans = useMemo((): RailSpan[] | undefined => (stretch && !sections ? [{ startSeconds: stretch.start, endSeconds: stretch.end, color: waveMarker.focus, opacity: 0.24 }] : undefined), [stretch?.start, stretch?.end, sections])

  if (entry.audioMissing) return null
  return (
    <div data-track-player data-playing={playing}>
      <ScrubbablePlayer bare ref={player} src={cueClipUrl(entry.key, 0, undefined, true)} onTimeUpdate={setSeconds}
        onPlayingChange={(p) => { setPlaying(p); onPlayingChange?.(p) }} />
      {!waveless && preview && preview.grid.length > 0 && (
        <div>
          <Timeline overviewOnly={overview} entryKey={entry.key} trackName={entry.name} preview={preview} phase={entry.decision.phase_offset_beats ?? 0}
            threeBand={threeBand} currentTimeSeconds={seconds} onSeek={(ms) => go(ms / 1000)} sections={sections}
            {...(focusSpans ? { focusSpans } : {})} />
        </div>
      )}
      {listen && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, marginTop: waveless ? 0 : 4 }}>
          <Button data-play kind={listen.primary ? 'primary' : 'secondary'} onClick={toggle}>{playing ? <Pause /> : <Play />}{playing ? T.prepare.preparar.pausar : listen.label}</Button>
          {beside}
        </div>
      )}
    </div>
  )
})

export default TrackPlayer
