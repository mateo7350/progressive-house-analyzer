// Adapts "Para revisar"'s data into the exact shape frontend/src/dj-ui/CDJWaveform.tsx + CDJOverview.tsx already
// know how to draw - RealTrackWaveform's `threeBandDetail`/`threeBandPreview` (PWV7/PWV6-style low/mid/high, each
// 0..255 raw), mode='threeBand', the SAME Rekordbox-style 3-band renderer Mix Trainer's games use, fed by REAL
// ANLZ data (frontend/devserver's /waveform-3band route -> scripts/rekordbox_writers/review_api.py's
// `waveform-3band` command -> scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py's own
// PWV6/PWV7 extraction, reused as-is). Values are copied straight through, unscaled - PWV6/PWV7 are already on
// the same 0..255 raw scale RealTrackWaveform's own type documents for real ANLZ data.
//
// `blueDetail`/`overviewPreview` (PWV3/PWV4-style, mode='blue') are still built from the separate mono ffmpeg
// [min, max] envelope (reviewLogic.WaveformPeaks) when given, kept valid but UNUSED - "Para revisar" only ever
// renders mode='threeBand' now. An earlier attempt approximated low/mid/high themselves from 3 extra ffmpeg
// band-pass decodes of the plain audio; that was reverted (see reviewLogic.ts's ThreeBandWaveform doc) because it
// was never real Rekordbox data - CDJWaveform.tsx/CDJOverview.tsx are NEVER modified, only fed the real thing now.
import type { RealTrackWaveform } from '../data/realWaveformData'
import type { WaveformSource } from '../dj-ui/waveformSource'
import type { ThreeBandWaveform, WaveformPeaks } from './reviewLogic'

/** CDJWaveform/CDJOverview only fall back to `source` when `real` is null - never the case here, since
 * toRealTrackWaveform always returns a populated object. This only satisfies their required prop type. */
export function silentWaveformSource(durationSeconds: number): WaveformSource {
  return { durationSeconds, resolutionPerSecond: 1, sample: () => 0 }
}

const PLACEHOLDER_F64 = new Float64Array(1)
const PLACEHOLDER_I32 = new Int32Array(3)

/**
 * Builds a RealTrackWaveform for one "Para revisar" track. `threeBand` (real ANLZ PWV6/PWV7, or null while still
 * loading / `available: false`) becomes threeBandDetail/threeBandPreview - the ONLY rail this app draws
 * (mode='threeBand'). `waveform` (mono ffmpeg peaks, optional) still fills blueDetail/overviewPreview for
 * completeness/type validity, but nothing currently reads them. rgbDetail is unread by CDJWaveform/CDJOverview in
 * either mode this app uses, so it stays a tiny placeholder.
 */
export function toRealTrackWaveform(entryKey: string, trackName: string, threeBand: ThreeBandWaveform | null, waveform?: WaveformPeaks | null): RealTrackWaveform {
  const mono = waveform ?? null
  const monoN = mono?.peaks.length ?? 0
  const heightRaw = new Float64Array(monoN)
  const brightnessRaw = new Float64Array(monoN)
  const frontHeightRaw = new Float64Array(monoN)
  for (let i = 0; i < monoN; i++) {
    const [mn, mx] = mono?.peaks[i] ?? [0, 0]
    const amp = Math.min(1, Math.max(Math.abs(mn), Math.abs(mx)))
    heightRaw[i] = Math.min(31, amp * 31)
    brightnessRaw[i] = Math.min(7, Math.max(0, mx - mn) * 7)
    frontHeightRaw[i] = Math.min(127, amp * 127)
  }

  const detailAvailable = !!threeBand?.available && threeBand.detail.low.length > 0
  const previewAvailable = !!threeBand?.available && threeBand.preview.low.length > 0
  const durationSeconds = threeBand?.durationSeconds ?? (mono ? mono.durationMs / 1000 : 0)

  return {
    trackId: entryKey,
    meta: { title: trackName, artist: '', bpm: 0, key: '', durationSeconds },
    provenance: { folderPath: '', contentId: entryKey, analysisDataPath: '', anlzExtFile: '' },
    rgbDetail: { resolutionHz: 1, n: 1, height: PLACEHOLDER_F64, colorRaw: PLACEHOLDER_I32 },
    blueDetail: mono
      ? { resolutionHz: mono.peaksPerSecond, n: monoN, heightRaw, brightnessRaw }
      : { resolutionHz: 1, n: 1, heightRaw: PLACEHOLDER_F64, brightnessRaw: PLACEHOLDER_F64 },
    overviewPreview: mono
      ? { n: monoN, frontHeightRaw, backHeightRaw: PLACEHOLDER_F64, frontColorRaw: new Int32Array(Math.max(3, monoN * 3)) }
      : { n: 1, frontHeightRaw: PLACEHOLDER_F64, backHeightRaw: PLACEHOLDER_F64, frontColorRaw: PLACEHOLDER_I32 },
    // Real PWV7 (detail, ~150 Hz) and PWV6 (preview, 1200 fixed buckets) - copied as-is, already 0..255 raw.
    // CDJOverview resamples threeBandPreview onto the canvas width itself (its own `bucket = floor((x/w)*n)`),
    // so no separate downsampling pass is needed here even though detail/preview have different resolutions.
    threeBandDetail: detailAvailable
      ? { resolutionHz: threeBand!.resolutionHz, n: threeBand!.detail.low.length, low: Float64Array.from(threeBand!.detail.low), mid: Float64Array.from(threeBand!.detail.mid), high: Float64Array.from(threeBand!.detail.high) }
      : { resolutionHz: 1, n: 1, low: PLACEHOLDER_F64, mid: PLACEHOLDER_F64, high: PLACEHOLDER_F64 },
    threeBandPreview: previewAvailable
      ? { n: threeBand!.preview.low.length, low: Float64Array.from(threeBand!.preview.low), mid: Float64Array.from(threeBand!.preview.mid), high: Float64Array.from(threeBand!.preview.high) }
      : { n: 1, low: PLACEHOLDER_F64, mid: PLACEHOLDER_F64, high: PLACEHOLDER_F64 },
  }
}
