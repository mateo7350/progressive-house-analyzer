// Loader for real Rekordbox ANLZ waveform data, exported read-only by
// scripts/export_rekordbox_waveform_for_trainer_v1.py into
// frontend/public/rekordbox-data/<track_id>.json.
//
// Every array here is real, decoded Rekordbox data (PWV3/PWV4/PWV5/PWV6/PWV7
// via pyrekordbox) - nothing synthetic, no jitter, no invented samples.
// PWV5's three color channels are kept as raw r/g/b (NOT reassigned to
// high/mid/low). 3-band (low/mid/high) comes only from PWV6 (preview) and
// PWV7 (detail), never from PWV5.

export interface RealTrackWaveform {
  trackId: string
  meta: {
    title: string
    artist: string
    bpm: number
    key: string
    durationSeconds: number
  }
  provenance: {
    folderPath: string
    contentId: string
    analysisDataPath: string
    anlzExtFile: string
  }
  rgbDetail: {
    resolutionHz: number
    n: number
    height: Float64Array // 0..1, real (PWV5)
    colorRaw: Int32Array // interleaved r,g,b per column, 0..14 raw (PWV5)
  }
  blueDetail: {
    resolutionHz: number
    n: number
    heightRaw: Float64Array // 0..31, real (PWV3)
    brightnessRaw: Float64Array // 0..7, real (PWV3)
  }
  overviewPreview: {
    n: number
    frontHeightRaw: Float64Array // 0..31-ish scale, real (PWV4)
    backHeightRaw: Float64Array
    frontColorRaw: Int32Array // interleaved r,g,b per bucket, real (PWV4)
  }
  threeBandDetail: {
    resolutionHz: number
    n: number
    low: Float64Array // 0..255 raw, real (PWV7)
    mid: Float64Array
    high: Float64Array
  }
  threeBandPreview: {
    n: number
    low: Float64Array // 0..255 raw, real (PWV6), 1200 fixed buckets
    mid: Float64Array
    high: Float64Array
  }
}

const cache = new Map<string, Promise<RealTrackWaveform | null>>()

export const REAL_DATA_TRACK_IDS = new Set(['running_in_circles', 'escape_velocity'])

async function fetchOnce(trackId: string): Promise<RealTrackWaveform | null> {
  try {
    const res = await fetch(`/rekordbox-data/${trackId}.json`)
    if (!res.ok) return null
    const raw = await res.json()

    const colorFlat = new Int32Array(raw.waveform_rgb_detail.n * 3)
    for (let i = 0; i < raw.waveform_rgb_detail.n; i += 1) {
      colorFlat[i * 3] = raw.waveform_rgb_detail.color_raw[i][0]
      colorFlat[i * 3 + 1] = raw.waveform_rgb_detail.color_raw[i][1]
      colorFlat[i * 3 + 2] = raw.waveform_rgb_detail.color_raw[i][2]
    }

    const result: RealTrackWaveform = {
      trackId,
      meta: {
        title: raw.meta.title,
        artist: raw.meta.artist,
        bpm: raw.meta.bpm,
        key: raw.meta.key,
        durationSeconds: raw.meta.duration_seconds,
      },
      provenance: {
        folderPath: raw.provenance.folder_path,
        contentId: raw.provenance.content_id,
        analysisDataPath: raw.provenance.analysis_data_path,
        anlzExtFile: raw.provenance.anlz_ext_file,
      },
      rgbDetail: {
        resolutionHz: raw.waveform_rgb_detail.resolution_hz,
        n: raw.waveform_rgb_detail.n,
        height: Float64Array.from(raw.waveform_rgb_detail.height),
        colorRaw: colorFlat,
      },
      blueDetail: {
        resolutionHz: raw.waveform_blue_detail.resolution_hz,
        n: raw.waveform_blue_detail.n,
        heightRaw: Float64Array.from(raw.waveform_blue_detail.height_raw),
        brightnessRaw: Float64Array.from(raw.waveform_blue_detail.brightness_raw),
      },
      overviewPreview: {
        n: raw.overview_preview.n,
        frontHeightRaw: Float64Array.from(raw.overview_preview.front_height_raw),
        backHeightRaw: Float64Array.from(raw.overview_preview.back_height_raw),
        frontColorRaw: (() => {
          const n = raw.overview_preview.n
          const flat = new Int32Array(n * 3)
          for (let i = 0; i < n; i += 1) {
            flat[i * 3] = raw.overview_preview.front_color_raw[i][0]
            flat[i * 3 + 1] = raw.overview_preview.front_color_raw[i][1]
            flat[i * 3 + 2] = raw.overview_preview.front_color_raw[i][2]
          }
          return flat
        })(),
      },
      threeBandDetail: {
        resolutionHz: raw.waveform_3band_detail.resolution_hz,
        n: raw.waveform_3band_detail.n,
        low: Float64Array.from(raw.waveform_3band_detail.low),
        mid: Float64Array.from(raw.waveform_3band_detail.mid),
        high: Float64Array.from(raw.waveform_3band_detail.high),
      },
      threeBandPreview: {
        n: raw.overview_3band_preview.n,
        low: Float64Array.from(raw.overview_3band_preview.low),
        mid: Float64Array.from(raw.overview_3band_preview.mid),
        high: Float64Array.from(raw.overview_3band_preview.high),
      },
    }
    return result
  } catch {
    return null
  }
}

// NOTE: no longer gated on REAL_DATA_TRACK_IDS (that Set predates the Track
// Registry and only ever listed the 2 legacy POC tracks) - any track_id
// with a real frontend/public/rekordbox-data/<id>.json export now loads
// correctly. fetchOnce()'s own res.ok check already returns null for any
// track without one, so the extra gate only ever blocked legitimate new
// tracks, never added safety.
export function loadRealTrackWaveform(trackId: string): Promise<RealTrackWaveform | null> {
  if (!cache.has(trackId)) cache.set(trackId, fetchOnce(trackId))
  return cache.get(trackId)!
}
