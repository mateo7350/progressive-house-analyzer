// "Agregar archivos" (2026-10-14): adds the user's own WAV/AIFF files to PHA directly, without going through
// Discover/Bandcamp at all - for music already on their computer by some other means. Deliberately a SEPARATE
// route from bandcampProxyPlugin.ts's /import (that one is conceptually scoped to Bandcamp: it reads
// X-PHA-Source-Url/Release/Pricing-Status headers a local file has none of, and tags every entry
// sourcePlatform:'bandcamp'); this route shares only the provenance-agnostic helpers both need
// (localFileHelpers.ts), never bandcampProxyPlugin.ts's own Bandcamp-specific code.
//
// One file per request, by design: the UI shows one confirm form per file (title/artist pre-filled from the
// file's own WAV tags when present, rating+color always asked), never a shared batch form - see
// LibraryView.tsx's own "Agregar archivos" flow. Reuses the exact same pipeline step order Discover's import
// already uses: copy into the configured library folder -> write the .pha.json sidecar -> tag the file (WAV
// only) -> register in the Track Registry - so a locally-added track is indistinguishable from a Discover-imported
// one everywhere else in the app (Library, Prepare, "Enviar a Rekordbox").
import type { Plugin } from 'vite'
import type { Middleware } from './middleware'
import { existsSync, mkdirSync, mkdtempSync, rmSync, copyFileSync } from 'node:fs'
import { join, extname } from 'node:path'
import { tmpdir } from 'node:os'
import { randomUUID } from 'node:crypto'
import { readLocalConfig } from './localConfig'
import { cleanTag, tagDownloadedFile, validateRatingAndColor } from './downloadFinalize'
import { registerImportedTrack, ImportRegistrationConflictError, type RegistryWriterOptions } from './registryWriter'
import { safeFilename, resolveNonCollidingPath, readRawBody, writeSidecar } from './localFileHelpers'
import { IMPORTABLE_AUDIO_EXTS } from './bandcampProxyPlugin'

export const LOCAL_FILE_ACQUISITION = 'MANUAL_LOCAL_FILE'

export function createLocalFileImportApi(registryOptions: RegistryWriterOptions = {}): Middleware {
  return async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }

    if (reqUrl.pathname === '/api/library/add-local-files' && req.method === 'POST') {
      const decode = (h: string | string[] | undefined) => (typeof h === 'string' ? decodeURIComponent(h) : '')
      const originalFilename = decode(req.headers['x-pha-filename'])
      const ext = extname(originalFilename).slice(1).toLowerCase()
      if (!IMPORTABLE_AUDIO_EXTS.has(ext)) {
        sendJson(400, { error: 'unsupported_file_type', ext, message: `Formato no soportado (.${ext || '?'}) - solo se aceptan archivos .wav y .aiff/.aif.` })
        return
      }
      const title = cleanTag(decode(req.headers['x-pha-title']))
      const artist = cleanTag(decode(req.headers['x-pha-artist']))
      const ratingColor = validateRatingAndColor(decode(req.headers['x-pha-rating']), decode(req.headers['x-pha-color']))
      if (!ratingColor.ok) {
        sendJson(400, { error: ratingColor.error, message: ratingColor.message })
        return
      }
      const color = decode(req.headers['x-pha-color'])
      const { newOfficialLibraryPath, rekordboxTargetPlaylistName } = readLocalConfig()
      if (!newOfficialLibraryPath) {
        sendJson(400, { error: 'new_official_library_path_not_configured' })
        return
      }
      try {
        if (!existsSync(newOfficialLibraryPath)) mkdirSync(newOfficialLibraryPath, { recursive: true })
      } catch (err) {
        sendJson(500, { error: `cannot_create_library_path: ${String(err)}` })
        return
      }

      const stagingDir = mkdtempSync(join(tmpdir(), 'pha-local-import-'))
      try {
        const stagedPath = join(stagingDir, `upload-${randomUUID()}.${ext}`)
        let size: number
        try {
          size = await readRawBody(req, stagedPath)
        } catch (err) {
          sendJson(500, { error: `upload_stream_failed: ${String(err)}` })
          return
        }
        if (size === 0) {
          sendJson(400, { error: 'empty_file' })
          return
        }

        const filename = safeFilename(artist, title, ext)
        const destPath = resolveNonCollidingPath(newOfficialLibraryPath, filename)
        copyFileSync(stagedPath, destPath)
        const sidecarPath = writeSidecar(destPath, { title, artist, rating: ratingColor.rating, color }, LOCAL_FILE_ACQUISITION)
        // WAV only - tagDownloadedFile itself reports {status:'skipped', reason:'not_wav'} for AIFF, never throws.
        const metadata = tagDownloadedFile(destPath, { artist, title })

        let registry: { registryTrackId: string; created: boolean } | { error: string }
        try {
          const { entry, created } = await registerImportedTrack({
            sourcePlatform: 'manual',
            ingestMethod: 'manual_add',
            sourceUrl: '', // registerImportedTrack's own CLI treats '' the same as "no URL" - see track_registry_cli.py
            currentAudioPath: destPath,
            title: title || null,
            artist: artist || null,
            rating: ratingColor.rating,
            color,
            playlistName: rekordboxTargetPlaylistName || null,
          }, registryOptions)
          registry = { registryTrackId: entry.registry_track_id, created }
        } catch (err) {
          registry = { error: err instanceof ImportRegistrationConflictError ? err.message : `registry_registration_failed: ${String(err)}` }
        }

        sendJson(200, { audioPath: destPath, sidecarPath, metadata, registry, acquisition: LOCAL_FILE_ACQUISITION, workflowStatus: 'READY_FOR_PREPARE' })
      } finally {
        try {
          rmSync(stagingDir, { recursive: true, force: true })
        } catch {
          // best-effort cleanup of the OS temp staging dir
        }
      }
      return
    }

    next()
  }
}

export function localFileImportPlugin(): Plugin {
  return {
    name: 'pha-local-file-import',
    configureServer(server) {
      server.middlewares.use(createLocalFileImportApi())
    },
  }
}
