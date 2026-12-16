// Response contracts for Settings and the Prepare "sin analizar" finder.
import { z } from 'zod'

const str = z.string()
const num = z.number()

// ---- Settings / local config / playlists
export const LocalConfigSchema = z.looseObject({
  newOfficialLibraryPath: str.optional().transform((v) => v ?? ''),
  rekordboxTargetPlaylistName: str.optional().transform((v) => v ?? ''),
  rekordboxTargetFolderName: str.nullable().optional().transform((v) => v ?? ''),
})
export const ConfigSaveSchema = z.looseObject({})
export const SubsonicStatusSchema = z.looseObject({ configured: z.boolean().optional() })
export const PlaylistFoldersSchema = z.looseObject({
  rekordboxOpen: z.boolean(), available: z.boolean(), folders: z.array(z.object({ id: str, name: str })),
})
export const RealPlaylistsSchema = z.looseObject({
  available: z.boolean(),
  playlists: z.array(z.object({ id: str, name: str, folderId: str.nullable(), folderName: str.nullable() })),
})

// ---- Prepare: unanalyzed tracks + analyzed poll
export const UnanalyzedSchema = z.looseObject({
  ok: z.boolean(),
  rekordboxOpen: z.boolean().optional().transform((v) => v ?? false),
  available: z.boolean().optional().transform((v) => v ?? false),
  tracks: z.array(z.object({ content_id: str, path: str, title: str, artist: str.nullable() })).optional().transform((v) => v ?? []),
  message: str.nullish(),
})
export type UnanalyzedTrackData = z.infer<typeof UnanalyzedSchema>['tracks'][number]
export const QueueAddResultSchema = z.looseObject({ error: str.nullish() })
export const AnalyzedPollSchema = z.looseObject({ advancedCount: num })
