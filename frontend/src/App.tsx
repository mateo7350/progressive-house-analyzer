import { useEffect, useRef, useState } from 'react'
import { BookmarkPlus, ChevronDown, Pause, Play, Trash2 } from 'lucide-react'
import WaveSurfer from 'wavesurfer.js'
import type { AnalysisData, AnalysisWindow, MetricKey, RekordboxWaveformReference } from './types'

type ScaleMode = 'absolute' | 'fit'
type WaveformMode = 'blue' | 'rgb' | 'threeBand'
type WaveformSource = 'rekordboxReference' | 'analyzerGenerated'
type WaveformRenderConfig = {
  width: number | 'container'
  height: number
  baseline: number
}

type EnergyCue = {
  id: string
  timestamp: number
  local_energy_curve: number
  bass_presence: number
  drive: number
  percussive_activity: number
  pulse_clarity: number
}

type MetricScale = { actualMin: number; actualMax: number; scaleMin: number; scaleRange: number }

const METRIC_VIEW_HEIGHT = 330
const METRIC_PLOT_TOP = 26
const METRIC_PLOT_BOTTOM = 304
const WAVEFORM_SOURCE: WaveformSource = 'rekordboxReference'
const WAVEFORM_VERTICAL_PADDING_PX = 32
const PLAYED_WAVEFORM_ALPHA = 0.20

const rekordboxReferenceRenderConfig: WaveformRenderConfig = {
  width: 'container',
  height: 48,
  baseline: 47,
}

const PRIMARY: MetricKey[] = ['energy_v2', 'local_energy_curve', 'bass_presence', 'percussive_activity', 'pulse_clarity']
const SECONDARY: MetricKey[] = [
  'drive', 'density_proxy', 'brightness', 'rhythmic_regularity',
  'rhythmic_activity', 'spectral_activity', 'baseline_energy_score',
]

const METRICS: Record<MetricKey, { label: string; short: string; color: string }> = {
  energy_v2: { label: 'Energy', short: 'ENERGY', color: '#69a7ff' },
  bass_presence: { label: 'Bass Presence', short: 'BASS', color: '#ef795d' },
  percussive_activity: { label: 'Percussive Activity', short: 'PERC', color: '#c395ff' },
  pulse_clarity: { label: 'Pulse Clarity', short: 'PULSE', color: '#65d6ad' },
  drive: { label: 'Drive', short: 'DRIVE', color: '#e7b46b' },
  density_proxy: { label: 'Density', short: 'DENSITY', color: '#b79a89' },
  brightness: { label: 'Brightness', short: 'BRIGHT', color: '#d4d7dd' },
  rhythmic_regularity: { label: 'Rhythmic Regularity', short: 'REGULAR', color: '#75c6e8' },
  rhythmic_activity: { label: 'Rhythmic Activity', short: 'RHYTHM', color: '#df8fb7' },
  spectral_activity: { label: 'Spectral Activity', short: 'SPECTRAL', color: '#61bec8' },
  baseline_energy_score: { label: 'Baseline Energy V1', short: 'ENERGY V1', color: '#b3b66d' },
  local_energy_curve: { label: 'Local Energy', short: 'LOCAL', color: '#8fc4ff' },
}

function formatTime(seconds: number, decimal = false) {
  if (!Number.isFinite(seconds)) return '00:00'
  const minutes = Math.floor(seconds / 60)
  const secs = seconds - minutes * 60
  return `${String(minutes).padStart(2, '0')}:${secs.toFixed(decimal ? 1 : 0).padStart(decimal ? 4 : 2, '0')}`
}

function plotPosition(time: number, duration: number, geometry: { width: number; left: number; right: number }) {
  const ratio = Math.max(0, Math.min(1, time / duration))
  return `${geometry.left + ratio * Math.max(0, geometry.width - geometry.left - geometry.right)}px`
}

function valueAt(windows: AnalysisWindow[], time: number) {
  let current = windows[0]
  for (const window of windows) {
    if (window.start_time <= time) current = window
    else break
  }
  return current
}

function getMetricScale(windows: AnalysisWindow[], metric: MetricKey, scaleMode: ScaleMode): MetricScale {
  const values = windows.map((window) => window[metric]).filter(Number.isFinite)
  const actualMin = values.length ? Math.min(...values) : 0
  const actualMax = values.length ? Math.max(...values) : 1
  const actualRange = actualMax - actualMin
  const padding = actualRange > 1e-9 ? actualRange * 0.1 : Math.max(Math.abs(actualMin) * 0.05, 0.02)
  const scaleMin = scaleMode === 'fit' ? actualMin - padding : 0
  const scaleMax = scaleMode === 'fit' ? actualMax + padding : 1
  return { actualMin, actualMax, scaleMin, scaleRange: Math.max(scaleMax - scaleMin, 1e-9) }
}

function metricVisualRatio(value: number, scale: MetricScale) {
  return Math.max(0, Math.min(1, (value - scale.scaleMin) / scale.scaleRange))
}

function metricPixelY(value: number, scale: MetricScale) {
  return METRIC_PLOT_BOTTOM - metricVisualRatio(value, scale) * (METRIC_PLOT_BOTTOM - METRIC_PLOT_TOP)
}

function metricValueAtTime(windows: AnalysisWindow[], metric: MetricKey, time: number) {
  if (!windows.length) return 0
  if (time <= windows[0].start_time) return windows[0][metric]
  for (let index = 1; index < windows.length; index += 1) {
    const right = windows[index]
    if (time <= right.start_time) {
      const left = windows[index - 1]
      const span = Math.max(right.start_time - left.start_time, 1e-9)
      const ratio = (time - left.start_time) / span
      return left[metric] + (right[metric] - left[metric]) * ratio
    }
  }
  return windows[windows.length - 1][metric]
}

const WAVEFORM_MODES: Array<{ value: WaveformMode; label: string }> = [
  { value: 'blue', label: 'BLUE' },
  { value: 'rgb', label: 'RGB' },
  { value: 'threeBand', label: '3BAND' },
]

function mixColor(components: number[], palette: number[][], played: boolean) {
  const weighted = components.map((value) => Math.pow(Math.max(0, value), .72))
  const total = Math.max(weighted.reduce((sum, value) => sum + value, 0), 1e-9)
  const brightness = played ? 1 : .58
  const floor = played ? 12 : 7
  const channels = [0, 1, 2].map((channel) => Math.min(255, Math.round(
    floor + brightness * weighted.reduce((sum, value, index) => sum + value * palette[index][channel], 0) / total,
  )))
  return `rgb(${channels.join(',')})`
}

function waveformColor(mode: WaveformMode, bands: number[], played: boolean) {
  if (mode === 'blue') return played ? '#4da8ff' : '#185c9d'
  if (mode === 'rgb') {
    return mixColor(bands, [[255, 28, 25], [35, 235, 72], [35, 92, 255]], played)
  }
  return mixColor(bands, [[32, 112, 255], [245, 145, 36], [242, 245, 250]], played)
}

function createAnalyzerGeneratedRenderer(
  mode: WaveformMode,
  spectralBands: [number, number, number][],
  waveformPeaks: [number, number][],
) {
  return (_channels: Array<Float32Array | number[]>, context: CanvasRenderingContext2D) => {
  const { width, height } = context.canvas
  if (!waveformPeaks.length || !width || !height) return

  const envelope = new Float32Array(width)
  let globalPeak = 0
  for (let x = 0; x < width; x += 1) {
    const start = Math.floor((x / width) * waveformPeaks.length)
    const end = Math.max(start + 1, Math.ceil(((x + 1) / width) * waveformPeaks.length))
    let peak = 0
    for (let index = start; index < Math.min(end, waveformPeaks.length); index += 1) {
      peak = Math.max(peak, Math.abs(waveformPeaks[index][0]), Math.abs(waveformPeaks[index][1]))
    }
    envelope[x] = peak
    globalPeak = Math.max(globalPeak, peak)
  }

  const baseline = height - 1
  const usableHeight = Math.max(1, height - 4)
  const scale = globalPeak > 1e-9 ? usableHeight / globalPeak : 0
  context.beginPath()
  context.moveTo(0, baseline)
  for (let x = 0; x < width; x += 1) context.lineTo(x, baseline - envelope[x] * scale)
  context.lineTo(width, baseline)
  context.closePath()
  context.save()
  context.clip()

  const played = String(context.fillStyle).toLowerCase() === '#d8dde5'
  for (let x = 0; x < width; x += 1) {
    const bandIndex = Math.min(spectralBands.length - 1, Math.floor((x / width) * spectralBands.length))
    const bands = spectralBands[bandIndex] ?? [0, 0, 0]
    context.fillStyle = waveformColor(mode, bands, played)
    context.fillRect(x, 0, 1, height)
  }
  context.restore()
  }
}

function pixelRange(x: number, width: number, entryCount: number) {
  const start = Math.floor((x / width) * entryCount)
  const end = Math.max(start + 1, Math.ceil(((x + 1) / width) * entryCount))
  return [start, Math.min(end, entryCount)] as const
}

function waveformRgb(color: number[], alpha = 1) {
  const channels = color.map((value) => Math.round(value)).join(',')
  return `rgba(${channels},${alpha})`
}

const THREE_BAND_STACK_COLORS = {
  low: [0x20, 0x53, 0xD9],
  mid: [0xF2, 0xAA, 0x3C],
  high: [0xFF, 0xFF, 0xFF],
}

function threeBandPreviewHeights([mid, high, low]: [number, number, number]) {
  const lowHeight = Math.round(low * .49)
  const midHeight = Math.round(low * .49 + mid * .32)
  const highHeight = Math.round(low * .49 + mid * .32 + high * .25)
  return [lowHeight, midHeight, highHeight] as const
}

function drawNaturalPreview(
  context: CanvasRenderingContext2D,
  preview: HTMLCanvasElement,
  config: WaveformRenderConfig,
) {
  const { width, height } = context.canvas
  const deviceScale = height / config.height
  const baseline = Math.min(height - 1, Math.round(config.baseline * deviceScale))
  context.imageSmoothingEnabled = false
  context.drawImage(preview, 0, 0, width, Math.max(1, baseline))
}

function renderBluePreview(
  reference: RekordboxWaveformReference,
  config: WaveformRenderConfig,
  playedProgress = 0,
) {
  return (_channels: Array<Float32Array | number[]>, context: CanvasRenderingContext2D) => {
    const { width, height } = context.canvas
    if (!width || !height) return
    const preview = document.createElement('canvas')
    preview.width = reference.rgb_preview_entry_count
    preview.height = 128
    const previewContext = preview.getContext('2d')
    if (!previewContext) return
    const pwv4BlueChannel = (value: number) => Math.round(Math.min(127, Math.max(0, value)) * 255 / 127)
    reference.rgb_preview.forEach((entry, segment) => {
      const d2 = entry[2] & 0x7F
      const d3 = entry[3] & 0x7F
      const d4 = entry[4] & 0x7F
      const d5 = entry[5] & 0x7F
      const backHeight = Math.max(d2, d3, d4)
      const frontHeight = d5
      const backColor = [95 - d2, 95 - d2 * .5, 95 - d2 * .25].map(pwv4BlueChannel)
      const frontColor = [95 - d2 + 32, 95 - d2 * .5 + 32, 95 - d2 * .25 + 32].map(pwv4BlueChannel)
      const alpha = segment / Math.max(1, reference.rgb_preview_entry_count - 1) <= playedProgress
        ? PLAYED_WAVEFORM_ALPHA : 1
      previewContext.fillStyle = waveformRgb(backColor, alpha)
      previewContext.fillRect(segment, 128 - backHeight, 1, backHeight)
      previewContext.fillStyle = waveformRgb(frontColor, alpha)
      previewContext.fillRect(segment, 128 - frontHeight, 1, frontHeight)
    })
    drawNaturalPreview(context, preview, config)
  }
}

function renderRgbPreview(
  reference: RekordboxWaveformReference,
  config: WaveformRenderConfig,
  playedProgress = 0,
) {
  return (_channels: Array<Float32Array | number[]>, context: CanvasRenderingContext2D) => {
    const { width, height } = context.canvas
    if (!width || !height) return
    const deviceScale = height / config.height
    const baseline = Math.min(height - 1, Math.round(config.baseline * deviceScale))
    const usableHeight = Math.max(1, baseline)
    const playedUntilX = Math.max(0, Math.min(width, playedProgress * width))
    const rgbMaxHeight = Math.max(1, ...reference.rgb_preview.map((entry) => Math.max(entry[3], entry[4], entry[5])))
    for (let x = 0; x < width; x += 1) {
      const alpha = x <= playedUntilX ? PLAYED_WAVEFORM_ALPHA : 1
      const [start, end] = pixelRange(x, width, reference.rgb_preview_entry_count)
      let selected = reference.rgb_preview[start]
      for (let index = start + 1; index < end; index += 1) {
        const entry = reference.rgb_preview[index]
        if (Math.max(entry[3], entry[4], entry[5]) > Math.max(selected[3], selected[4], selected[5])) selected = entry
      }
      const backHeight = Math.max(selected[3], selected[4], selected[5])
      const frontHeight = selected[5]
      if (backHeight > 0) {
        const backColor = selected.slice(3, 6).map((value) => Math.floor(value * 191 / backHeight))
        const frontColor = selected.slice(3, 6).map((value) => Math.floor(value * 255 / backHeight))
        const backPixels = Math.round((backHeight / rgbMaxHeight) * usableHeight)
        const frontPixels = Math.round((frontHeight / rgbMaxHeight) * usableHeight)
        context.fillStyle = waveformRgb(backColor, alpha)
        context.fillRect(x, baseline - backPixels, 1, backPixels)
        context.fillStyle = waveformRgb(frontColor, alpha)
        context.fillRect(x, baseline - frontPixels, 1, frontPixels)
      }
    }
  }
}

function renderThreeBandPreview(
  reference: RekordboxWaveformReference,
  config: WaveformRenderConfig,
  playedProgress = 0,
) {
  return (_channels: Array<Float32Array | number[]>, context: CanvasRenderingContext2D) => {
    const { width, height } = context.canvas
    if (!width || !height) return
    const heights = reference.three_band_preview.map(threeBandPreviewHeights)
    const maxHeight = Math.max(1, ...heights.flat())
    const preview = document.createElement('canvas')
    preview.width = reference.three_band_preview_entry_count
    preview.height = maxHeight
    const previewContext = preview.getContext('2d')
    if (!previewContext) return
    heights.forEach((segmentHeights, segment) => {
      const alpha = segment / Math.max(1, reference.three_band_preview_entry_count - 1) <= playedProgress
        ? PLAYED_WAVEFORM_ALPHA : 1
      for (const [segmentHeight, color] of [
        [segmentHeights[2], THREE_BAND_STACK_COLORS.high],
        [segmentHeights[1], THREE_BAND_STACK_COLORS.mid],
        [segmentHeights[0], THREE_BAND_STACK_COLORS.low],
      ] as const) {
        if (segmentHeight > 0) {
          // PWV6 preview heights overlap. Clear the area replaced by this layer so
          // translucent played layers retain their own hue instead of blending together.
          previewContext.clearRect(segment, maxHeight - segmentHeight, 1, segmentHeight)
          previewContext.fillStyle = `rgb(${color.join(',')})`
          previewContext.globalAlpha = alpha
          previewContext.fillRect(segment, maxHeight - segmentHeight, 1, segmentHeight)
          previewContext.globalAlpha = 1
        }
      }
    })
    drawNaturalPreview(context, preview, config)
  }
}

function createRekordboxReferenceRenderer(
  mode: WaveformMode,
  reference: RekordboxWaveformReference,
  config: WaveformRenderConfig,
  playedProgress = 0,
) {
  if (mode === 'blue') return renderBluePreview(reference, config, playedProgress)
  if (mode === 'rgb') return renderRgbPreview(reference, config, playedProgress)
  return renderThreeBandPreview(reference, config, playedProgress)
}

function createWaveformRenderer(
  source: WaveformSource,
  mode: WaveformMode,
  data: AnalysisData,
  reference: RekordboxWaveformReference,
  config: WaveformRenderConfig,
  playedProgress = 0,
) {
  return source === 'rekordboxReference'
    ? createRekordboxReferenceRenderer(mode, reference, config, playedProgress)
    : createAnalyzerGeneratedRenderer(mode, data.analysis.waveform.spectral_bands, data.analysis.waveform_peaks)
}

function MetricTrack({ metric, windows, duration, current, scaleMode, hoverTime }: {
  metric: MetricKey; windows: AnalysisWindow[]; duration: number; current: number; scaleMode: ScaleMode; hoverTime: number | null
}) {
  const definition = METRICS[metric]
  const scale = getMetricScale(windows, metric, scaleMode)
  const points = windows.map((window) => {
    const x = (window.start_time / duration) * 1000
    const y = metricPixelY(window[metric], scale)
    return `${x.toFixed(2)},${y.toFixed(2)}`
  })
  if (windows.length) points.push(`1000,${metricPixelY(windows[windows.length - 1][metric], scale).toFixed(2)}`)

  return (
    <div className="metric-focus" style={{ '--metric-color': definition.color } as React.CSSProperties}>
      <div className="metric-focus-summary">
        <div><b>{definition.label.toUpperCase()}</b>{scaleMode === 'fit' && <small>Range {scale.actualMin.toFixed(2)}–{scale.actualMax.toFixed(2)}</small>}</div>
        <strong>{current.toFixed(2)}</strong>
      </div>
      <div className="metric-chart">
        <div className="metric-chart-inner">
          <svg className="metric-curve" viewBox={`0 0 1000 ${METRIC_VIEW_HEIGHT}`} preserveAspectRatio="none" aria-label={definition.label}>
            <line x1="0" y1={METRIC_PLOT_BOTTOM} x2="1000" y2={METRIC_PLOT_BOTTOM} className="metric-baseline" />
            <polyline points={points.join(' ')} fill="none" vectorEffect="non-scaling-stroke" />
          </svg>
          {hoverTime !== null && (
            <div className={`hover-tooltip ${(hoverTime / duration) > .76 ? 'align-right' : ''}`} style={{ left: `${(hoverTime / duration) * 100}%` }}>
              <strong>{formatTime(hoverTime, true)}</strong>
              <span><i style={{ background: definition.color }} />{definition.short}<b>{metricValueAtTime(windows, metric, hoverTime).toFixed(2)}</b></span>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function App() {
  const waveformRef = useRef<HTMLDivElement>(null)
  const surfaceRef = useRef<HTMLDivElement>(null)
  const waveRef = useRef<WaveSurfer | null>(null)
  const [data, setData] = useState<AnalysisData | null>(null)
  const [waveformReference, setWaveformReference] = useState<RekordboxWaveformReference | null>(null)
  const [error, setError] = useState('')
  const [ready, setReady] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [hoverTime, setHoverTime] = useState<number | null>(null)
  const [moreOpen, setMoreOpen] = useState(false)
  const [selectedMetric, setSelectedMetric] = useState<MetricKey>('local_energy_curve')
  const [scaleMode, setScaleMode] = useState<ScaleMode>('absolute')
  const [waveformMode, setWaveformMode] = useState<WaveformMode>(() => {
    const stored = localStorage.getItem('progressive-analyzer:waveform-mode')
    return stored === 'rgb' || stored === 'threeBand' ? stored : 'blue'
  })
  const waveformModeRef = useRef(waveformMode)
  const [plotGeometry, setPlotGeometry] = useState({ width: 0, left: 102, right: 74 })
  const [cues, setCues] = useState<EnergyCue[]>([])
  const [cuesLoaded, setCuesLoaded] = useState(false)
  const [hoveredCueId, setHoveredCueId] = useState<string | null>(null)
  const [selectedCueId, setSelectedCueId] = useState<string | null>(null)
  const waveformRenderConfig = rekordboxReferenceRenderConfig

  useEffect(() => {
    Promise.all([
      fetch('/data/track_analysis.json'),
      fetch('/data/rekordbox_waveforms.json'),
    ])
      .then(async ([analysisResponse, waveformResponse]) => {
        if (!analysisResponse.ok) throw new Error('Analysis data could not be loaded.')
        if (!waveformResponse.ok) throw new Error('Rekordbox waveform reference could not be loaded.')
        const analysis: AnalysisData = await analysisResponse.json()
        const reference: RekordboxWaveformReference = await waveformResponse.json()
        if (reference.schema_version !== 2 || reference.waveform_source !== 'rekordboxReference' || reference.detail_entry_count !== 60000 || reference.detail_samples_per_second !== 150) {
          throw new Error('Rekordbox waveform reference metadata is invalid.')
        }
        if (reference.blue_preview_entry_count !== 400 || reference.blue_preview_samples_per_second !== 1 || reference.rgb_preview_entry_count !== 1200 || reference.rgb_preview_samples_per_second !== 3 || reference.three_band_preview_entry_count !== 1200 || reference.three_band_preview_samples_per_second !== 3) {
          throw new Error('Rekordbox preview waveform metadata is invalid.')
        }
        if (reference.blue_preview.length !== reference.blue_preview_entry_count || reference.rgb_preview.length !== reference.rgb_preview_entry_count || reference.three_band_preview.length !== reference.three_band_preview_entry_count || reference.blue_detail.length !== reference.detail_entry_count || reference.rgb_detail.length !== reference.detail_entry_count || reference.three_band_detail.length !== reference.detail_entry_count) {
          throw new Error('Rekordbox waveform reference is incomplete.')
        }
        if (Math.abs(reference.duration - analysis.track.duration) > 0.01) {
          throw new Error('Rekordbox waveform reference does not match the track duration.')
        }
        setData(analysis)
        setWaveformReference(reference)
      })
      .catch((reason: Error) => setError(reason.message))
  }, [])

  useEffect(() => {
    if (!data || !waveformReference || !waveformRef.current) return
    const wave = WaveSurfer.create({
      container: waveformRef.current,
      url: data.track.audio_url,
      height: waveformRenderConfig.height,
      width: waveformRenderConfig.width === 'container' ? undefined : waveformRenderConfig.width,
      waveColor: '#515760',
      cursorColor: '#f5f7fa',
      cursorWidth: 1,
      normalize: true,
      renderFunction: createWaveformRenderer(WAVEFORM_SOURCE, waveformMode, data, waveformReference, waveformRenderConfig),
      interact: true,
    })
    waveRef.current = wave
    wave.on('ready', () => setReady(true))
    wave.on('play', () => setPlaying(true))
    wave.on('pause', () => setPlaying(false))
    wave.on('finish', () => setPlaying(false))
    wave.on('timeupdate', (time) => {
      setCurrentTime(time)
      const host = waveformRef.current?.firstElementChild as HTMLElement | null
      const canvases = host?.shadowRoot?.querySelector('[part="canvases"]')?.querySelectorAll('canvas') ?? []
      const renderer = createRekordboxReferenceRenderer(
        waveformModeRef.current,
        waveformReference,
        waveformRenderConfig,
        time / data.track.duration,
      )
      canvases.forEach((canvas) => {
        if (!(canvas instanceof HTMLCanvasElement)) return
        const context = canvas.getContext('2d')
        if (!context) return
        context.clearRect(0, 0, canvas.width, canvas.height)
        renderer([], context)
      })
    })
    wave.on('redrawcomplete', () => {
      const host = waveformRef.current?.firstElementChild as HTMLElement | null
      const canvas = host?.shadowRoot?.querySelector('[part="canvases"] canvas') as HTMLCanvasElement | null
      if (!canvas) return
      const cssWidth = canvas.getBoundingClientRect().width
      const cssHeight = canvas.getBoundingClientRect().height
      console.info('Rekordbox overview render geometry', {
        cssWidth,
        cssHeight,
        physicalWidth: canvas.width,
        physicalHeight: canvas.height,
        dpr: cssWidth ? canvas.width / cssWidth : 1,
        sourceColumns: 1200,
        sourceColumnsPerCssPixel: cssWidth ? 1200 / cssWidth : 0,
      })
    })
    return () => { wave.destroy(); waveRef.current = null }
  }, [data, waveformReference])

  useEffect(() => {
    waveformModeRef.current = waveformMode
    localStorage.setItem('progressive-analyzer:waveform-mode', waveformMode)
    waveRef.current?.setOptions({
      height: waveformRenderConfig.height,
      width: waveformRenderConfig.width === 'container' ? undefined : waveformRenderConfig.width,
      renderFunction: data && waveformReference
        ? createWaveformRenderer(WAVEFORM_SOURCE, waveformMode, data, waveformReference, waveformRenderConfig, currentTime / data.track.duration)
        : undefined,
    })
  }, [waveformMode, data, waveformReference])

  useEffect(() => {
    if (!surfaceRef.current) return
    const surface = surfaceRef.current
    const update = () => {
      const styles = getComputedStyle(surface)
      setPlotGeometry({
        width: surface.getBoundingClientRect().width,
        left: Number.parseFloat(styles.getPropertyValue('--plot-left')) || 0,
        right: Number.parseFloat(styles.getPropertyValue('--plot-right')) || 0,
      })
    }
    update()
    const observer = new ResizeObserver(update)
    observer.observe(surface)
    return () => observer.disconnect()
  }, [data])

  useEffect(() => {
    if (!data) return
    const storageKey = `progressive-analyzer:energy-cues:${data.track.name}`
    try {
      const stored = localStorage.getItem(storageKey)
      setCues(stored ? JSON.parse(stored) : [])
    } catch {
      setCues([])
    }
    setCuesLoaded(true)
  }, [data])

  useEffect(() => {
    if (!data || !cuesLoaded) return
    localStorage.setItem(`progressive-analyzer:energy-cues:${data.track.name}`, JSON.stringify(cues))
  }, [cues, cuesLoaded, data])

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setSelectedCueId(null)
    }
    const handlePointerDown = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !event.target.closest('.energy-cue')) setSelectedCueId(null)
    }
    window.addEventListener('keydown', handleKeyDown)
    document.addEventListener('pointerdown', handlePointerDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      document.removeEventListener('pointerdown', handlePointerDown)
    }
  }, [])

  const currentWindow = data ? valueAt(data.analysis.windows, currentTime) : null

  function updateHover(clientX: number) {
    if (!data || !surfaceRef.current) return
    const bounds = surfaceRef.current.getBoundingClientRect()
    const styles = getComputedStyle(surfaceRef.current)
    const plotLeft = Number.parseFloat(styles.getPropertyValue('--plot-left')) || 0
    const plotRight = Number.parseFloat(styles.getPropertyValue('--plot-right')) || 0
    const ratio = Math.max(0, Math.min(1, (clientX - bounds.left - plotLeft) / (bounds.width - plotLeft - plotRight)))
    setHoverTime(ratio * data.track.duration)
  }

  function selectMetric(metric: MetricKey) {
    setSelectedMetric(metric)
    setMoreOpen(false)
  }

  function addCue() {
    if (!data || !currentWindow) return
    const timestamp = Math.max(0, Math.min(data.track.duration, currentTime))
    const cue: EnergyCue = {
      id: crypto.randomUUID(),
      timestamp,
      local_energy_curve: currentWindow.local_energy_curve,
      bass_presence: currentWindow.bass_presence,
      drive: currentWindow.drive,
      percussive_activity: currentWindow.percussive_activity,
      pulse_clarity: currentWindow.pulse_clarity,
    }
    setCues((current) => [...current.filter((item) => Math.abs(item.timestamp - timestamp) > 0.1), cue].sort((a, b) => a.timestamp - b.timestamp))
    setSelectedCueId(cue.id)
  }

  function removeCue(id: string) {
    setCues((current) => current.filter((cue) => cue.id !== id))
    setSelectedCueId((current) => current === id ? null : current)
    setHoveredCueId((current) => current === id ? null : current)
  }

  if (error) return <main className="state-page"><p>{error}</p><small>Run the Python analyzer to regenerate the frontend export.</small></main>
  if (!data || !waveformReference) return <main className="state-page"><div className="loading-line" /><p>Loading analysis</p></main>

  const markerCount = Math.floor(data.track.duration / data.analysis.window_seconds)
  const markers = Array.from({ length: markerCount }, (_, index) => (index + 1) * data.analysis.window_seconds)
  const playheadLeft = plotPosition(currentTime, data.track.duration, plotGeometry)
  const hoverLeft = hoverTime === null ? undefined : plotPosition(hoverTime, data.track.duration, plotGeometry)

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark" />Progressive Analyzer</div>
        <div className="top-meta"><span>ANALYSIS 01</span><span className="status-dot" />READY</div>
      </header>

      <section className="workspace">
        <div className="track-heading">
          <div><p className="eyebrow">CURRENT TRACK</p><h1>{data.track.name}</h1></div>
          <div className="track-meta">
            <span><small>BPM</small>{data.track.bpm.toFixed(2)}</span>
            <i />
            <span><small>DURATION</small>{formatTime(data.track.duration)}</span>
          </div>
        </div>

        <div
          className="analysis-surface"
          ref={surfaceRef}
          style={{ '--wave-height': `${waveformRenderConfig.height + WAVEFORM_VERTICAL_PADDING_PX}px` } as React.CSSProperties}
          onPointerMove={(event) => updateHover(event.clientX)}
          onPointerLeave={() => setHoverTime(null)}
        >
          <div className="musical-markers" aria-hidden="true">
            {markers.map((time) => <i key={time} style={{ left: plotPosition(time, data.track.duration, plotGeometry) }} />)}
          </div>
          <div className="energy-cues-layer">
            {cues.map((cue) => {
              const isSelected = selectedCueId === cue.id
              const showPanel = isSelected || (selectedCueId === null && hoveredCueId === cue.id)
              const alignRight = cue.timestamp / data.track.duration >= 0.5
              const metricValue = metricValueAtTime(data.analysis.windows, selectedMetric, cue.timestamp)
              const metricScale = getMetricScale(data.analysis.windows, selectedMetric, scaleMode)
              const metricY = metricPixelY(metricValue, metricScale)
              return (
                <div
                  className={`energy-cue ${isSelected ? 'selected' : ''}`}
                  key={cue.id}
                  style={{ left: plotPosition(cue.timestamp, data.track.duration, plotGeometry), '--cue-y': `${metricY}px` } as React.CSSProperties}
                  onPointerEnter={() => setHoveredCueId(cue.id)}
                  onPointerLeave={() => setHoveredCueId(null)}
                >
                  <span className="cue-line" />
                  <button className="cue-value-marker" onClick={() => setSelectedCueId(cue.id)} aria-label={`Select energy cue at ${formatTime(cue.timestamp, true)}`}>
                    <span>{metricValue.toFixed(2)}</span><i />
                  </button>
                  {showPanel && (
                    <div className={`cue-details ${alignRight ? 'align-right' : ''}`}>
                      <div className="cue-details-header"><strong>{formatTime(cue.timestamp, true)}</strong><button onClick={() => removeCue(cue.id)} aria-label="Delete cue"><Trash2 size={13} /></button></div>
                      <span>LOCAL ENERGY <b>{cue.local_energy_curve.toFixed(2)}</b></span>
                      <span>BASS <b>{cue.bass_presence.toFixed(2)}</b></span>
                      <span>DRIVE <b>{cue.drive.toFixed(2)}</b></span>
                      <span>PERCUSSION <b>{cue.percussive_activity.toFixed(2)}</b></span>
                      <span>PULSE <b>{cue.pulse_clarity.toFixed(2)}</b></span>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
          <div className="shared-playhead" style={{ left: playheadLeft }} />
          {hoverTime !== null && <div className="hover-line" style={{ left: hoverLeft }} />}

          <div className="wave-region">
            <div className="waveform-mode-selector" aria-label="Waveform color">
              <span>REKORDBOX REFERENCE</span>
              {WAVEFORM_MODES.map((mode) => (
                <button
                  key={mode.value}
                  className={waveformMode === mode.value ? 'active' : ''}
                  onClick={() => setWaveformMode(mode.value)}
                  aria-pressed={waveformMode === mode.value}
                >{mode.label}</button>
              ))}
            </div>
            <div ref={waveformRef} className={`waveform ${ready ? 'is-ready' : ''}`} />
            {!ready && <span className="wave-loading">Decoding waveform…</span>}
          </div>

          <div className="transport">
            <button className="play-button" onClick={() => waveRef.current?.playPause()} disabled={!ready} aria-label={playing ? 'Pause' : 'Play'}>
              {playing ? <Pause size={17} fill="currentColor" /> : <Play size={17} fill="currentColor" />}
              <span>{playing ? 'Pause' : 'Play'}</span>
            </button>
            <div className="time-display"><strong>{formatTime(currentTime)}</strong><span>/</span>{formatTime(data.track.duration)}</div>
            <button className="add-cue-button" onClick={addCue} disabled={!ready}><BookmarkPlus size={14} /> Add Cue</button>
            <div className="transport-rule" />
            <span className="window-label">8 BAR WINDOWS</span>
          </div>

          <div className="metrics-header">
            <nav className="metric-tabs" aria-label="Analysis metric">
              {PRIMARY.map((metric) => (
                <button key={metric} className={selectedMetric === metric ? 'active' : ''} onClick={() => selectMetric(metric)}>{METRICS[metric].label}</button>
              ))}
              <div className="more-control">
                <button className={SECONDARY.includes(selectedMetric) ? 'active' : ''} onClick={() => setMoreOpen((open) => !open)} aria-expanded={moreOpen}>
                  {SECONDARY.includes(selectedMetric) ? METRICS[selectedMetric].label : 'More'} <ChevronDown size={13} className={moreOpen ? 'rotated' : ''} />
                </button>
                {moreOpen && (
                  <div className="metrics-menu">
                    <p>MORE METRICS</p>
                    {SECONDARY.map((metric) => (
                      <button key={metric} className={selectedMetric === metric ? 'selected' : ''} onClick={() => selectMetric(metric)}>{METRICS[metric].label}</button>
                    ))}
                  </div>
                )}
              </div>
            </nav>
            <div className="metrics-actions">
              <div className="scale-toggle" aria-label="Metric vertical scale">
                <button className={scaleMode === 'absolute' ? 'active' : ''} onClick={() => setScaleMode('absolute')} aria-pressed={scaleMode === 'absolute'}>Absolute</button>
                <button className={scaleMode === 'fit' ? 'active' : ''} onClick={() => setScaleMode('fit')} aria-pressed={scaleMode === 'fit'}>Fit</button>
              </div>
            </div>
          </div>

          <MetricTrack key={selectedMetric} metric={selectedMetric} windows={data.analysis.windows} duration={data.track.duration} current={currentWindow?.[selectedMetric] ?? 0} scaleMode={scaleMode} hoverTime={hoverTime} />
        </div>
      </section>
    </main>
  )
}

export default App
