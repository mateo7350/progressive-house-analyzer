// PREPARE ingestion for the New Official Library (newOfficialLibraryPath +
// its `.pha.json` sidecars) - the real filesystem source for Bandcamp
// imports, separate from MOCK_TRACKS (which stays as-is for Old Library /
// other Shell V1 placeholders). No SQLite, no persistence beyond the
// filesystem scan itself - re-scans on demand via the proxy's
// /library-scan route (devserver/bandcampProxyPlugin.ts).
//
// NO real analysis runs here - every scanned track gets emptyAnalysisStatus()
// and workflowStatus 'imported' (audio ready, nothing analyzed/proposed/
// approved/written yet), matching the sidecar's own
// `workflowStatus: "READY_FOR_PREPARE"` written at import time.
import { emptyAnalysisStatus, type RekordboxColor, type Track } from '../app/types/track'

export type ScanInvalidReason = 'missing_sidecar' | 'orphaned_sidecar' | 'invalid_json' | 'duplicate_audio_path'

export interface ScanInvalidEntry {
  path: string
  reason: ScanInvalidReason
}

export interface LibraryScanResult {
  configured: boolean
  libraryPath: string | null
  filesFound: number
  tracks: Track[]
  invalid: ScanInvalidEntry[]
}

interface RawSidecar {
  sourceUrl?: string
  title?: string
  artist?: string
  release?: string
  rating?: string
  color?: string
  comment?: string
  acquisition?: string
}

interface RawScannedTrack {
  audioPath: string
  sidecar: RawSidecar
}

// Minimal shape of GET /api/tracks (frontend/devserver/trackRegistryProxyPlugin.ts) -
// only what's needed to join a Registry identity onto a filesystem-scanned
// track by audioPath. This does NOT replace the filesystem scan (still the
// source of "what New Official Library tracks exist on disk today" -
// unchanged, not redesigned); it only attaches `registryTrackId` where a
// Registry entry already exists for that exact audio path. A scanned track
// with no matching Registry entry simply keeps `registryTrackId` undefined
// - that's an expected state (not yet registered), not an error - see
// docs/TRACK_REGISTRY_V1_DESIGN.md section 4.1.
interface RegistryTrackSummary {
  registryTrackId: string
  audioPath: string
}

async function fetchRegistryAudioPathIndex(): Promise<Map<string, string>> {
  const index = new Map<string, string>()
  try {
    const res = await fetch('/api/tracks')
    if (!res.ok) return index
    const body = await res.json()
    const tracks: RegistryTrackSummary[] = Array.isArray(body.tracks) ? body.tracks : []
    for (const t of tracks) index.set(t.audioPath, t.registryTrackId)
  } catch {
    // Registry lookup is additive - if it fails, Prepare still shows the
    // filesystem scan results, just without registryTrackId attached.
  }
  return index
}

const VALID_COLORS = new Set<string>(['pink', 'red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple'])

function parseColor(raw: string | undefined): RekordboxColor {
  return raw && VALID_COLORS.has(raw) ? (raw as RekordboxColor) : null
}

function parseRating(raw: string | undefined): 1 | 2 | 3 | 4 | 5 | undefined {
  const n = raw ? Number(raw) : NaN
  return n >= 1 && n <= 5 ? (n as 1 | 2 | 3 | 4 | 5) : undefined
}

function toTrack(raw: RawScannedTrack, registryIndex: Map<string, string>): Track {
  const s = raw.sidecar
  return {
    identity: {
      id: raw.audioPath, // UI-local key only - see TrackIdentity.id's own doc comment
      title: s.title || '(untitled)',
      artist: s.artist || 'Unknown artist',
      release: s.release || undefined,
      source: 'bandcamp',
      sourceUrl: s.sourceUrl || undefined,
      library: 'new_official',
      audioPath: raw.audioPath,
      acquisition: s.acquisition || undefined,
      registryTrackId: registryIndex.get(raw.audioPath),
    },
    djMetadata: {
      rating: parseRating(s.rating),
      color: parseColor(s.color),
      comment: s.comment || undefined,
      bpm: {},
      key: {},
    },
    // Explicitly NOT running any real analysis this turn - every imported
    // track starts fully unanalyzed, matching AUDIO READY=YES /
    // ANALYSIS=NOT STARTED / MEMORY CUES=NOT STARTED / APPROVAL=NO /
    // REKORDBOX=NOT WRITTEN.
    analysisStatus: emptyAnalysisStatus(),
    // 'imported' is the closest existing WorkflowStatus to the sidecar's
    // own "READY_FOR_PREPARE" - audio ready, nothing analyzed yet (see
    // app/types/track.ts's own comment on this exact meaning).
    workflowStatus: 'imported',
  }
}

export async function scanNewOfficialLibrary(): Promise<LibraryScanResult> {
  const [res, registryIndex] = await Promise.all([fetch('/api/bandcamp-proxy/library-scan'), fetchRegistryAudioPathIndex()])
  if (!res.ok) throw new Error(`library scan failed (${res.status})`)
  const body = await res.json()
  return {
    configured: !!body.configured,
    libraryPath: body.libraryPath ?? null,
    filesFound: body.filesFound ?? 0,
    tracks: Array.isArray(body.tracks) ? (body.tracks as RawScannedTrack[]).map((t) => toTrack(t, registryIndex)) : [],
    invalid: Array.isArray(body.invalid) ? body.invalid : [],
  }
}
