// Shared, provenance-agnostic helpers for "a file lands in the New Official Library folder" - used by both
// bandcampProxyPlugin.ts's /import route (Discover downloads) and localFileImportPlugin.ts's /add-local-files
// route (2026-10-14, "Agregar archivos": the user's own WAV/AIFF files, added without going through Discover at
// all). Extracted here instead of staying private to bandcampProxyPlugin.ts specifically so neither route has to
// duplicate the filename-safety/collision/sidecar rules - they must stay identical regardless of where a file
// came from.
import { createWriteStream, existsSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pipeline } from 'node:stream/promises'

// 2026-10-14: Windows reserves these names (case-insensitive) as device files for ANY extension - "CON.wav" is
// just as blocked as bare "CON". `safeFilename`'s own "<artist> - <title>" shape makes an exact collision very
// unlikely (the " - " separator alone defeats it unless BOTH sides are empty), but it is not impossible (an
// empty artist concatenated oddly, or a title that genuinely is "CON"), so this is checked unconditionally rather
// than assumed away.
const RESERVED_WINDOWS_NAMES = new Set([
  'con', 'prn', 'aux', 'nul',
  'com1', 'com2', 'com3', 'com4', 'com5', 'com6', 'com7', 'com8', 'com9',
  'lpt1', 'lpt2', 'lpt3', 'lpt4', 'lpt5', 'lpt6', 'lpt7', 'lpt8', 'lpt9',
])

export function safeFilename(artist: string, title: string, ext: string): string {
  const clean = (s: string) =>
    s
      .replace(/[<>:"/\\|?*\x00-\x1f]/g, '')
      .trim()
      .replace(/\s+/g, ' ')
      .slice(0, 120)
  let base = `${clean(artist)} - ${clean(title)}`.trim()
  if (!base || base === '-') base = 'Untitled'
  if (RESERVED_WINDOWS_NAMES.has(base.toLowerCase())) base = `${base}_` // "CON" -> "CON_" - no longer a reserved device name, still obviously the same track to a human
  return `${base}.${ext.replace(/^\./, '')}`
}

export function resolveNonCollidingPath(dir: string, filename: string): string {
  const dot = filename.lastIndexOf('.')
  const base = dot > 0 ? filename.slice(0, dot) : filename
  const ext = dot > 0 ? filename.slice(dot) : ''
  let candidate = join(dir, filename)
  let n = 2
  while (existsSync(candidate)) {
    candidate = join(dir, `${base} (${n})${ext}`)
    n += 1
  }
  return candidate
}

/** Streams the request body straight to `destPath`, never buffering the whole upload in memory - returns the
 * final byte count. Shared verbatim by both import routes (neither is zip-specific - this was always just "save
 * whatever bytes the client sent"). */
export function readRawBody(req: import('node:http').IncomingMessage, destPath: string): Promise<number> {
  return pipeline(req, createWriteStream(destPath)).then(() => statSync(destPath).size)
}

/** `.pha.json` sidecar next to the audio file - `acquisition` is the one field that actually differs by caller
 * (`MANUAL_BANDCAMP_DOWNLOAD` vs `MANUAL_LOCAL_FILE`); everything else in `meta` is written through as-is. */
export function writeSidecar(audioPath: string, meta: object, acquisition: string): string {
  const sidecarPath = `${audioPath}.pha.json`
  writeFileSync(
    sidecarPath,
    JSON.stringify({ ...meta, acquisition, workflowStatus: 'READY_FOR_PREPARE', importedAt: new Date().toISOString() }, null, 2),
    'utf-8',
  )
  return sidecarPath
}
