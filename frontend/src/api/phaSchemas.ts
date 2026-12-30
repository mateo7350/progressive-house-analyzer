// Response contracts of PHA's Node-side endpoints (devserver/*Plugin.ts): pha-analysis, tracks registry, discover,
// settings. Types are derived with z.infer; see ./client.ts for how they are enforced.
import { z } from 'zod'
import type { SectionGroundTruth } from '../prepare/sectionGroundTruth'

const str = z.string()
const num = z.number()

// ---- section ground truth / memory cues / analysis
const SectionGroundTruthSchema: z.ZodType<SectionGroundTruth> = z.object({
  trackId: str,
  version: num,
  gridSnapshot: z.object({ beatsPerStep: num, positionCount: num }),
  boundaries: z.array(z.object({ id: str, halfQuadratureIndex: num, label: str.optional(), notes: str.optional() })),
  annotatedAt: str,
  annotator: str.optional(),
  notes: str.optional(),
})
export const SectionGroundTruthGetSchema = z.looseObject({ exists: z.boolean(), groundTruth: SectionGroundTruthSchema.nullish() })
export const SectionGroundTruthSaveSchema = z.looseObject({ ok: z.boolean().optional(), error: str.nullish() })

export const MemoryCuesSchema = z.looseObject({
  exists: z.boolean(),
  projection: z.object({
    status: z.enum(['READY', 'MANUAL_REVIEW', 'FAILED']),
    cue_count: num,
    cues: z.array(z.object({ start_seconds: num, quadrature: num, state_bits: str, color: str })),
  }).nullish(),
})

export const WaveformEnvelopeSchema = z.looseObject({ ok: z.boolean().optional(), envelope: z.array(num).optional(), durationMs: num.optional() })

export const PrepareStatusSchema = z.looseObject({ ready: z.boolean(), analysisTrackId: str.nullish() })
export const SyncResultSchema = z.looseObject({ error: str.nullish() })

// ---- queues (analysis queue: devserver/analysisQueueStore.ts; send queue: sendToRekordboxQueueStore.ts)
export const AnalysisQueueSchema = z.looseObject({
  paused: z.boolean(),
  currentStage: str.nullable().optional().transform((v) => v ?? null),
  items: z.array(z.looseObject({
    id: str, label: str, status: z.enum(['queued', 'running', 'done', 'failed']), error: str.nullish(),
  })),
})
export type AnalysisQueueStatus = z.infer<typeof AnalysisQueueSchema>
export const AnalysisQueueStopSchema = AnalysisQueueSchema.extend({ ok: z.boolean(), message: str.nullable().optional().transform((v) => v ?? null) })

export const SendQueueSchema = z.looseObject({
  paused: z.boolean(),
  items: z.array(z.looseObject({
    id: str, registryTrackId: str.optional(), label: str, status: z.enum(['queued', 'running', 'blocked_rekordbox_open', 'done', 'failed']),
    error: str.nullish(), contentId: str.nullish(), registryUpdateWarning: str.nullish(),
    /** only on the queue read: the playlist it is going to, and whether a failed one's file is gone */
    playlist: str.nullish(), fileMissing: z.boolean().optional(),
  })),
})
export type SendQueueStatus = z.infer<typeof SendQueueSchema>
export const SendQueueStopSchema = SendQueueSchema.extend({ ok: z.boolean(), message: str.nullable().optional().transform((v) => v ?? null) })

export const QueueAddSchema = z.looseObject({})

// ---- where an import can go (review_api.py cmd_playlists): Rekordbox's playlists and folders, each with its path
export const PlaylistDestinationsSchema = z.looseObject({
  playlists: z.array(z.object({ id: str, path: str })),
  folders: z.array(z.object({ id: str, path: str })),
})
export type PlaylistDestinations = z.infer<typeof PlaylistDestinationsSchema>

// ---- track registry summaries (devserver/trackRegistryStore.ts TrackSummary)
const TrackSummarySchema = z.looseObject({
  registryTrackId: str,
  artist: str.nullable(),
  title: str.nullable(),
  analysisStatus: str,
  groundTruthStatus: z.enum(['NONE', 'PRESENT']),
  audioPath: str,
  rekordboxStatus: z.enum(['imported', 'sent_pending_analysis', 'analyzed']).nullable(),
  rating: num.nullable(),
  color: str.nullable(),
  playlistName: str.nullable(),
  isForgotten: z.boolean(),
})
export type TrackSummary = z.infer<typeof TrackSummarySchema>
export const TrackListSchema = z.object({ tracks: z.array(TrackSummarySchema) })
export const ByPathSchema = z.looseObject({ registryTrackId: str.nullable() })

// ---- Library: send to Rekordbox, remove from PHA, local files, check-analyzed
const msgErr = { message: str.nullish(), error: str.nullish() }
export const CheckAnalyzedSchema = z.looseObject({ rekordboxOpen: z.boolean().optional(), ...msgErr })
const SendActionSchema = z.object({
  registry_track_id: str, title: str, audio_path: str, rating: num, color: str, playlist: str.nullable(),
})
export type SendAction = z.infer<typeof SendActionSchema>
export const SendPlanSchema = z.looseObject({ actions: z.array(SendActionSchema).optional().transform((v) => v ?? []), ...msgErr })
export const SendReportSchema = z.looseObject({ registry_update_errors: z.array(z.unknown()).optional(), ...msgErr })
export const RemovePreviewResponseSchema = z.looseObject({
  ok: z.boolean().optional(), title: str.nullish(), stillInRekordbox: z.boolean().optional(), rekordboxStatus: str.nullish(), ...msgErr,
})
export const RemoveResultSchema = z.looseObject({ ok: z.boolean().optional(), ...msgErr })
export const AddLocalFilesSchema = z.looseObject({ registry: z.looseObject({ registryTrackId: str.optional() }).nullish(), ...msgErr })

// ---- New Official Library scan (devserver/bandcampProxyPlugin.ts /library-scan) + Mix Trainer pool
const RawSidecarSchema = z.looseObject({
  sourceUrl: z.string().optional(),
  title: z.string().optional(),
  artist: z.string().optional(),
  release: z.string().optional(),
  // a number in the files «Agregar archivos» wrote until 2026-12-16
  rating: z.union([z.string(), z.number()]).optional().transform((v) => (v === undefined ? undefined : String(v))),
  color: z.string().optional(),
  comment: z.string().optional(),
  acquisition: z.string().optional(),
})

const RawScannedTrackSchema = z.object({ audioPath: z.string(), sidecar: RawSidecarSchema })
export type RawScannedTrack = z.infer<typeof RawScannedTrackSchema>

export const LibraryScanSchema = z.object({
  configured: z.boolean().transform((v) => !!v),
  libraryPath: z.string().nullable().optional().transform((v) => v ?? null),
  filesFound: z.number().optional().transform((v) => v ?? 0),
  tracks: z.array(RawScannedTrackSchema).optional().transform((v) => v ?? []),
  invalid: z.array(z.object({ path: z.string(), reason: z.enum(['missing_sidecar', 'orphaned_sidecar', 'invalid_json', 'duplicate_audio_path']) })).optional().transform((v) => v ?? []),
})


/** «Encastrar fragmentos»: every track with its sections marked (devserver/fitTracks.ts). */
export const FitTracksSchema = z.object({
  ok: z.literal(true),
  tracks: z.array(z.object({
    contentId: z.string(), title: z.string(), artist: z.string(), key: z.string(), bpm: z.number(),
    marks: z.array(z.number()).length(4), beats: z.array(z.number()),
    cues: z.array(z.object({ start_seconds: z.number(), color: z.string() })),
  })),
})

export const TrainerEligibleSchema = z.object({
  tracks: z.array(z.object({
    registryTrackId: z.string(), analysisTrackId: z.string(), artist: z.string().nullable(), title: z.string().nullable(),
    bpm: z.number().nullable(), durationSeconds: z.number().nullable(), rekordboxContentId: z.string().nullable(),
  })),
})

