// Response contracts of /api/rekordbox-review/* (scripts/rekordbox_writers/review_api.py). The hand-written types in
// prepare/reviewLogic.ts are kept as the canonical names; every schema here is annotated `z.ZodType<ThatType>`, so
// `tsc -b` fails the moment a schema stops matching the type the UI actually reads (and the contract tests in
// devserver/__tests__/apiContract.test.ts replay real saved responses through them).
import { z } from 'zod'
import type {
  BarPos, BatchDeletePreviewRow, BatchDeleteResultRow, BatchForgetResultRow, CurrentCue, DecisionData,
  DudaCandidate, DudaQuestion, PhaseCue, PhaseOption, PhraseInfo, PlaylistGroup, PreviewCue, ReviewEntry, ReviewFlag, ReviewPreview,
} from '../prepare/reviewLogic'

const num = z.number()
const numNull = z.number().nullable()
const str = z.string()
const strNull = z.string().nullable()

const DecisionDataSchema: z.ZodType<DecisionData> = z.object({
  status: z.enum(['pending', 'approved', 'corrected']),
  phase_offset_beats: num,
  global_shift: z.object({ bars: num, beats: num }),
  cue_overrides: z.record(str, z.union([z.object({ action: z.literal('move'), bars: num }), z.object({ action: z.literal('delete') })])),
  decided_at: strNull.optional(),
})

const ReviewFlagSchema: z.ZodType<ReviewFlag> = z.object({
  code: str,
  severity: z.enum(['blocker', 'review', 'info', 'retained']),
  reason_es: str,
  data: z.record(str, z.unknown()),
})

const PhraseInfoSchema: z.ZodType<PhraseInfo> = z.object({
  status: z.enum(['ALIGNED', 'UNCERTAIN', 'NO_ANCHOR', 'NO_DATA']),
  reason: str,
  anchorBar: numNull,
  shiftBeats: numNull,
  confidence: strNull,
})

/** Every plan status the backend can report (harm_plan_store_v1). A status not listed here is a CONTRACT error on purpose:
 * it must be classified (reviewLogic.classifyStatus, an exhaustive switch) before the app can show it. */
export const PLAN_STATUSES = ['vigente', 'desactualizado', 'pendiente_de_reanalisis', 'fallo', 'bloqueado', 'no_importado_a_rekordbox'] as const

const ReviewEntryObject = z.object({
  key: str,
  contentId: strNull,
  trackId: strNull,
  source: z.enum(['old', 'new', 'dev']),
  name: str,
  path: str,
  proposedCues: num,
  /** Plan status from the backend (vigente / bloqueado / desactualizado / ...). */
  status: z.enum(PLAN_STATUSES),
  flags: z.array(ReviewFlagSchema),
  summary: z.object({ blockers: z.array(str), reviews: z.array(str), auto_eligible: z.boolean(), doubt_score: num }),
  decision: DecisionDataSchema,
  stale: z.boolean(),
  eligible: z.boolean(),
  eligibilityReason: strNull,
  inRekordbox: z.boolean(),
  hasGrid: z.boolean(),
  dbMatchesDecision: z.boolean().nullable(),
  stateHash: strNull,
  phrase: PhraseInfoSchema.nullable().optional(),
  vocalChanged: z.boolean().optional(),
  manualCues: num.optional(),
  sectionPads: num.optional(),
  padNotes: z.array(str).optional(),
  manualEdit: z.boolean().optional(),
  audioMissing: z.boolean().optional(),
  planMissing: z.boolean().optional(),
  takeableHotCues: num.optional(),
  groups: z.array(str).optional(),
  sectionsState: z.enum(['sin_marcar', 'parciales', 'completas']).optional(),
  /** how many section hot cues the track has once written (one per mark, plus the Intro) */
  sectionCount: num.optional(),
  /** why a track PHA had already written is ready to write again, in plain words */
  writeReason: strNull.optional(),
  /** out-of-date plans only: Rekordbox holds exactly what that plan says */
  writtenMatches: z.boolean().nullable().optional(),
  /** true = its plan is brought up to date on its own (new music); false = when opened */
  autoRecalc: z.boolean().optional(),
  wouldWrite: z.boolean().nullable().optional(),
  planStrip: z.array(z.object({ ms: num, color: strNull })).nullable().optional(),
  durationMs: numNull.optional(),
})

export const ReviewEntrySchema: z.ZodType<ReviewEntry> = ReviewEntryObject

const PlaylistGroupSchema: z.ZodType<PlaylistGroup> = z.object({
  id: str, name: str, kind: z.enum(['rekordbox', 'm3u8', 'registry', 'none']), label: str, total: num,
  questions: numNull.optional(), pending: numNull.optional(), keys: z.array(str).nullable().optional(), rekordboxTotal: numNull.optional(),
})


const PreviewCueSchema: z.ZodType<PreviewCue> = z.object({
  index: numNull, cue: str, state_bits: str, color_label: strNull, color: numNull, analyzer_ms: num, ms: numNull, simple_ms: numNull,
  beat_in_bar: numNull, shift_beats: numNull, offset_ms: numNull, bar: numNull, pulse: numNull,
  absolutePulse: numNull.optional(), quadrature: numNull.optional(), state_scheme: str.optional(),
  analyzer_bar: numNull.optional(), analyzer_pulse: numNull.optional(), first: z.boolean().optional(),
})

const BarPosSchema: z.ZodType<BarPos> = z.object({ ms: num, bar: num, pulse: num, offset_ms: num })
const PhaseCueSchema: z.ZodType<PhaseCue> = z.object({ index: numNull, ms: numNull, bar: numNull, pulse: numNull, shift_beats: numNull })
const PhaseOptionSchema: z.ZodType<PhaseOption> = z.object({ pulse: num, sentence: str, status: str, reasons: z.array(str), cues: z.array(PhaseCueSchema) })
const CurrentCueSchema: z.ZodType<CurrentCue> = z.object({ ms: num, color: num, comment: str, bar: numNull, pulse: numNull })

export const ReviewPreviewSchema: z.ZodType<ReviewPreview> = ReviewEntryObject.omit({ groups: true }).extend({
  after: z.array(PreviewCueSchema),
  proposal: z.array(PreviewCueSchema),
  afterStatus: str,
  afterReasons: z.array(str),
  afterWarnings: z.array(str),
  currentInRekordbox: z.array(CurrentCueSchema),
  vocalBefore: z.array(PreviewCueSchema).nullable().optional(),
  phases: z.record(str, PhaseOptionSchema),
  firstAudible: BarPosSchema.nullable(),
  analyzerBeat1: BarPosSchema.nullable(),
  bar1Ms: numNull,
  grid: z.array(z.tuple([num, num])),
  firstAudibleMs: numNull,
  manualCues: num,
  rekordboxOpen: z.boolean(),
  sections: z.object({
    slots: z.array(z.object({ tipo: str, label: str, status: z.enum(['sin_marcar', 'marcado', 'no_existe']), ms: numNull, bar: numNull, snappedMs: numNull, snappedBar: numNull })),
    names: z.array(str), orderConflict: z.boolean(), complete: z.boolean(),
  }).optional(),
  phaDecided: z.array(z.object({ kind: str, text: str })).optional(),
  deletedCues: z.array(z.object({ decisionId: str, ms: num, colorLabel: strNull })).optional(),
  writePreview: z.looseObject({ status: str, reasons: z.array(str) }),
})

export const ReviewListSchema = z.object({
  rekordboxOpen: z.boolean(),
  generatedAt: str,
  tracks: z.array(ReviewEntrySchema),
  groups: z.array(PlaylistGroupSchema),
  playlistsAvailable: z.boolean(),
  masterDbUnchanged: z.boolean(),
})

const BatchPreviewRowSchema = z.object({
  key: str, name: str, stateHash: strNull, eligible: z.boolean(), eligibilityReason: strNull, dbMatchesDecision: z.boolean().nullable(), manualCues: num.optional(), sectionPads: num.optional(), padNotes: z.array(str).optional(),
})
export const BatchPreviewSchema = z.object({ tracks: z.array(BatchPreviewRowSchema), rekordboxOpen: z.boolean() })

/** "Quitar" / "Devolver" one cue: the server records it, recalculates the track and says how it went. */
export const CueEditSchema = z.looseObject({ decisionId: str, message: str })

// cmd_write is TWO-PHASE (review_api.cmd_write): without `confirm` it only returns the plan summary (nothing written);
// with `confirm: true` it runs harm_write_v1.real_run(). Both answers are keyed by Rekordbox ContentID.
const WriteResultRow = z.looseObject({ status: str, reasons: z.array(str).nullish() })
export const WritePlanSchema = z.object({
  confirmRequired: z.literal(true),
  dryRun: z.literal(true),
  results: z.record(str, WriteResultRow),
  summary: z.array(z.object({
    key: str, status: str, deleteCount: numNull, insertCount: numNull, keptUnrecognizedCount: numNull, reasons: z.array(str),
  })),
  wouldWriteCount: num,
  skippedCount: num,
  firstRealWriteEver: z.boolean(),
  backupFolder: str,
  backupNamePattern: str,
  message: str,
})
export const WriteResponseSchema = z.object({
  dryRun: z.literal(false),
  results: z.record(str, WriteResultRow),
  writtenCount: num,
  pendingCount: num,
  message: str,
})
export type WriteResponse = z.infer<typeof WriteResponseSchema>

// "Listos para escribir": each track today and as the write will leave it, from the writer's own plan
const StripSchema = z.array(z.object({ ms: num, color: strNull }))
const TrackSideSchema = z.object({ strip: StripSchema, sections: z.array(z.object({ name: str, ms: num })) })
export const WriteScreenSchema = z.object({
  tracks: z.array(z.object({
    key: str, contentId: str, name: str, status: str, reasons: z.array(str), durationMs: num,
    kind: z.enum(['new', 'change']),
    today: TrackSideSchema, after: TrackSideSchema,
    changes: z.array(z.object({ kind: z.enum(['moved', 'colour', 'added', 'removed', 'comment']), ms: num, toMs: num.optional(), from: strNull.optional(), to: strNull.optional() })),
    sectionChanges: z.array(z.object({ kind: z.enum(['moved', 'colour', 'added', 'removed']), section: str, ms: num, toMs: num.optional() })),
    cueCount: num, sectionCount: num,
    /** what this row shows, as a value, and the plan it comes from: the write refuses if either has changed */
    shown: str.optional(), stateHash: str.optional(),
  })),
  rekordboxOpen: z.boolean(),
  /** the writer that reads Rekordbox once takes what was shown from here, with no read in between */
  oneRead: z.boolean().optional(),
})

export type WriteTrack = z.infer<typeof WriteScreenSchema>['tracks'][number]
export const RekordboxOpenSchema = z.object({ rekordboxOpen: z.boolean() })
export const WriteProgressSchema = z.object({ run: num, phase: z.enum(['copy', 'write', 'review']).nullable(), verified: z.array(str) })

// "Deshacer la última escritura": what it would undo (null = nothing), and the result
export const LastWriteSchema = z.object({
  lastWrite: z.object({ writtenAt: str, tracks: z.array(z.object({ contentId: str, name: str })) }).nullable(),
})
export type LastWrite = NonNullable<z.infer<typeof LastWriteSchema>['lastWrite']>
export const UndoWriteSchema = z.object({ restoredCount: num, skippedCount: num, message: str })

const HealthCheckItemSchema = z.object({ id: str, label: str, status: z.enum(['ok', 'warn', 'fail']), message: str, fix: str })
const HealthReportSchema = z.object({
  ok: z.boolean(),
  ready_to_write: z.boolean(),
  generated_at: str,
  summary: str,
  checks: z.array(HealthCheckItemSchema),
  backups: z.object({ count: num, total_mb: num, files: z.array(z.object({ name: str, mb: num, modified: str })) }),
})
export type HealthReport = z.infer<typeof HealthReportSchema>
export const HealthSchema = z.object({ health: HealthReportSchema })


const DudaCandidateSchema: z.ZodType<DudaCandidate> = z.object({
  bar_residue: num.optional(), phrase_residue: num.optional(), origin_beat: num, label: str, seconds: num.optional(), mmss: str.optional(),
})
/** Every kind of question Dudas can show. The browser walk's coverage check is built from THIS list: a new kind fails it until it has a case. */
export const DUDA_KINDS = ['compas', 'frase', 'voz', 'grilla'] as const
const VoiceEffectSchema = z.object({ color: str, cue: z.boolean() })
const DudaQuestionSchema: z.ZodType<DudaQuestion> = z.object({
  id: str,
  kind: z.enum(DUDA_KINDS),
  contentId: str,
  seconds: numNull,
  bar: numNull,
  pulse: numNull,
  barLabel: str,
  message: str,
  closeLabel: strNull,
  detail: strNull.optional(),
  candidates: z.array(DudaCandidateSchema).optional(),
  barStatus: str.optional(),
  fixGridOption: z.object({ label: str, explanation: str }).nullable().optional(),
  endSeconds: num.optional(),
  quadrature: num.optional(),
  currentVocal: numNull.optional(),
  realCoverage: numNull.optional(),
  context: str.optional(),
  // the answers that only confirm what is already applied: saved without calculating anything
  keeps: z.array(str).optional(),
  // voz only: what each answer would do on this track
  effects: z.object({ si: VoiceEffectSchema, no: VoiceEffectSchema, no_se_puede: VoiceEffectSchema }).optional(),
  // frase only: the one mark that does not agree with the others, and where it would go
  dissent: z.object({ tipo: str, section: str, seconds: num, moveToSeconds: numNull, bars: num }).nullable().optional(),
  // grilla only (the real kicks against the Rekordbox grid)
  gridKind: str.optional(),
  calibratedMs: num.optional(),
  firstBeatMs: numNull.optional(),
  proposedFirstBeatMs: numNull.optional(),
  proposedLabel: strNull.optional(),
})
/** `optionsByKind`: what a person can DO with each kind of question, declared by the backend (review_questions_v1.QUESTION_OPTIONS). */
export const DudasListSchema = z.object({ questions: z.array(DudaQuestionSchema), optionsByKind: z.record(z.string(), z.array(str)) })

/** Response of POST decision for compás / frase / voz. `recompute` is present when the track was recalculated in the same call. */
export const AnswerOkSchema = z.looseObject({
  message: str.optional(),
  decisionId: str.optional(),
  decisionIds: z.array(str).optional(),
  recompute: z.looseObject({ attempted: z.boolean(), ok: z.boolean(), seconds: num, status: strNull, proposedCues: numNull, error: strNull }).optional(),
})

/** The recalculation queue (frontend/devserver/harmPlanPoller.ts): POST recalculate and GET recalc-status answer the same. */
export const RecalcStatusSchema = z.object({
  running: z.array(str), queued: z.array(str), finished: num, failed: z.record(str, str),
  /** what each running calculation has really done */
  stages: z.record(str, z.array(z.object({ stage: str, seconds: num, running: z.boolean() }))),
  batch: z.object({ done: num, total: num, secondsLeft: num.nullable() }).nullable(),
})
export type RecalcStatus = z.infer<typeof RecalcStatusSchema>

/** POST fix-grid ("Corregí la grilla"): grid re-exported from Rekordbox + plan recomputed. */
export const FixGridResponseSchema = z.looseObject({
  ok: z.boolean(),
  rekordboxOpen: z.boolean(),
  warning: str,
  status: str,
  eligible: z.boolean(),
  eligibilityReason: strNull,
  /** closed = measured again and fine; still = the offset is still there; unknown = could not be measured */
  gridOffset: z.enum(['closed', 'still', 'unknown']).optional(),
  /** what the new measurement says, in words (shown first on the result line) */
  gridOffsetMessage: strNull.optional(),
  message: str,
})

export const ThreeBandWaveformSchema = z.object({
  available: z.boolean(),
  resolutionHz: num.optional(),
  durationSeconds: num.optional(),
  detail: z.object({ low: z.array(num), mid: z.array(num), high: z.array(num) }).optional(),
  preview: z.object({ low: z.array(num), mid: z.array(num), high: z.array(num) }).optional(),
})

const DeletePreviewShape = {
  key: str, contentId: str, title: str, path: str, playlists: z.array(str), cueCount: num, cascadeCounts: z.record(str, num),
  hasDecision: z.boolean(), hasVocalAnswers: z.boolean(), inTrackRegistry: z.boolean(), rekordboxOpen: z.boolean(),
}

const DeleteResultShape = {
  key: str,
  db: z.object({ ok: z.boolean(), contentId: str, title: str, path: str, backup: str, integrity: str, othersUnchanged: z.boolean() }),
  audio: z.object({ movedFrom: str, movedTo: strNull, error: strNull }),
  sidecars: z.object({ reviewDecisions: z.array(str), vocalAnswers: z.array(str), trackRegistry: strNull }),
}

const failRow = { ok: z.literal(false), key: str, error: str, message: str.optional() }
export const BatchDeletePreviewSchema = z.object({
  tracks: z.array(z.union([z.object({ ok: z.literal(true), ...DeletePreviewShape }), z.object(failRow)])),
  rekordboxOpen: z.boolean(),
}) as unknown as z.ZodType<{ tracks: BatchDeletePreviewRow[]; rekordboxOpen: boolean }>
export const BatchDeleteSchema = z.object({
  tracks: z.array(z.union([z.object({ ok: z.literal(true), ...DeleteResultShape }), z.object(failRow)])),
}) as unknown as z.ZodType<{ tracks: BatchDeleteResultRow[] }>
export const PlaylistEditSchema = z.object({
  playlistId: str,
  order: z.array(str),
  removed: z.array(str),
  added: z.array(str),
  backup: str,
}) as unknown as z.ZodType<{ playlistId: string; order: string[]; removed: string[]; added: string[]; backup: string }>
export const PlaylistAddSchema = z.object({
  playlistId: str,
  order: z.array(str),
  added: z.array(str),
  backup: str,
}) as unknown as z.ZodType<{ playlistId: string; order: string[]; added: string[]; backup: string }>
export const PlaylistCreateSchema = z.object({
  playlistId: str,
  name: str,
  parentId: str,
  order: z.array(str),
  backup: str,
}) as unknown as z.ZodType<{ playlistId: string; name: string; parentId: string; order: string[]; backup: string }>

// ------------------------------------------------------------------ the loop playlists («Playlists de loops por color»)
const LoopKeySchema = z.union([z.number(), z.literal('sin_armonia')])
export type LoopKey = z.infer<typeof LoopKeySchema>
export const LoopPlaylistsStateSchema = z.object({
  playlists: z.array(z.object({
    loop: LoopKeySchema,
    name: str,
    entries: z.array(z.object({
      contentId: str, ownQuadratures: num, totalQuadratures: num, pinned: z.boolean(),
      warning: z.object({ reason: str, text: str }).nullable(),
      /** written before, and PHA cannot judge it right now: it stays where it was */
      held: z.enum(['datos', 'secciones']).nullable(),
    })),
    excluded: z.array(z.object({ contentId: str, reason: str, text: str })),
    pendingSections: num,
    written: z.boolean(),
    outdated: z.object({ added: num, removed: num }).nullable(),
    willBeCreated: z.boolean(),
  })),
  folderWritten: z.boolean(),
  writtenAt: strNull,
  outdated: z.boolean(),
  /** tracks with a plan that could not be judged, and why */
  notJudged: z.array(z.object({ contentId: str, reason: str })),
  buildError: strNull,
})
export type LoopPlaylistsState = z.infer<typeof LoopPlaylistsStateSchema>
export const LoopDecisionSchema = z.looseObject({ decision: z.looseObject({}) })
export const LoopWriteSchema = z.object({
  dryRun: z.boolean(),
  folder: str,
  playlists: z.array(z.object({ loop: LoopKeySchema, name: str, status: str, added: num, removed: num, removedTitles: z.array(str), addedTitles: z.array(str), renamedFrom: strNull,
    addedIds: z.array(str), removedIds: z.array(str) })),
  // what to send back as `expected` to write exactly this
  lists: z.record(str, z.array(str)),
  // the tracks that change and are not rows of the screen: how they look in Rekordbox today
  others: z.record(str, z.object({ name: str, durationMs: num, strip: z.array(z.object({ ms: num, color: strNull })) })),
  backup: strNull,
})
export type LoopWriteReport = z.infer<typeof LoopWriteSchema>
export const BatchForgetSchema = z.object({
  tracks: z.array(z.union([z.object({ ok: z.literal(true), key: str, forgottenAt: str }), z.object(failRow)])),
}) as unknown as z.ZodType<{ tracks: BatchForgetResultRow[] }>


// ------------------------------------------------------------------ the playlist screen: Rekordbox as it is (read-only)
export const PlaylistViewSchema = z.object({
  tree: z.array(z.object({ id: str, name: str, kind: z.enum(['folder', 'playlist', 'smart']), parentId: strNull, contentIds: z.array(str) })),
  tracks: z.record(str, z.object({
    artist: str, title: str, bpm: numNull, key: strNull, rating: numNull, color: strNull, durationSeconds: numNull, path: str,
    addedDate: strNull.optional(),
    cues: z.array(z.object({ ms: num, color: strNull, comment: str })),
    planned: z.array(z.object({ ms: num, color: str })).nullable(),
  })),
  legend: z.array(z.object({ color: str, text: str })),
  pads: z.array(z.object({ pad: str, name: str })),
  // PHA's own «Loops» folder and the playlists in it (none until they are first written)
  loopsFolderId: strNull.optional(),
  loopPlaylistIds: z.array(str).optional(),
})
export type PlaylistView = z.infer<typeof PlaylistViewSchema>

const DraftSlotSchema = z.union([
  z.object({ status: z.enum(['sin_marcar', 'no_existe']) }),
  z.object({ status: z.literal('marcado'), ms: z.number() }),
])
/** The section marks of a track that are not saved yet (devserver/sectionDrafts.ts). */
export const SectionDraftResponseSchema = z.looseObject({
  ok: z.boolean(),
  draft: z.object({ intro_buildup: DraftSlotSchema, buildup_main: DraftSlotSchema, main_builddown: DraftSlotSchema, builddown_outro: DraftSlotSchema }).nullable(),
})
