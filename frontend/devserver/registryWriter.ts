// The devserver's ONLY way to write data/track_registry.json: every write runs
// scripts/product/track_registry_cli.py (main .venv), so the registry's rules -
// validation, the one identity rule (normalized audio path), the write lock and
// re-read-before-write - live once, in src/track_registry. trackRegistryStore.ts
// keeps READING the file directly for display; it has no write path any more.
//
// Each call starts a short Python process (~0.3-1 s) and never blocks the Node
// event loop. The payload goes in on stdin and one JSON object comes back on
// stdout (both UTF-8).
import { spawn } from 'node:child_process'
import { join } from 'node:path'
import type { RegistryEntry } from './trackRegistryStore'
import { REPO_ROOT } from './paths'

export interface RegistryWriterOptions {
  /** Repository root (defaults to two levels up from this file). Tests point it at the real repo from elsewhere. */
  repoRoot?: string
  /** Python interpreter; defaults to <repoRoot>/.venv/Scripts/python.exe. */
  python?: string
  /** Registry file; defaults to the CLI's own default, <repoRoot>/data/track_registry.json. */
  registryPath?: string
  /** data/new_library_analysis override, for ground-truth-sync in tests. */
  newLibraryDir?: string
}

export interface ImportFacts {
  sourcePlatform: string
  ingestMethod: string
  sourceUrl: string
  currentAudioPath: string
  title: string | null
  artist: string | null
  /** 2026-10-07 (Discover "Fase 1"): only applied to a BRAND NEW entry - an entry reused via source_url/audio-path
   * match (see register_import's own rule) keeps its original classification untouched. */
  rating?: number | null
  color?: string | null
  playlistName?: string | null
}

export type ImportRegistrationResult = { entry: RegistryEntry; created: boolean }

/** The source URL is already registered for a different audio file that still exists (never silently resolved). */
export class ImportRegistrationConflictError extends Error {}

export interface AnalysisRunPatch {
  status: string
  trackId?: string | null
  artifactDir?: string | null
  analyzedAt?: string | null
}

export type GroundTruthSyncResult =
  | { status: 'ok'; groundTruth: RegistryEntry['ground_truth'] }
  | { status: 'not_found' }
  | { status: 'not_analyzed' }

const EXIT_CONFLICT = 2
const EXIT_NOT_FOUND = 3
const EXIT_NOT_ANALYZED = 4

/** What track_registry_cli.py prints (one JSON object). Fields are checked at each use. */
type CliOut = { message?: string; entry?: unknown; created?: unknown; groundTruth?: unknown }

function runCli(command: string, payload: unknown, opts: RegistryWriterOptions): Promise<{ code: number; out: CliOut }> {
  const repoRoot = opts.repoRoot ?? REPO_ROOT
  const python = opts.python ?? join(repoRoot, '.venv', 'Scripts', 'python.exe')
  const args = [join(repoRoot, 'scripts', 'product', 'track_registry_cli.py'), command]
  if (opts.registryPath) args.push('--registry-path', opts.registryPath)
  if (opts.newLibraryDir) args.push('--new-library-dir', opts.newLibraryDir)
  return new Promise((resolve, reject) => {
    const child = spawn(python, args, { cwd: repoRoot, windowsHide: true })
    const stdout: Buffer[] = []
    const stderr: Buffer[] = []
    child.stdout.on('data', (b: Buffer) => stdout.push(b))
    child.stderr.on('data', (b: Buffer) => stderr.push(b))
    child.on('error', reject)
    child.on('close', (code) => {
      const text = Buffer.concat(stdout).toString('utf-8')
      let out: CliOut | null = null
      try {
        out = text ? (JSON.parse(text) as CliOut) : null
      } catch {
        // fall through: reported below as an unexpected failure
      }
      if (out === null || code === null || code === 1 || code > EXIT_NOT_ANALYZED) {
        reject(new Error(`track_registry_cli ${command} failed (exit ${code}): ${Buffer.concat(stderr).toString('utf-8').slice(-2000)}`))
        return
      }
      resolve({ code, out })
    })
    child.stdin.end(JSON.stringify(payload), 'utf-8')
  })
}

/** Registers an imported, already-written audio file. Reuses the entry for the same source URL or the same audio
 * file (normalized path); throws ImportRegistrationConflictError when the URL belongs to another existing file. */
export async function registerImportedTrack(facts: ImportFacts, opts: RegistryWriterOptions = {}): Promise<ImportRegistrationResult> {
  const payload = { ...facts, rating: facts.rating ?? undefined, color: facts.color ?? undefined, playlistName: facts.playlistName ?? undefined }
  const { code, out } = await runCli('register-import', payload, opts)
  if (code === EXIT_CONFLICT) throw new ImportRegistrationConflictError(out.message ?? 'conflict')
  return { entry: out.entry as RegistryEntry, created: Boolean(out.created) }
}

/** Records analysis progress on the entry for this audio file; null (nothing written) if the file isn't registered.
 * A patch key left undefined leaves that field alone; null clears it. */
export async function attachAnalysisRun(audioPath: string, patch: AnalysisRunPatch, opts: RegistryWriterOptions = {}): Promise<RegistryEntry | null> {
  const payload: Record<string, unknown> = { audioPath, status: patch.status }
  if (patch.trackId !== undefined) payload.trackId = patch.trackId
  if (patch.artifactDir !== undefined) payload.artifactDir = patch.artifactDir
  if (patch.analyzedAt !== undefined) payload.analyzedAt = patch.analyzedAt
  const { out } = await runCli('attach-analysis', payload, opts)
  return (out.entry as RegistryEntry | null) ?? null
}

/** Re-reads (never writes) data/new_library_analysis/<trackId>/section_ground_truth.json and stores its presence and
 * boundary count on the entry. */
export async function syncGroundTruth(registryTrackId: string, opts: RegistryWriterOptions = {}): Promise<GroundTruthSyncResult> {
  const { code, out } = await runCli('ground-truth-sync', { registryTrackId }, opts)
  if (code === EXIT_NOT_FOUND) return { status: 'not_found' }
  if (code === EXIT_NOT_ANALYZED) return { status: 'not_analyzed' }
  return { status: 'ok', groundTruth: out.groundTruth as RegistryEntry['ground_truth'] }
}
