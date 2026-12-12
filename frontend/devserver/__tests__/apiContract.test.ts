// Quality gate (2026-11-13), items 3 + 4: REAL responses saved from the sandbox server (tools/capture-contract.cjs ->
// fixtures/contract/*.json, one per endpoint and track state) must satisfy the frontend's schemas, AND every field the
// frontend declares must actually be present in them (an explicit null, never a missing key).
//
//   npm test -- apiContract
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import type { z } from 'zod'
import { describeZodError } from '../../src/api/client'
import {
  AnalysisQueueSchema, ByPathSchema, LibraryScanSchema, MemoryCuesSchema, PrepareStatusSchema, RemovePreviewResponseSchema,
  SectionGroundTruthGetSchema, SendQueueSchema, TrackListSchema, TrainerEligibleSchema,
} from '../../src/api/phaSchemas'
import {
  BatchDeletePreviewSchema, BatchPreviewSchema, DeletePreviewSchema, DudasListSchema, HealthSchema, LibraryListSchema, ReviewEntrySchema, ReviewListSchema,
  ReviewPreviewSchema, StatusSchema, ThreeBandWaveformSchema, WritePlanSchema, WriteResponseSchema, LastWriteSchema, PlaylistViewSchema,
} from '../../src/api/reviewSchemas'
import { DiscardedListSchema } from '../../src/api/discoverSchemas'
import {
  AnalyzedPollSchema, BackfillJobSchema, DownloadPlaylistStateSchema, LocalConfigSchema, PlaylistFoldersSchema, RealPlaylistsSchema, SubsonicStatusSchema, UnanalyzedSchema,
} from '../../src/api/settingsSchemas'

const FIXTURES = join(process.cwd(), 'devserver', '__tests__', 'fixtures', 'contract')

const SCHEMAS: Record<string, z.ZodType> = {
  ReviewList: ReviewListSchema, ReviewPreview: ReviewPreviewSchema, ThreeBandWaveform: ThreeBandWaveformSchema, DeletePreview: DeletePreviewSchema,
  BatchPreview: BatchPreviewSchema, BatchDeletePreview: BatchDeletePreviewSchema, DudasList: DudasListSchema, Health: HealthSchema, Status: StatusSchema,
  LibraryList: LibraryListSchema, Unanalyzed: UnanalyzedSchema, PlaylistFolders: PlaylistFoldersSchema, RealPlaylists: RealPlaylistsSchema, PlaylistView: PlaylistViewSchema,
  TrackList: TrackListSchema, TrainerEligible: TrainerEligibleSchema, AnalysisQueue: AnalysisQueueSchema, SendQueue: SendQueueSchema,
  AnalyzedPoll: AnalyzedPollSchema, BackfillJob: BackfillJobSchema, LocalConfig: LocalConfigSchema, SubsonicStatus: SubsonicStatusSchema,
  DownloadPlaylistState: DownloadPlaylistStateSchema, DiscardedList: DiscardedListSchema, LibraryScan: LibraryScanSchema, PrepareStatus: PrepareStatusSchema,
  ReviewEntry: ReviewEntrySchema, WritePlan: WritePlanSchema, WriteDone: WriteResponseSchema, LastWrite: LastWriteSchema,
  ByPath: ByPathSchema, RemovePreview: RemovePreviewResponseSchema, SectionGroundTruthGet: SectionGroundTruthGetSchema, MemoryCues: MemoryCuesSchema,
}

interface Fixture {
  name: string
  state: string
  schema: string
  httpStatus: number
  body: unknown
}
interface ManifestEntry { file: string; name: string; state: string; schema: string; httpStatus: number; expectOk: boolean }

const manifest = JSON.parse(readFileSync(join(FIXTURES, 'manifest.json'), 'utf-8')) as { fixtures: ManifestEntry[] }
const load = (e: ManifestEntry): Fixture => JSON.parse(readFileSync(join(FIXTURES, e.file), 'utf-8')) as Fixture

// ---------------------------------------------------------------------------------------- "always present" walker
type Def = { type: string; innerType?: ZLike; element?: ZLike; shape?: Record<string, ZLike>; options?: ZLike[]; valueType?: ZLike; in?: ZLike }
type ZLike = { _zod: { def: Def } }

/** Paths (indices collapsed to []) of keys the schema marks optional that are ABSENT in the data. */
function absentOptionalKeys(schema: ZLike, data: unknown, path: string, out: Set<string>): void {
  const def = schema._zod.def
  switch (def.type) {
    case 'optional':
    case 'default':
    case 'catch':
    case 'readonly':
      if (data !== undefined && def.innerType) absentOptionalKeys(def.innerType, data, path, out)
      return
    case 'nullable':
      if (data !== null && def.innerType) absentOptionalKeys(def.innerType, data, path, out)
      return
    case 'pipe':
      if (def.in) absentOptionalKeys(def.in, data, path, out)
      return
    case 'array':
      if (Array.isArray(data) && def.element) for (const el of data) absentOptionalKeys(def.element, el, `${path}[]`, out)
      return
    case 'record':
      if (data && typeof data === 'object' && def.valueType) for (const v of Object.values(data as Record<string, unknown>)) absentOptionalKeys(def.valueType, v, `${path}{}`, out)
      return
    case 'union': {
      const hit = (def.options ?? []).find((o) => (o as unknown as z.ZodType).safeParse(data).success)
      if (hit) absentOptionalKeys(hit, data, path, out)
      return
    }
    case 'object': {
      if (!data || typeof data !== 'object') return
      const rec = data as Record<string, unknown>
      for (const [k, child] of Object.entries(def.shape ?? {})) {
        const isOptional = child._zod.def.type === 'optional'
        if (!(k in rec)) {
          if (isOptional) out.add(`${path}.${k}`)
          continue
        }
        absentOptionalKeys(child, rec[k], `${path}.${k}`, out)
      }
      return
    }
    default:
      return
  }
}

// Keys the backend legitimately omits, each with the reason - everything else must be present (null when empty).
const MAY_BE_ABSENT: Record<string, string> = {
  '.message': 'only present when the search failed',
  '.error': 'only present on failure (a successful remove-preview has none)',
  '.pauseMessage': 'only present while the job is paused',
  '.queue[].detail': 'only present for a track that failed',
  '.quadratures': 'only sent when the preview request asks for "Editar cuadraturas" (quadratures:true)',
  '.quadratureInfo': 'only sent together with quadratures',
  // Dudas questions: the fields that apply depend on the question kind (the frontend narrows on `kind` first)
  '.questions[].barStatus': 'compás questions only',
  '.questions[].detail': 'compás/frase questions only (the technical reason, never the question itself)',
  '.questions[].candidates': 'compás/frase questions only',
  '.questions[].candidates[].bar_residue': 'compás candidates only',
  '.questions[].candidates[].phrase_residue': 'frase candidates only',
  '.questions[].candidates[].seconds': 'only when the candidate has a real time',
  '.questions[].candidates[].mmss': 'only when the candidate has a real time',
  '.questions[].conflictKind': 'cue_conflict questions only',
  '.questions[].context': 'voz questions about an old-era answer only',
  '.questions[].humanTime': 'cue_conflict questions only',
  '.questions[].newCueSeconds': 'cue_conflict questions only',
  '.questions[].currentVocal': 'voz questions only',
  '.questions[].endSeconds': 'voz questions only',
  '.questions[].fixGridOption': 'compás questions only',
  '.questions[].quadrature': 'voz questions only',
  '.questions[].realCoverage': 'voz questions only',
}

let passed = 0
const failures: string[] = []
function test(name: string, fn: () => void): void {
  try {
    fn()
    passed++
    console.log(`ok - ${name}`)
  } catch (err) {
    failures.push(`${name}\n      ${err instanceof Error ? err.message.split('\n')[0] : String(err)}`)
    console.error(`NOT OK - ${name}`)
  }
}

test('the manifest lists every fixture file on disk, and every schema name it uses exists', () => {
  const onDisk = readdirSync(FIXTURES).filter((f) => f.endsWith('.json') && f !== 'manifest.json').sort()
  assert.deepEqual(manifest.fixtures.map((f) => f.file).sort(), onDisk)
  for (const e of manifest.fixtures) assert.ok(SCHEMAS[e.schema], `unknown schema ${e.schema} for ${e.file}`)
  assert.ok(manifest.fixtures.length >= 40, `only ${manifest.fixtures.length} fixtures`)
})

for (const entry of manifest.fixtures) {
  test(`${entry.name} [${entry.state}]: the saved real response is valid JSON and matches ${entry.schema}`, () => {
    const fx = load(entry)
    assert.ok(fx.body !== null && typeof fx.body === 'object', 'body is not a JSON object')
    const schema = SCHEMAS[entry.schema]!
    if (entry.expectOk) {
      assert.equal(fx.httpStatus, 200, `HTTP ${fx.httpStatus}`)
      assert.notEqual((fx.body as { ok?: unknown }).ok, false, `backend answered ok:false: ${JSON.stringify(fx.body).slice(0, 200)}`)
      const parsed = schema.safeParse(fx.body)
      assert.ok(parsed.success, `does not match ${entry.schema}: ${parsed.success ? '' : describeZodError(parsed.error, 8)}`)
    } else {
      // an expected, plain failure (e.g. preview of a track that is not in Rekordbox): still a structured, readable error
      const b = fx.body as { ok?: unknown; error?: unknown; message?: unknown }
      assert.ok(b.ok === false || fx.httpStatus >= 400, 'expected a failure response')
      assert.equal(typeof b.error, 'string', 'failure without an error code')
      assert.equal(typeof b.message, 'string', 'failure without a message')
    }
  })

  if (entry.expectOk) {
    test(`${entry.name}: every field the frontend declares is present (explicit null, never missing)`, () => {
      const fx = load(entry)
      const absent = new Set<string>()
      absentOptionalKeys(SCHEMAS[entry.schema] as unknown as ZLike, fx.body, '', absent)
      const unexplained = [...absent].filter((p) => !(p in MAY_BE_ABSENT)).sort()
      assert.deepEqual(unexplained, [], `keys missing from the response: ${unexplained.join(', ')}`)
    })
  }
}

console.log(`\n${passed} passed, ${failures.length} failed`)
if (failures.length) {
  console.error(`\n${failures.join('\n\n')}`)
  process.exit(1)
}
