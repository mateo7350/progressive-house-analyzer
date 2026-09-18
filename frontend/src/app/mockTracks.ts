// Mock Track data for Shell V1 - Library/Prepare views render this, not a
// real registry. No SQLite, no filesystem, no Rekordbox connection. Shapes
// match src/app/types/track.ts so this can be swapped for a real data
// source later without changing any view component's props.
import { emptyAnalysisStatus, type Track } from './types/track'

function computed(daysAgo: number) {
  const d = new Date()
  d.setDate(d.getDate() - daysAgo)
  return { status: 'computed' as const, computedAt: d.toISOString() }
}

export const MOCK_TRACKS: Track[] = [
  {
    identity: {
      id: 'running_in_circles',
      title: 'Running In Circles (Dion Paola Aus Remix)',
      artist: 'Nico Echaniz',
      release: undefined,
      source: 'old_library',
      library: 'old',
      audioPath: 'C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3',
    },
    djMetadata: {
      rating: 4,
      color: 'blue',
      comment: 'Peak-time, great for Mix Trainer demos',
      bpm: { phaComputed: 122.0, rekordboxObserved: 122.0 },
      key: { phaComputed: 'Gm', rekordboxObserved: '6A' },
      durationSeconds: 480,
    },
    analysisStatus: {
      ...emptyAnalysisStatus(),
      beatGrid: computed(20),
      quadratures: computed(20),
      hvr: computed(19),
      waveform: computed(20),
      pssi: computed(20),
      halfQuadratureEnergy: computed(1),
      memoryCues: { status: 'written', proposedAt: computed(18).computedAt, approvedAt: computed(17).computedAt, writtenAt: computed(16).computedAt },
    },
    workflowStatus: 'rekordbox_synced',
  },
  {
    identity: {
      id: 'escape_velocity',
      title: 'Escape Velocity (Ezequiel Arias Remix)',
      artist: 'Rezident',
      source: 'old_library',
      library: 'old',
      audioPath: 'C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3',
    },
    djMetadata: {
      rating: 3,
      color: 'green',
      bpm: { phaComputed: 123.0, rekordboxObserved: 123.0 },
      key: { phaComputed: 'Fm', rekordboxObserved: '4A' },
      durationSeconds: 400,
    },
    analysisStatus: {
      ...emptyAnalysisStatus(),
      beatGrid: computed(20),
      quadratures: computed(20),
      hvr: computed(19),
      waveform: computed(20),
      pssi: computed(20),
      halfQuadratureEnergy: computed(1),
      memoryCues: { status: 'approved', proposedAt: computed(18).computedAt, approvedAt: computed(15).computedAt },
    },
    workflowStatus: 'cues_approved',
  },
  {
    identity: {
      id: 'deep_horizon',
      title: 'Deep Horizon',
      artist: 'Simon Vuarambon',
      release: 'Horizons EP',
      source: 'bandcamp',
      sourceUrl: 'https://simonvuarambon.bandcamp.com/track/deep-horizon',
      library: 'new_official',
      audioPath: undefined,
    },
    djMetadata: {
      rating: undefined,
      color: null,
      comment: 'name-your-price, sounded great on prelisten',
      bpm: {},
      key: {},
      durationSeconds: undefined,
    },
    analysisStatus: emptyAnalysisStatus(),
    workflowStatus: 'downloaded',
  },
  {
    identity: {
      id: 'night_current',
      title: 'Night Current',
      artist: 'Nico Echaniz',
      release: undefined,
      source: 'bandcamp',
      sourceUrl: 'https://example.bandcamp.com/track/night-current',
      library: 'new_official',
    },
    djMetadata: {
      rating: 5,
      color: 'orange',
      comment: undefined,
      bpm: { phaComputed: 124.2 },
      key: { phaComputed: 'Am' },
      durationSeconds: 372,
    },
    analysisStatus: {
      ...emptyAnalysisStatus(),
      beatGrid: computed(2),
      quadratures: computed(2),
      hvr: computed(2),
      memoryCues: { status: 'proposed', proposedAt: computed(1).computedAt },
    },
    workflowStatus: 'cues_ready',
  },
  {
    identity: {
      id: 'slow_tide',
      title: 'Slow Tide',
      artist: 'Dion Paola',
      source: 'bandcamp',
      library: 'new_official',
    },
    djMetadata: { rating: undefined, color: null, bpm: {}, key: {} },
    analysisStatus: emptyAnalysisStatus(),
    workflowStatus: 'discovered',
  },
  {
    identity: {
      id: 'warm_static',
      title: 'Warm Static',
      artist: 'M.O.S. & Michael Simon',
      source: 'manual_import',
      library: 'old',
    },
    djMetadata: { rating: 2, color: 'yellow', comment: undefined, bpm: {}, key: {} },
    analysisStatus: emptyAnalysisStatus(),
    workflowStatus: 'imported',
  },
]
