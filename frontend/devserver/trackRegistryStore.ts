// Minimal Node-side reader/writer for data/track_registry.json - the
// devserver's own half of the shared-JSON-format access layer described in
// docs/TRACK_REGISTRY_V1_DESIGN.md section 14 ("one file format shared by
// both runtimes rather than a Python-side and a Node-side copy [of data] -
// since JSON needs no driver in either language"). This mirrors the shape
// src/track_registry/schema.py writes (snake_case on disk) but does NOT
// reimplement its business logic wholesale - only the operations Prepare
// (R3) and the New Official Library import flow (R4) actually need.
//
// R4 adds the one write this module didn't have before: creating a new
// entry at successful import time (registerImportedTrack, called only from
// bandcampProxyPlugin.ts's /import route - never exposed to the frontend
// directly, per "Registry mutation belongs to backend/product logic") and
// attaching analysis state to an existing entry as it progresses
// (attachAnalysisRun, called only from analysisProxyPlugin.ts). This is
// still the SAME shared JSON file scripts/product/backfill_track_registry_v1.py
// (Python) reads/writes - both runtimes create entries now, at different
// canonical moments (Python: one-time historical backfill for tracks that
// predate the Registry; Node: every future live import), never for the
// same track twice (idempotency is enforced by findBySourceUrl below, the
// same way the Python migration script enforces it by analysisTrackId).
//
// Every exported function below the two fs-touching ones (readRegistry/
// writeRegistry) and the two orchestration functions at the bottom
// (registerImportedTrack/attachAnalysisRun) is a pure function of its
// inputs, so it can be tested without touching a filesystem or an HTTP
// server.
import { existsSync, readFileSync, writeFileSync, renameSync, mkdtempSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { tmpdir } from 'node:os'
import { randomUUID } from 'node:crypto'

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

// Atomic write: temp file in the same directory, then rename over the real
// path (atomic on NTFS/POSIX) - mirrors src/track_registry/storage.py's
// write_raw(). A .bak copy of the previous version is written first if one
// exists, same discipline as the Python side.
export function writeRegistry(registryPath: string, doc: RegistryDocument): void {
  const dir = dirname(registryPath)
  const payload = JSON.stringify(doc, null, 2)

  if (existsSync(registryPath)) {
    const bak = `${registryPath}.bak`
    writeFileSync(bak, readFileSync(registryPath))
  }

  const tmpDir = mkdtempSync(join(tmpdir(), 'track-registry-'))
  const tmpPath = join(tmpDir, 'track_registry.json.tmp')
  writeFileSync(tmpPath, payload, 'utf-8')
  renameSync(tmpPath, registryPath)
  void dir // dir is only used to colocate the .bak file alongside the real one, above
}

export interface TrackSummary {
  registryTrackId: string
  artist: string | null
  title: string | null
  analysisStatus: string
  groundTruthStatus: 'NONE' | 'PRESENT'
  audioPath: string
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

export function listTrackSummaries(doc: RegistryDocument): TrackSummary[] {
  return Object.values(doc.tracks).map((entry) => ({
    registryTrackId: entry.registry_track_id,
    artist: entry.metadata.artist,
    title: entry.metadata.title,
    analysisStatus: entry.analysis.status,
    groundTruthStatus: entry.ground_truth.status,
    audioPath: entry.path.current_audio_path,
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

export function findByAudioPath(doc: RegistryDocument, audioPath: string): RegistryEntry | null {
  for (const entry of Object.values(doc.tracks)) {
    if (entry.path.current_audio_path === audioPath) return entry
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

// The single source of truth for ground truth is always
// data/new_library_analysis/<analysisTrackId>/section_ground_truth.json -
// this function never invents a value, it only re-expresses what the
// caller already determined by checking that file (existence + boundary
// count), exactly the same NONE/PRESENT rule
// docs/TRACK_REGISTRY_V1_DESIGN.md section 8.2 specifies (no PARTIAL/
// COMPLETE judgment).
export function computeGroundTruthRefresh(
  exists: boolean,
  boundaryCount: number | null,
  groundTruthPath: string,
  nowIso: string,
): RegistryEntry['ground_truth'] {
  return {
    status: exists ? 'PRESENT' : 'NONE',
    path: groundTruthPath,
    boundary_count: exists ? boundaryCount : null,
    last_verified_at: nowIso,
  }
}

// ---------------------------------------------------------------------
// R4: register-on-import + attach-analysis-progress
// ---------------------------------------------------------------------

export function findBySourceUrl(doc: RegistryDocument, sourceUrl: string): RegistryEntry | null {
  for (const entry of Object.values(doc.tracks)) {
    if (entry.source.source_url === sourceUrl) return entry
  }
  return null
}

export interface ImportFacts {
  sourcePlatform: string
  ingestMethod: string
  sourceUrl: string
  currentAudioPath: string
  title: string | null
  artist: string | null
}

// Pure: builds a brand-new entry. registryTrackId/nowIso are passed in
// (not generated inside) so this stays testable without touching
// crypto/Date - the impure wrapper below supplies real ones.
export function buildNewEntryForImport(facts: ImportFacts, registryTrackId: string, nowIso: string): RegistryEntry {
  return {
    registry_track_id: registryTrackId,
    entry_schema_version: 1,
    source: {
      source_platform: facts.sourcePlatform,
      ingest_method: facts.ingestMethod,
      source_url: facts.sourceUrl,
      original_audio_path: facts.currentAudioPath,
    },
    content: { audio_signature: null },
    path: {
      current_audio_path: facts.currentAudioPath,
      status: 'OK', // the caller only invokes this once the audio file has already been written to disk
      last_verified_at: nowIso,
      file_signature: null,
    },
    metadata: {
      title: facts.title,
      artist: facts.artist,
      duration_seconds: null,
      bpm: null,
      key: null,
    },
    analysis: { status: 'NOT_ANALYZED', track_id: null, pipeline_version: null, artifact_dir: null, analyzed_at: null },
    ground_truth: { status: 'NONE', path: null, boundary_count: null, last_verified_at: null },
    rekordbox: {
      imported_status: 'NOT_IMPORTED',
      content_id: null,
      folder_path_at_verification: null,
      anlz_available: null,
      waveform_usable: null,
      last_verified_at: null,
    },
    timestamps: { registered_at: nowIso, updated_at: nowIso },
    notes: null,
  }
}

export class ImportRegistrationConflictError extends Error {}

export type ImportRegistrationResult = { entry: RegistryEntry; created: boolean }

// Pure decision logic for "does this sourceUrl already have an entry, and
// if so is reusing it safe, or is this a real conflict." Kept separate
// from buildNewEntryForImport/the fs orchestration so the idempotency rule
// itself - the part with actual judgment calls - is unit-testable without
// touching disk.
//
// Rule (docs/TRACK_REGISTRY_V1_DESIGN.md section 4.2's own framing:
// sourceUrl is an ingest-time dedup HINT, never identity): if an entry
// with this exact sourceUrl already exists, reuse its registryTrackId.
// That is safe outright if the existing path matches the new one, or if
// the existing path no longer exists on disk (audioExists=false - e.g. a
// prior import's file was moved/deleted and this is effectively a
// re-import). It is a hard conflict, never silently resolved, if the
// existing path is for a DIFFERENT, still-present file - two physical
// files both claiming the same sourceUrl is exactly the "same
// analysisTrackId, different facts" conflict R2's backfill script also
// refuses to paper over.
export function resolveImportRegistration(
  doc: RegistryDocument,
  facts: ImportFacts,
  existingPathStillExistsOnDisk: (path: string) => boolean,
  registryTrackId: string,
  nowIso: string,
): ImportRegistrationResult {
  const existing = facts.sourceUrl ? findBySourceUrl(doc, facts.sourceUrl) : null
  if (!existing) {
    return { entry: buildNewEntryForImport(facts, registryTrackId, nowIso), created: true }
  }

  if (existing.path.current_audio_path === facts.currentAudioPath) {
    // Same source, same path - genuinely idempotent, nothing to update.
    return { entry: existing, created: false }
  }

  if (!existingPathStillExistsOnDisk(existing.path.current_audio_path)) {
    // The old file is gone (moved/deleted) - safe to repoint this entry at
    // the new path rather than creating a second entry for the same
    // source. Still the SAME registryTrackId, per instruction.
    const updated: RegistryEntry = {
      ...existing,
      path: { ...existing.path, current_audio_path: facts.currentAudioPath, status: 'OK', last_verified_at: nowIso },
      timestamps: { ...existing.timestamps, updated_at: nowIso },
    }
    return { entry: updated, created: false }
  }

  throw new ImportRegistrationConflictError(
    `sourceUrl ${facts.sourceUrl} is already registered as ${existing.registry_track_id} with a different, ` +
      `still-existing audio path (${existing.path.current_audio_path}) than this import (${facts.currentAudioPath}). ` +
      'Refusing to silently create a duplicate entry or overwrite an existing valid path.',
  )
}

// Impure orchestration: read -> resolve -> write (only if something
// actually changed) -> return. Called once, synchronously, from the
// /import route right after writeSidecar() succeeds - never before the
// audio file physically exists, never as a prerequisite for the import
// response to succeed (see trackRegistryProxyPlugin usage: a failure here
// is reported as a warning, the already-written audio file is never rolled
// back).
export function registerImportedTrack(registryPath: string, facts: ImportFacts): ImportRegistrationResult {
  const doc = readRegistry(registryPath)
  const nowIso = new Date().toISOString()
  const result = resolveImportRegistration(doc, facts, existsSync, randomUUID(), nowIso)
  doc.tracks[result.entry.registry_track_id] = result.entry
  writeRegistry(registryPath, doc)
  return result
}

export interface AnalysisRunPatch {
  status: string
  trackId?: string | null
  artifactDir?: string | null
  analyzedAt?: string | null
}

// Pure: applies an analysis-progress patch to an existing entry. Never
// touches ground_truth/rekordbox/source/path - only analysis.* +
// timestamps.updated_at, exactly mirroring
// src/track_registry/api.py's update_analysis_state.
export function applyAnalysisPatch(entry: RegistryEntry, patch: AnalysisRunPatch, nowIso: string): RegistryEntry {
  return {
    ...entry,
    analysis: {
      ...entry.analysis,
      status: patch.status,
      track_id: patch.trackId !== undefined ? patch.trackId : entry.analysis.track_id,
      artifact_dir: patch.artifactDir !== undefined ? patch.artifactDir : entry.analysis.artifact_dir,
      analyzed_at: patch.analyzedAt !== undefined ? patch.analyzedAt : entry.analysis.analyzed_at,
    },
    timestamps: { ...entry.timestamps, updated_at: nowIso },
  }
}

// Impure orchestration: find the Registry entry for this audioPath (the
// only identity analysisProxyPlugin.ts's /run and /status routes actually
// have - they never see a registryTrackId) and apply the patch. Returns
// null (not an error) if no entry matches - a track can be analyzed
// without ever having gone through the R4 import flow (e.g. R2's one-time
// backfill case, or a manually-placed file), and that must not break
// Analyze. NO new entry is ever created here - "NO crear otra registry
// entry" per instruction; only registerImportedTrack (above) creates.
export function attachAnalysisRun(registryPath: string, audioPath: string, patch: AnalysisRunPatch): RegistryEntry | null {
  const doc = readRegistry(registryPath)
  const entry = findByAudioPath(doc, audioPath)
  if (!entry) return null
  const nowIso = new Date().toISOString()
  const updated = applyAnalysisPatch(entry, patch, nowIso)
  doc.tracks[updated.registry_track_id] = updated
  writeRegistry(registryPath, doc)
  return updated
}
