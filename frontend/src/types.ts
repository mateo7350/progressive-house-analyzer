export type MetricKey =
  | 'energy_v2'
  | 'bass_presence'
  | 'percussive_activity'
  | 'pulse_clarity'
  | 'drive'
  | 'density_proxy'
  | 'brightness'
  | 'rhythmic_regularity'
  | 'rhythmic_activity'
  | 'spectral_activity'
  | 'baseline_energy_score'
  | 'local_energy_curve'

export type AnalysisWindow = Record<MetricKey, number> & {
  start_time: number
  end_time: number
  intensity: number
  energy_v2_movement: number
}

export interface AnalysisData {
  schema_version: number
  track: {
    name: string
    audio_url: string
    sample_rate: number
    duration: number
    bpm: number
    track_energy_score: number | null
  }
  analysis: {
    bars_per_window: number
    window_seconds: number
    windows: AnalysisWindow[]
    waveform_peaks: [number, number][]
    waveform: {
      bands_hz: [number, number, number, number]
      spectral_bands: [number, number, number][]
    }
  }
}

export interface RekordboxWaveformReference {
  schema_version: number
  waveform_source: 'rekordboxReference'
  duration: number
  detail_samples_per_second: number
  detail_entry_count: number
  blue_preview_samples_per_second: number
  blue_preview_entry_count: number
  rgb_preview_samples_per_second: number
  rgb_preview_entry_count: number
  three_band_preview_samples_per_second: number
  three_band_preview_entry_count: number
  source_sha256: Record<string, string>
  blue_preview: [height: number, whiteness: number][]
  blue_detail: [height: number, whiteness: number][]
  rgb_preview: [unknown0: number, luminance: number, lowHalf: number, red: number, green: number, blue: number][]
  rgb_detail: [red: number, green: number, blue: number, height: number][]
  three_band_preview: [mid: number, high: number, low: number][]
  three_band_detail: [mid: number, high: number, low: number][]
}
