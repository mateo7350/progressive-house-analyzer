// Central frontend Track model - the shape everything in the new app shell
// (Library, Discover, Prepare) is designed against.
//
// This is UI-only for now (Shell V1): no SQLite, no backend, no real
// Rekordbox connection. It exists so mock data and future real data share
// one type, per docs/PRODUCT_ARCHITECTURE_V1.md section 2 (Track data
// model) and section 4 (Data ownership / phaComputed vs rekordboxObserved).

export type TrackLibrary = 'old' | 'new_official'

export type TrackSource = 'old_library' | 'bandcamp' | 'manual_import'

export interface TrackIdentity {
  /** UI-local key only (currently the audio path for New Official Library
   * scan results, or a mock id elsewhere) - NOT a backend/product identity.
   * Do not use this to resolve artifacts or Ground Truth; use
   * `registryTrackId` for that (see docs/TRACK_REGISTRY_V1_DESIGN.md
   * section 4). Kept as-is (not renamed) to avoid a mega-refactor outside
   * the Prepare/Track-Registry flow - R3 scope. */
  id: string
  title: string
  artist: string
  release?: string
  source: TrackSource
  sourceUrl?: string
  library: TrackLibrary
  audioPath?: string
  /** How this track's audio was obtained (e.g. "MANUAL_BANDCAMP_DOWNLOAD")
   * - only populated for tracks that came from a real import sidecar
   * (New Official Library). Optional/free-text on purpose: this mirrors
   * whatever the import wrote, not a fixed enum, so it never needs
   * updating in lockstep with new acquisition paths (Subsonic download,
   * etc.). */
  acquisition?: string
  /** The canonical Track Registry primary key (UUID4,
   * docs/TRACK_REGISTRY_V1_DESIGN.md section 4.1), present only when this
   * track has already been registered (R2/R3: currently only Villa La
   * Angostura). Undefined means "not yet in the Registry" - callers must
   * treat that as a real, expected state (e.g. a freshly-scanned,
   * not-yet-registered New Official Library import), not an error.
   * `analysisTrackId`/`rekordboxContentId` are deliberately NOT stored
   * here - they are resolved server-side, on demand, from
   * `registryTrackId` via `GET /api/tracks/:registryTrackId/prepare`,
   * exactly to avoid the `registryTrackId == analysisTrackId` assumption
   * this field's introduction fixes. */
  registryTrackId?: string
}

export type RekordboxColor = 'pink' | 'red' | 'orange' | 'yellow' | 'green' | 'aqua' | 'blue' | 'purple' | null

/** A value that may come from PHA's own analysis, from Rekordbox, or both -
 * kept as two separate fields on purpose (see PRODUCT_ARCHITECTURE_V1.md
 * §4): PHA's own beat/quadrature math depends on PHA's own detection, not
 * Rekordbox's, so conflating them into one field has historically caused
 * confusion in this project. `rekordboxObserved` is always a read-only
 * mirror; `phaComputed` is what PHA's own pipeline produced. */
export interface DualObservedValue<T> {
  phaComputed?: T
  rekordboxObserved?: T
}

export interface TrackDjMetadata {
  rating?: 1 | 2 | 3 | 4 | 5
  color?: RekordboxColor
  comment?: string
  bpm?: DualObservedValue<number>
  key?: DualObservedValue<string>
  durationSeconds?: number
}

export type ArtifactStatus = 'missing' | 'computed' | 'stale' | 'error'

export interface AnalysisArtifactStatus {
  status: ArtifactStatus
  computedAt?: string // ISO timestamp
}

/** Memory Cues get a finer-grained status than the other artifacts on
 * purpose: PREPARE must be able to show "proposed but not approved" and
 * "approved but not written" as distinct states - analyzing must never
 * imply writing to Rekordbox. */
export type MemoryCueStatus = 'none' | 'proposed' | 'manual_review' | 'approved' | 'written' | 'error'

export interface MemoryCueArtifactStatus {
  status: MemoryCueStatus
  proposedAt?: string
  approvedAt?: string
  writtenAt?: string
}

export interface TrackAnalysisStatus {
  beatGrid: AnalysisArtifactStatus
  quadratures: AnalysisArtifactStatus
  hvr: AnalysisArtifactStatus
  memoryCues: MemoryCueArtifactStatus
  waveform: AnalysisArtifactStatus
  pssi: AnalysisArtifactStatus
  halfQuadratureEnergy: AnalysisArtifactStatus
}

/** Coarse lifecycle stage - drives which section/tab a track shows up in.
 * `discovered`/`classified`/`downloaded` only apply to Discover-originated
 * tracks; Old Library / manually-imported tracks enter at `imported`. Both
 * paths converge at `analyzing`. See PRODUCT_ARCHITECTURE_V1.md §2-3. */
export type WorkflowStatus =
  | 'discovered'
  | 'classified'
  | 'downloaded'
  | 'imported'
  | 'analyzing'
  | 'analyzed'
  | 'cues_ready'
  | 'cues_approved'
  | 'rekordbox_synced'
  | 'error'

export interface Track {
  identity: TrackIdentity
  djMetadata: TrackDjMetadata
  analysisStatus: TrackAnalysisStatus
  workflowStatus: WorkflowStatus
}

export function emptyAnalysisStatus(): TrackAnalysisStatus {
  const missing: AnalysisArtifactStatus = { status: 'missing' }
  return {
    beatGrid: { ...missing },
    quadratures: { ...missing },
    hvr: { ...missing },
    memoryCues: { status: 'none' },
    waveform: { ...missing },
    pssi: { ...missing },
    halfQuadratureEnergy: { ...missing },
  }
}
