import assert from 'node:assert/strict'
import { mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createReviewHandler } from '../reviewGuards'
import { createSectionDrafts, parseDraft, type Draft } from '../sectionDrafts'

const dir = mkdtempSync(join(tmpdir(), 'pha-drafts-'))
const drafts = createSectionDrafts(dir)
const draft: Draft = { intro_buildup: { status: 'marcado', ms: 1500 }, buildup_main: { status: 'no_existe' }, main_builddown: { status: 'sin_marcar' }, builddown_outro: { status: 'sin_marcar' } }

async function main() {
  assert.equal(drafts.read('7'), null)
  drafts.write('7', draft)
  assert.deepEqual(createSectionDrafts(dir).read('7'), draft, 'kept on disk, not in memory')
  assert.deepEqual(readdirSync(dir), ['7.json'], 'no temporary file left behind')
  writeFileSync(join(dir, '8.json'), '{half a', 'utf8')
  assert.equal(drafts.read('8'), null, 'a damaged file is no draft, never a crash')
  drafts.write('7', null)
  assert.equal(drafts.read('7'), null)
  drafts.write('7', null) // forgetting twice is fine
  for (const bad of [null, {}, { ...draft, intro_buildup: { status: 'marcado' } }, { ...draft, intro_buildup: { status: 'marcado', ms: -1 } }]) assert.equal(parseDraft(bad), null)

  let answer: Record<string, unknown> = { ok: true }
  const sent: string[] = []
  const handler = createReviewHandler({ runPython: async (command) => { sent.push(command); return answer }, drafts })
  const q = (contentId: string) => new URLSearchParams({ contentId })
  const call = (method: string, contentId: string, body: Record<string, unknown> | null = null) => handler.handle(method, '/api/rekordbox-review/section-draft', q(contentId), body)

  assert.equal((await call('POST', '', { contentId: '12', draft }))!.status, 200)
  assert.deepEqual((await call('GET', '12'))!.body, { ok: true, draft })
  assert.equal((await call('GET', '../x'))!.status, 400, 'the id becomes a file name')
  assert.equal((await call('POST', '', { contentId: '../x', draft }))!.status, 400)
  assert.equal((await call('POST', '', { contentId: '12', draft: { intro_buildup: 1 } }))!.status, 400)
  assert.deepEqual(drafts.read('12'), draft, 'a refused request changes nothing')
  assert.equal(sent.length, 0, 'drafts never start Python')

  // saving the four sections forgets the draft; a save that fails keeps it
  const items = ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro'].map((tipo) => ({ tipo, answer: 'no_existe' }))
  const save = () => handler.handle('POST', '/api/rekordbox-review/decision', new URLSearchParams(), { kind: 'secciones', contentId: '12', items })
  answer = { ok: false, error: 'BAD_REQUEST', message: 'no' }
  await save()
  assert.deepEqual(drafts.read('12'), draft)
  answer = { ok: true }
  assert.equal((await save())!.status, 200)
  assert.equal(drafts.read('12'), null)

  assert.equal((await call('POST', '', { contentId: '12', draft: null }))!.status, 200)
  rmSync(dir, { recursive: true, force: true })
  console.log('sectionDrafts.test: OK')
}
void main().catch((e) => { console.error(e); process.exit(1) })
