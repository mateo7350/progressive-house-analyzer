// Node-side READER for data/track_registry.json (snake_case on disk, the shape
// src/track_registry/schema.py writes). Read-only by design: every write goes
// through registryWriter.ts -> scripts/product/track_registry_cli.py, so the
// registry's rules (validation, the one identity rule, the write lock and
// re-read-before-write) live once, in Python.
//
// Every exported function except readRegistry is a pure function of its inputs,
// testable without a filesystem or an HTTP server.
import { existsSync, readFileSync } from 'node:fs'

export interface RegistryFileSignature {
  size_bytes: number
  mtime_ms: number
}

export interface RegistryEntry {
  registry_track_id: string
  entry_schema_version: number
  source: {
    source_platform: string
    ingest_method: string
    source_url: string | null
    original_audio_path: string | null
  }
  content: { audio_signature: string | null }
  path: {
    current_audio_path: string
    status: string
    last_verified_at: string | null
    file_signature: RegistryFileSignature | null
  }
  metadata: {
    title: string | null
    artist: string | null
    duration_seconds: number | null
    bpm: number | null
    key: string | null
  }
  analysis: {
    status: string
    track_id: string | null
    pipeline_version: string | null
    artifact_dir: string | null
    analyzed_at: string | null
  }
  ground_truth: {
    status: 'NONE' | 'PRESENT'
    path: string | null
    boundary_count: number | null
    last_verified_at: string | null
  }
  rekordbox: {
    imported_status: string
    content_id: string | null
    folder_path_at_verification: string | null
    anlz_available: boolean | null
    waveform_usable: boolean | null
    last_verified_at: string | null
  }
  /** 2026-10-07 (Discover "Fase 1"): the rating/color/target-playlist chosen at import time, and where the track
   * stands in the (future) "Enviar a Rekordbox" flow - distinct from `rekordbox.imported_status` above (that one
   * is about whether the track is confirmed to already exist for real in Rekordbox). Absent on any entry
   * registered before this feature existed; readRegistry() callers should treat a missing section the same as
   * `rekordbox_status: 'imported'`, rating/color/playlist_name all null. */
  discover_classification?: {
    rating: number | null
    color: string | null
    playlist_name: string | null
    rekordbox_status: 'imported' | 'sent_pending_analysis' | 'analyzed'
  }
  timestamps: { registered_at: string; updated_at: string }
  notes: string | null
}

export interface RegistryDocument {
  schemaVersion: number
  tracks: Record<string, RegistryEntry>
}

const EMPTY_DOCUMENT: RegistryDocument = { schemaVersion: 1, tracks: {} }

export function readRegistry(registryPath: string): RegistryDocument {
  if (!existsSync(registryPath)) return { ...EMPTY_DOCUMENT, tracks: {} }
  const raw = readFileSync(registryPath, 'utf-8')
  const parsed = JSON.parse(raw) as RegistryDocument
  if (typeof parsed.schemaVersion !== 'number' || typeof parsed.tracks !== 'object' || parsed.tracks === null) {
    throw new Error(`registry file ${registryPath} does not match the expected shape`)
  }
  return parsed
}

export interface TrackSummary {
  registryTrackId: string
  artist: string | null
  title: string | null
  analysisStatus: string
  groundTruthStatus: 'NONE' | 'PRESENT'
  audioPath: string
  /** 2026-10-07 (Discover "Fase 1" point 4): null for any entry that never went through a Discover import (no
   * discover_classification section at all) - never confused with a real "imported" status. */
  rekordboxStatus: 'imported' | 'sent_pending_analysis' | 'analyzed' | null
  /** 2026-10-07 (Library "sin analizar todavía" fix): rating/color chosen at import time, same null-means-no-
   * classification rule as rekordboxStatus above. Used to show these on a Library row that has no review.entries
   * match yet (so no StatusPill/cues to show instead). */
  rating: number | null
  color: string | null
  /** The playlist chosen at import time ('Folder > Name'); null = none ("Decidir después", or not an import). */
  playlistName: string | null
  /** 2026-10-14 (Secret Love/Joggen bug): true once the track's decision_key (Rekordbox ContentID, else
   * `pha_<analysis track_id>`) is in data/review_decisions/_forgotten.json - i.e. "Olvidar track" already ran for
   * it. Library's "sin analizar todavía" virtual row (libraryUnanalyzedLogic.ts) must exclude these: forgetting a
   * track removes its review.entries row on purpose, and without this flag that row reappearing with no
   * review.entries match looked exactly like "needs analysis", even though the track is deliberately gone. */
  isForgotten: boolean
}

export interface TrainerEligibleTrack {
  registryTrackId: string
  analysisTrackId: string
  artist: string | null
  title: string | null
  bpm: number | null
  durationSeconds: number | null
  rekordboxContentId: string | null
}

// R6: the Trainer eligibility rule, mirrored exactly from
// src/track_registry/api.py's get_game4_eligible_tracks (Python is the
// canonical implementation; this is the Node-side restatement for the
// devserver route, same "shared JSON, separate per-language logic"
// discipline as the rest of this file) - IMPORTED + anlzAvailable + real
// waveform usable + analysis READY. Never persisted; always computed here,
// on read, from the same cached facts the Python side also just reads.
export function getTrainerEligibleTracks(doc: RegistryDocument): TrainerEligibleTrack[] {
  const eligible: TrainerEligibleTrack[] = []
  for (const entry of Object.values(doc.tracks)) {
    if (entry.rekordbox.imported_status !== 'IMPORTED') continue
    if (entry.rekordbox.anlz_available !== true) continue
    if (entry.rekordbox.waveform_usable !== true) continue
    if (entry.analysis.status !== 'READY') continue
    if (!entry.analysis.track_id) continue // no artifact slug to resolve real Trainer loaders by
    eligible.push({
      registryTrackId: entry.registry_track_id,
      analysisTrackId: entry.analysis.track_id,
      artist: entry.metadata.artist,
      title: entry.metadata.title,
      bpm: entry.metadata.bpm,
      durationSeconds: entry.metadata.duration_seconds,
      rekordboxContentId: entry.rekordbox.content_id,
    })
  }
  return eligible
}

export function listTrackSummaries(doc: RegistryDocument, forgottenKeys: ReadonlySet<string> = new Set()): TrackSummary[] {
  return Object.values(doc.tracks).map((entry) => ({
    registryTrackId: entry.registry_track_id,
    artist: entry.metadata.artist,
    title: entry.metadata.title,
    analysisStatus: entry.analysis.status,
    groundTruthStatus: entry.ground_truth.status,
    audioPath: entry.path.current_audio_path,
    rekordboxStatus: entry.discover_classification?.rekordbox_status ?? null,
    rating: entry.discover_classification?.rating ?? null,
    color: entry.discover_classification?.color ?? null,
    playlistName: entry.discover_classification?.playlist_name ?? null,
    isForgotten:
      (entry.rekordbox.content_id !== null && forgottenKeys.has(entry.rekordbox.content_id)) ||
      (entry.analysis.track_id !== null && forgottenKeys.has(`pha_${entry.analysis.track_id}`)),
  }))
}

// Discover Recommendation Memory V1 (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md)
// - the ONLY taste signal is a successful Bandcamp import, which R4 already
// marks unambiguously via source.ingest_method === 'bandcamp_import' (set
// only after the audio file + sidecar are both written - see
// bandcampProxyPlugin.ts's registerOne()). A failed import never creates a
// Registry entry at all, so nothing here needs to distinguish success from
// failure separately - the entry's mere existence with this ingest_method
// already is that fact. Non-Bandcamp entries (manual_add, legacy_scan,
// rekordbox_scan) are deliberately excluded - they are not a Discover
// taste signal.
export interface TasteMemorySourceEntry {
  registryTrackId: string
  sourceUrl: string
  artist: string | null
  title: string | null
  registeredAt: string
}

export function listBandcampImportTasteEntries(doc: RegistryDocument): TasteMemorySourceEntry[] {
  return Object.values(doc.tracks)
    .filter((entry) => entry.source.ingest_method === 'bandcamp_import' && !!entry.source.source_url)
    .map((entry) => ({
      registryTrackId: entry.registry_track_id,
      sourceUrl: entry.source.source_url as string,
      artist: entry.metadata.artist,
      title: entry.metadata.title,
      registeredAt: entry.timestamps.registered_at,
    }))
    .sort((a, b) => a.registeredAt.localeCompare(b.registeredAt))
}

export function getTrack(doc: RegistryDocument, registryTrackId: string): RegistryEntry | null {
  return doc.tracks[registryTrackId] ?? null
}

// The one identity rule, mirrored from src/track_registry/schema.py normalize_audio_path: backslashes -> '/',
// lower-cased (Windows paths are case-insensitive).
export function normalizeAudioPath(path: string): string {
  return path.replace(/\\/g, '/').toLowerCase()
}

export function findByAudioPath(doc: RegistryDocument, audioPath: string): RegistryEntry | null {
  const wanted = normalizeAudioPath(audioPath)
  for (const entry of Object.values(doc.tracks)) {
    if (normalizeAudioPath(entry.path.current_audio_path) === wanted) return entry
  }
  return null
}

export type PrepareResolution =
  | { ready: false; reason: 'not_analyzed'; registryTrackId: string }
  | {
      ready: true
      registryTrackId: string
      analysisTrackId: string
      artifactDir: string | null
      analysisStatus: string
      groundTruth: { status: 'NONE' | 'PRESENT'; path: string | null; boundaryCount: number | null }
      audioPath: string
      sourceUrl: string | null
      title: string | null
      artist: string | null
    }

// Test case 8 ("Registry track without analysisTrackId -> clear not-ready
// response"): a track can be registered (has a registryTrackId) before it
// has ever been analyzed, in which case analysis.track_id is still null -
// there is no artifact directory to resolve anything from yet.
export function resolvePrepareInfo(entry: RegistryEntry): PrepareResolution {
  if (!entry.analysis.track_id) {
    return { ready: false, reason: 'not_analyzed', registryTrackId: entry.registry_track_id }
  }
  return {
    ready: true,
    registryTrackId: entry.registry_track_id,
    analysisTrackId: entry.analysis.track_id,
    artifactDir: entry.analysis.artifact_dir,
    analysisStatus: entry.analysis.status,
    groundTruth: {
      status: entry.ground_truth.status,
      path: entry.ground_truth.path,
      boundaryCount: entry.ground_truth.boundary_count,
    },
    audioPath: entry.path.current_audio_path,
    sourceUrl: entry.source.source_url,
    title: entry.metadata.title,
    artist: entry.metadata.artist,
  }
}
