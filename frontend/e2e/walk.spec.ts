// Quality gate item 5: walk the real app in a real browser. Fails on ANY console error, uncaught exception, React
// error boundary, HTTP >= 400, invalid JSON from /api, failed request, or a visible contract-error notice.
//
//   (sandbox server running on :5199)   npx playwright test
import { type Page, type Locator } from '@playwright/test'
import { test, expect } from './fixtures'
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { DUDA_KINDS } from '../src/api/reviewSchemas'
import { join } from 'node:path'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: the walk is only allowed against the sandbox server on :5199`)
const SANDBOX = process.env.PHA_SANDBOX_DIR ?? 'C:\\phc\\gate'
const DECISIONS = join(SANDBOX, 'data', 'human_decisions')
// pristine source for every restore: the REAL data/human_decisions is only ever READ (copied into the sandbox)
const DECISIONS_BACKUP = 'C:/progressive-house-analyzer/data/human_decisions'
const REPORT = join(process.cwd(), 'e2e', 'report.json')

// ---- coverage rule (2026-11-14, for good; 2026-12-07: required options now come from the BACKEND): every KIND of Dudas
// question and every ANSWER OPTION the backend declares for it (question-list -> optionsByKind, review_questions_v1.
// QUESTION_OPTIONS) must be exercised with a real click by this file, or the last test fails. The only thing written here
// is HOW to exercise an option: if the backend declares an option this file has no case for, the last test fails by itself.
const HANDLED_OPTIONS = ['si', 'no', 'no_se_puede', 'candidate', 'fix_grid', 'mantener_borrado', 'aceptar_nuevo', 'revisado'] as const
/** "candidate" means "pick one of the offered candidates": every question offers at most 2, so both are required. */
const expandOption = (option: string): string[] => (option === 'candidate' ? ['candidate:0', 'candidate:1'] : [option])
// persisted to a file (not memory): Playwright restarts the worker after a failed test and would lose the set
const COVERAGE_FILE = join(process.cwd(), 'e2e', 'exercised.json')
const readExercised = (): Set<string> => new Set<string>(existsSync(COVERAGE_FILE) ? (JSON.parse(readFileSync(COVERAGE_FILE, 'utf8')) as string[]) : [])
const exercised = { add: (k: string): void => { const s = readExercised(); s.add(k); writeFileSync(COVERAGE_FILE, JSON.stringify([...s])) }, has: (k: string): boolean => readExercised().has(k) }
const unknownOptions = new Set<string>()
const PY_ROOT = 'C:/progressive-house-analyzer'
const sandboxEnv = { ...process.env, APPDATA: join(SANDBOX, 'appdata'), PHA_SANDBOX_DIR: SANDBOX }
const fabricate = (...args: string[]): Record<string, unknown> =>
  JSON.parse(execFileSync(`${PY_ROOT}/.venv-rekordbox-audit/Scripts/python.exe`, ['-I', join(SANDBOX, 'scripts', 'dev', 'fabricate_gate_states_v1.py'), ...args], { env: sandboxEnv, encoding: 'utf8', timeout: 600_000 }).trim().split('\n').pop() ?? '{}') as Record<string, unknown>
const report: Record<string, unknown> = { startedAt: new Date().toISOString(), base: BASE, sections: {}, tracks: {}, answers: {}, problems: [] }
const flush = (): void => writeFileSync(REPORT, JSON.stringify(report, null, 1))

/** Collects every kind of failure the gate cares about, for one page. */
function watch(page: Page): { problems: string[]; check: () => Promise<string[]> } {
  const problems: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console.error: ${m.text().slice(0, 300)}`) })
  page.on('pageerror', (e) => problems.push(`uncaught exception: ${e.message.slice(0, 300)}`))
  page.on('requestfailed', (r) => { if (!/ERR_ABORTED/.test(r.failure()?.errorText ?? '')) problems.push(`request failed: ${r.url().slice(0, 140)} ${r.failure()?.errorText}`) })
  page.on('response', (r) => {
    const url = r.url()
    if (r.status() >= 400) {
      problems.push(`HTTP ${r.status()} ${r.request().method()} ${url.slice(0, 160)}`)
      if (r.status() >= 500) void r.text().then((t) => { problems.push(`server said: ${t.slice(0, 400)}`) }).catch(() => { /* body gone: navigation */ })
      return
    }
    if (/\/api\//.test(url) && /json/.test(r.headers()['content-type'] ?? '')) {
      void r.text().then((t) => { try { JSON.parse(t) } catch { problems.push(`invalid JSON from ${url.slice(0, 140)}`) } }).catch(() => { /* body gone: navigation */ })
    }
  })
  const check = async (): Promise<string[]> => {
    const out = [...problems]
    if ((await page.locator('[data-testid="section-error"]').count()) > 0) out.push('a section error boundary is showing')
    const body = await page.locator('body').innerText()
    if (/no tiene el formato esperado|\[schema\]|\[CONTRACT\]/.test(body)) out.push(`contract error visible on screen: ${(body.match(/.{0,80}no tiene el formato esperado.{0,160}/s)?.[0] ?? '').replace(/\n/g, ' ')}`)
    return out
  }
  return { problems, check }
}

const KNOWN_ANSWER = /^(si|no|close|candidate-\d+|fix_grid|mantener_borrado|aceptar_nuevo|revisado|listen|replay|open_cues|split)$/
/** Flags any button of the question card on screen whose data-answer the coverage table does not know. */
async function scanCards(page: Page): Promise<void> {
  const found = await page.evaluate(() => [...document.querySelectorAll('[data-question-card]')].map((c) => ({
    kind: (c as HTMLElement).dataset.kind ?? '?', answers: [...c.querySelectorAll('button[data-answer]')].map((b) => (b as HTMLElement).dataset.answer ?? ''),
    buttons: [...c.querySelectorAll('button:not([data-answer]):not([data-frase-sections])')].map((b) => (b as HTMLElement).innerText.trim()) })))
  for (const c of found) {
    for (const x of c.answers) if (!KNOWN_ANSWER.test(x)) unknownOptions.add(`${c.kind}: «${x}»`)
    for (const x of c.buttons) if (x) unknownOptions.add(`${c.kind}: button without data-answer «${x}»`)
  }
}

const settle = async (page: Page, ms = 700): Promise<void> => {
  await page.waitForLoadState('networkidle', { timeout: 10_000 }).catch(() => { /* long polls keep the network busy */ })
  await page.waitForTimeout(ms)
}
const nav = (page: Page, label: string): Locator => page.locator('nav button', { hasText: label }).first()

const zoneCard = (page: Page, z: 'revisar' | 'escribir' | 'avisos'): Locator => page.locator(`[data-zone="${z}"]`)
const waitLoaded = async (page: Page): Promise<void> => {
  await page.waitForFunction(() => ![...document.querySelectorAll('main button')].some((b) => (b as HTMLElement).innerText.includes('Actualizando')), null, { timeout: 300_000 })
  await page.waitForFunction(() => { const n = document.querySelector('[data-zone="revisar"] [data-zone-count]'); return !!n && n.textContent !== '…' }, null, { timeout: 300_000 })
  await page.waitForTimeout(1000)
}
async function openZone(page: Page, z: 'revisar' | 'escribir' | 'avisos'): Promise<void> {
  if ((await zoneCard(page, z).count()) === 0) await nav(page, 'Preparar').click()
  await zoneCard(page, z).click()
  await waitLoaded(page)
  await expect(page.locator(`[data-review-view="${z}"]`)).toBeVisible()
}
const openReview = async (page: Page): Promise<void> => { await nav(page, 'Preparar').click(); await openZone(page, 'revisar') }
const rows = (page: Page): Locator => page.locator('[data-track-row]')
const search = async (page: Page, text: string): Promise<void> => { await page.locator('main input[placeholder="Buscar…"]').fill(text); await page.waitForTimeout(300) }
const pills = (page: Page, group: 'kind' | 'aviso'): Locator => page.locator(`[data-${group}-pills] [data-filter-pill]`)
/** The track's row in whichever zone lists it; opens it. */
async function openTrackAnywhere(page: Page, name: string): Promise<'revisar' | 'escribir' | 'avisos'> {
  for (const z of ['revisar', 'escribir', 'avisos'] as const) {
    await openZone(page, z); await search(page, name.trim())
    const row = rows(page).filter({ hasText: name.trim() }).first()
    if (await row.count()) { await row.click(); await settle(page, 700); return z }
  }
  throw new Error(`track «${name}» is in no zone`)
}

test.beforeAll(() => {
  if (!existsSync(join(SANDBOX, '.gate_sandbox'))) throw new Error('the sandbox marker is missing: this is not the quality-gate sandbox')
})
test.afterAll(() => { flush() })

test('the five sections open without a single error', async ({ page }) => {
  rmSync(COVERAGE_FILE, { force: true }) // a full run starts a fresh coverage record
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 2500)
  const sections = report.sections as Record<string, string>
  for (const label of ['Biblioteca', 'Descubrir', 'Preparar', 'Entrenamiento', 'Ajustes']) {
    await nav(page, label).click()
    await settle(page, 2500)
    if (label === 'Preparar') { await page.locator('main button', { hasText: 'Sin analizar' }).first().click(); await settle(page, 1500) }
    sections[label] = 'opened'
    const issues = await w.check()
    expect(issues, `${label}: ${issues.join(' | ')}`).toEqual([])
  }
  flush()
})

test('Biblioteca: a Rekordbox playlist in its own order, its detail with waveform, the legend and the four phases', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Biblioteca').click()
  await page.locator('[data-playlist-rail] button', { hasText: 'Warm' }).click({ timeout: 90_000 })
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 })
  await expect(page.locator('[data-color-legend]')).toBeInViewport()
  await expect(page.locator('[data-junction]')).toHaveCount((await rows(page).count()) - 1)
  await page.locator('[data-playlist-table] th button', { hasText: 'BPM' }).click()
  await expect(page.locator('[data-junction]'), 'a sorted table has no "next track"').toHaveCount(0)
  await rows(page).first().click()
  await expect(page.locator('[data-track-detail] [data-rail="overview"] canvas')).toBeVisible({ timeout: 60_000 })
  await page.getByRole('button', { name: 'Cerrar detalle' }).click()
  await page.locator('main button', { hasText: /^Fases$/ }).click()
  await expect(page.locator('[data-phase]')).toHaveCount(4)
  await settle(page, 2500)
  const issues = await w.check()
  expect(issues, issues.join(' | ')).toEqual([])
})

test('Prepare: 3 zones (Para revisar / Listos para escribir / Avisos), every track of every zone opens, no approve step', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await waitLoaded(page)
  // the old tabs are gone: only «Sin analizar» remains next to the zones
  for (const stale of ['Review', 'Escribir']) expect(await page.locator('main button', { hasText: new RegExp(`^${stale}$`) }).count(), `«${stale}» is no longer a tab`).toBe(0)
  for (const z of ['revisar', 'escribir', 'avisos'] as const) await expect(zoneCard(page, z)).toBeVisible()
  await expect(zoneCard(page, 'avisos')).toContainText(/tracks? que PHA no puede escribir así/)
  const visited = new Set<string>()
  const perZone: Record<string, number> = {}
  for (const z of ['revisar', 'escribir', 'avisos'] as const) {
    await openZone(page, z)
    const shown = Number(((await zoneCard(page, z).locator('[data-zone-count]').first().innerText()).match(/\d+/) ?? ['0'])[0])
    const n = await rows(page).count()
    perZone[z] = n
    if (z === 'escribir') expect(n, 'Listos para escribir = the tracks whose writing would change Rekordbox (wouldWrite)').toBe(shown)
    if (z === 'avisos') expect(n).toBe(shown)
    for (let i = 0; i < n; i++) {
      const row = rows(page).nth(i)
      const name = ((await row.innerText()).split('\n')[0] ?? `#${i}`).trim()
      await row.click(); await settle(page, 700)
      await expect(page.locator('[data-track-name]').first(), `${z} #${i} «${name}» opens its detail`).toBeVisible()
      expect(await page.locator('main button', { hasText: /^(Aprobar|Aprobado)/ }).count(), 'there is no approve step').toBe(0)
      if (z === 'revisar') { await expect(page.locator('[data-question-queue], [data-no-questions]').first()).toBeVisible(); await scanCards(page) }
      if (z === 'avisos') await expect(page.locator('[data-aviso-why]').first(), 'an aviso says why').toBeVisible()
      const panel = page.locator('main button', { hasText: '⋯ Cues' }).first()
      if (await panel.count()) { await panel.click(); await page.waitForTimeout(200); await page.locator('button', { hasText: '✕ Cerrar' }).first().click().catch(() => undefined) }
      const issues = await w.check()
      if (issues.length) { (report.problems as unknown[]).push({ track: name, zone: z, issues }); flush() }
      expect(issues, `${z} #${i} «${name}»: ${issues.join(' | ')}`).toEqual([])
      visited.add(name)
      ;(report.tracks as Record<string, unknown>)[name] = { zone: z }
    }
  }
  // Avisos: no "Más de 8 cues" aviso; "Sin grilla" is warn-toned, never danger; red is only for system errors
  await openZone(page, 'avisos')
  expect(await page.locator('main').innerText()).not.toMatch(/Más de 8 cues/)
  const labels = await page.locator('[data-aviso-pills] [data-filter-pill]').allInnerTexts()
  report.avisoPills = labels
  report.zoneRows = perZone
  report.zoneTracksVisited = visited.size
  flush()
  const total = ((await apiJson(page, 'review-list')).tracks as unknown[]).length
  expect(total).toBeGreaterThanOrEqual(213)
})

test('Prepare: the open track belongs to its zone: another zone, empty or not, does not show it', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await waitLoaded(page)
  const detail = page.locator('[data-track-name]')
  await openZone(page, 'revisar')
  await rows(page).first().click()
  const name = await detail.innerText()
  for (const z of ['escribir', 'avisos'] as const) {
    await openZone(page, z)
    await expect(detail, `${z} does not show the track of «Para revisar»`).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Sacar track' }), 'nor its buttons').toHaveCount(0)
  }
  await openZone(page, 'revisar')
  await expect(detail, 'back in its zone it is still open').toHaveText(name)
  // Biblioteca's «Abrir en Preparar» still lands on the track, in «Para revisar»
  await nav(page, 'Biblioteca').click()
  await page.locator('[data-playlist-rail] button', { hasText: 'Warm' }).click({ timeout: 90_000 })
  await rows(page).first().click({ timeout: 120_000 })
  await page.getByRole('button', { name: 'Abrir en Preparar' }).click()
  await expect(detail).toBeVisible({ timeout: 300_000 })
  const issues = await w.check()
  expect(issues, issues.join(' | ')).toEqual([])
})

test('Listos para escribir: staged write dialog with the names, backup checkbox required, nothing is written', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await waitLoaded(page)
  await openZone(page, 'escribir')
  expect(await page.locator('main button', { hasText: /^Escribir los \d+ pendientes/ }).count()).toBe(0)
  const all = page.locator('[data-write-all]')
  await expect(all).toBeVisible()
  if (await all.isEnabled()) {
    await all.click()
    await expect(page.locator('[data-write-list]'), 'the dialog lists the tracks by name').toBeVisible()
    for (const s of ['uno', 'diez', 'todos']) await expect(page.locator(`[data-write-stage="${s}"]`)).toHaveCount(1)
    await expect(page.locator('[data-write-confirm]'), 'cannot confirm before ticking the Rekordbox backup').toBeDisabled()
    await page.locator('[data-write-backup]').check()
    await expect(page.locator('[data-write-confirm]')).toBeEnabled()
    await page.locator('main button, [role="dialog"] button', { hasText: /^Cancelar$/ }).first().click()
    report.writeDialog = 'opened, backup required, cancelled'
  } else report.writeDialog = 'write button disabled (Rekordbox open or nothing to write): dialog not exercised'
  expect(await w.check()).toEqual([])
  flush()
})

async function apiJson(page: Page, route: string): Promise<Record<string, any>> { // eslint-disable-line @typescript-eslint/no-explicit-any
  return page.evaluate(async (r) => (await fetch(`/api/rekordbox-review/${r}`)).json() as Promise<Record<string, any>>, route) // eslint-disable-line @typescript-eslint/no-explicit-any
}
type Row = { contentId: string; name: string; status: string; proposedCues: number; hasGrid: boolean }
type Q = { id: string; kind: string; contentId: string; message?: string; closeLabel?: string | null; newCueSeconds?: number; seconds?: number | null }

/** The walk answers (and so recomputes away) frase and cue-conflict questions: put back, from the REAL store (only read), the stored
 * plans that carry them, so every run starts with the same questions to answer. */
function restoreQuestionPlans(): void {
  const real = 'C:/progressive-house-analyzer/data/harm_plans'
  for (const f of readdirSync(real)) {
    if (!f.endsWith('.json') || f.includes('.bak.')) continue
    const plan = (JSON.parse(readFileSync(join(real, f), 'utf8')) as { plan?: { unified_phase?: { phrase_status?: string } } }).plan
    if (plan?.unified_phase?.phrase_status === 'conflicto') cpSync(join(real, f), join(SANDBOX, 'data', 'harm_plans', f))
  }
}

function restoreDecisions(): void {
  rmSync(DECISIONS, { recursive: true, force: true, maxRetries: 20, retryDelay: 250 }); mkdirSync(DECISIONS, { recursive: true })
  for (const f of readdirSync(DECISIONS_BACKUP)) cpSync(join(DECISIONS_BACKUP, f), join(DECISIONS, f), { recursive: true })
}

type PlanCue = { start_seconds: number; state_bits: string; is_first_section?: boolean }
type Plan = { projected_cues: PlanCue[]; unified_phase?: { origin?: number }; rows?: Array<{ start_seconds: number; end_seconds: number; state_bits: string }>; section_plan?: unknown }
const readJson = (file: string): any => (existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : null) // eslint-disable-line @typescript-eslint/no-explicit-any
const planOf = (contentId: string): Plan | null => (readJson(join(SANDBOX, 'data', 'harm_plans', `${contentId}.json`))?.plan as Plan | undefined) ?? null
type Decision = { decision_id: string; kind: string; answer: string; seconds: number; end_seconds: number | null; revoked_at?: string | null }
const decisionsOf = (contentId: string): Decision[] => (readJson(join(DECISIONS, `${contentId}.json`))?.decisions as Decision[] | undefined) ?? []
/** Everything of a plan a person can change with an answer: cue positions and colours, phrase origin, voice bits, sections. */
const shapeOf = (p: Plan | null): string => JSON.stringify(p && {
  cues: p.projected_cues.map((c) => [Number(c.start_seconds.toFixed(2)), c.state_bits]), origin: p.unified_phase?.origin,
  blocks: p.rows?.map((r) => r.state_bits), sections: p.section_plan,
})
/** The plan is thrown away and computed again from the grid, the audio and the stored decisions: what comes back. */
function recomputed(contentId: string): string {
  const r = fabricate('recompute', contentId)
  expect(r.ok, `recalculation of ${contentId} from scratch: ${String(r.stderr ?? '')}`).toBe(true)
  return shapeOf(planOf(contentId))
}
/** The effect of an answer survives computing the plan again. */
function expectPersists(contentId: string, label: string): void {
  const now = shapeOf(planOf(contentId))
  expect(recomputed(contentId), `${label}: the same plan after computing it again from scratch`).toBe(now)
}
/** The voice bit the plan really uses in each block inside [start, end] (the second digit of state_bits; vocal_meta is only the detector). */
const voiceIn = (p: Plan, start: number, end: number): number[] => (p.rows ?? [])
  .filter((r) => r.start_seconds >= start - 0.5 && r.end_seconds <= end + 0.5)
  .map((r) => Number(r.state_bits[1]))

type AnsweredQ = Q & { candidates?: Array<{ origin_beat: number }>; humanTime?: number; endSeconds?: number }
/** What each answer must have done to the stored plan (not only that the question went away). */
function expectEffect(label: string, kind: string, option: string, q: AnsweredQ, before: Plan | null, after: Plan | null, added: Decision[]): void {
  expect(after, `${label}: there is a plan after the answer`).toBeTruthy()
  const plan = after as Plan
  expect(plan.projected_cues.length, `${label}: the plan has cues`).toBeGreaterThan(0)
  const near = (t: number, tol: number): boolean => plan.projected_cues.some((c) => !c.is_first_section && Math.abs(c.start_seconds - t) <= tol)
  const mod = (n: number, m: number): number => ((n % m) + m) % m
  if (option.startsWith('candidate:')) {
    const m = kind === 'compas' ? 4 : 16
    const chosen = (q.candidates ?? [])[Number(option.split(':')[1])]
    expect(mod(plan.unified_phase?.origin ?? -1, m), `${label}: the plan starts where the chosen candidate says`).toBe(mod(chosen!.origin_beat, m))
  } else if (kind === 'frase') expect(plan.unified_phase?.origin, `${label}: the phrases stay as they were`).toBe(before?.unified_phase?.origin)
  else if (kind === 'voz') {
    const spans = added.filter((d) => d.kind === 'voz')
    expect(spans.length, `${label}: the answer was stored`).toBeGreaterThan(0)
    for (const d of spans) {
      const got = voiceIn(plan, d.seconds, d.end_seconds as number)
      expect(got.length, `${label}: the plan has the answered block`).toBeGreaterThan(0)
      if (option === 'no_se_puede') expect(got, `${label}: the detector's value stays`).toEqual(voiceIn(before as Plan, d.seconds, d.end_seconds as number))
      else expect(got, `${label}: the block has the answered voice value`).toEqual(got.map(() => (option === 'si' ? 1 : 0)))
    }
  } else if (option === 'mantener_borrado') expect(near(q.humanTime as number, 2), `${label}: no cue where it was deleted`).toBe(false)
  else if (option === 'aceptar_nuevo') expect(near(q.newCueSeconds as number, 2), `${label}: the new cue is in the plan`).toBe(true)
  else if (option === 'revisado') expect(shapeOf(plan), `${label}: nothing of the plan changes`).toBe(shapeOf(before))
}

/** Real "you deleted this cue" questions, made on the sandbox the way the app makes them: a delete recorded by position, then a
 * recalculation. Call after restoreDecisions() (which wipes them). Tracks that already carry another question are left alone. */
async function fabricateCueConflicts(page: Page, n: number): Promise<void> {
  const qs = (await apiJson(page, 'question-list')).questions as Q[]
  const busy = new Set(qs.map((q) => q.contentId))
  const free = ((await apiJson(page, 'review-list')).tracks as Row[]).filter((r) => r.status === 'vigente' && r.hasGrid && r.contentId && r.proposedCues > 2 && !busy.has(r.contentId))
  let made = 0
  for (const t of free) {
    if (made === n) break
    if (fabricate('cuedelete', t.contentId).ok) made++
  }
  expect(made, 'cue conflict questions fabricated on the sandbox').toBe(n)
}

/** One open "listen to this track" card on a track with no other question. */
async function fabricateListenCard(page: Page): Promise<void> {
  const busy = new Set(((await apiJson(page, 'question-list')).questions as Q[]).map((q) => q.contentId))
  const t = ((await apiJson(page, 'review-list')).tracks as Row[]).find((r) => r.status === 'vigente' && r.hasGrid && r.contentId && !busy.has(r.contentId))
  expect(t && fabricate('listen', t.contentId).ok, 'listen card fabricated on the sandbox').toBe(true)
}

/** Opens the track in «Para revisar», walks its one-at-a-time queue to the first card of `kind`, and returns that card. */
async function openQuestion(page: Page, name: string, kind: string): Promise<Locator> {
  await openZone(page, 'revisar')
  const all = pills(page, 'kind').first()
  if (await all.count()) await all.click()
  await search(page, name.trim())
  await rows(page).filter({ hasText: name.trim() }).first().click()
  await settle(page, 700)
  const card = page.locator(`[data-question-card][data-kind="${kind}"]`)
  for (let i = 0; i < 14 && (await card.count()) === 0; i++) {
    const next = page.locator('[data-queue-next]')
    if (!(await next.count()) || !(await next.isEnabled())) break
    await next.click(); await page.waitForTimeout(250)
  }
  await expect(card.first(), `«${name}»: a ${kind} card is in its queue`).toBeVisible()
  await scanCards(page)
  return card.first()
}

/** One real click on one option of one question, then: recalculated IN THE SAME interaction (a result line saying so, the question
 * gone from the backend list, the track's status as the backend now reports it). */
async function answerOnce(page: Page, w: ReturnType<typeof watch>, kind: string, option: string, t: Row, answer: string): Promise<Record<string, unknown>> {
  const card = await openQuestion(page, t.name, kind)
  const how = card.locator(`button[data-answer="${answer}"]`)
  await expect(how, `«${t.name}»: the "${option}" button of a ${kind} question is on screen`).toBeVisible()
  // the wording on the card is the backend's own, and only that (voice: the official 7/12 definition, never "o hablada")
  const api = ((await apiJson(page, 'question-list')).questions as Q[]).filter((q) => q.contentId === t.contentId && q.kind === kind)
  const shown = (await card.locator('[data-question-text]').first().innerText()).trim()
  if (kind !== 'cue_conflict') expect(api.some((q) => q.message && shown.includes(q.message.trim())), `«${t.name}» ${kind}: card text «${shown.slice(0, 80)}» is the backend's message`).toBe(true)
  if (kind === 'voz') expect(shown).not.toMatch(/hablada/i)
  if (answer === 'close') {
    const close = api.find((q) => q.closeLabel)?.closeLabel
    expect(close, `${kind}: the backend declares what closing does`).toBeTruthy()
    await expect(how).toContainText(close as string)
  }
  // the stretch the question is about is highlighted in grey/white: pink means voice on this waveform. "revisar" is about the
  // whole track, so it has no stretch
  if (kind !== 'revisar' && kind !== 'grilla') {
    const rail = page.locator('[data-rail="overview"][data-highlight]').first()
    await expect(rail, `${kind}: the stretch is highlighted`).toBeVisible()
    for (const colour of ((await rail.getAttribute('data-highlight')) ?? '').split(' ')) {
      expect(colour, `${kind}: highlight must be neutral`).toMatch(/^#([0-9a-f]{2})\1\1$/i)
    }
  }
  exercised.add(`${kind}:${option}`)
  // the starting point is a plan computed now (not for compás: the block is fabricated, computing again would remove it)
  if (kind !== 'compas' && kind !== 'grilla') recomputed(t.contentId)
  const planBefore = planOf(t.contentId)
  const decisionsBefore = new Set(decisionsOf(t.contentId).map((d) => d.decision_id))
  const conflictBefore = kind === 'cue_conflict' ? api : []
  const t0 = Date.now()
  await how.click()
  const notice = page.locator('[data-testid="dudas-result"]').first()
  await expect(notice, `«${t.name}» ${kind}:${option} - the answer must be recalculated in the same interaction`).toContainText(/Listo\.|Quedan \d+ pregunta|recalculado/, { timeout: 600_000 })
  const text = await notice.innerText()
  expect(text, 'the recalculation must not fail').not.toMatch(/no se pudo recalcular/)
  const seconds = Math.round((Date.now() - t0) / 1000)
  const entry = ((await apiJson(page, 'review-list')).tracks as Row[]).find((x) => x.contentId === t.contentId)
  expect(entry?.status, `«${t.name}» must not be left "desactualizado" after ${kind}:${option}`).not.toBe('desactualizado')
  if (kind === 'cue_conflict') {
    const after = ((await apiJson(page, 'question-list')).questions as Q[]).filter((q) => q.kind === 'cue_conflict' && q.contentId === t.contentId)
    expect(after.length, `«${t.name}» ${option}: one conflict less after answering (${conflictBefore.length} before)`).toBeLessThan(conflictBefore.length)
  }
  const added = decisionsOf(t.contentId).filter((d) => !decisionsBefore.has(d.decision_id))
  const label = `«${t.name}» ${kind}:${option}`
  // the question that was answered: a delete question is identified by the position the answer stored
  const asked = ((api as AnsweredQ[]).find((q) => kind === 'cue_conflict' && added.some((d) => Math.abs(d.seconds - (q.humanTime ?? -1)) <= 1)) ?? api[0]) as AnsweredQ
  // "fix the grid" re-reads Rekordbox's grid: unchanged here, so only that there is a plan is checked
  if (option !== 'fix_grid') expectEffect(label, kind, option, asked, planBefore, planOf(t.contentId), added)
  else expect(planOf(t.contentId)?.projected_cues.length ?? 0, `${label}: there is a plan with cues`).toBeGreaterThan(0)
  expectPersists(t.contentId, label)
  expect(await w.check()).toEqual([])
  return { track: t.name, option: `${kind}:${option}`, seconds, notice: text, statusAfter: entry?.status }
}

test('Dudas · voz, frase, conflicto: every option the backend declares, clicked for real on a different track, recalculated at once', async ({ page }) => {
  restoreDecisions()
  restoreQuestionPlans()
  const w = watch(page)
  const results: Record<string, unknown>[] = []
  report.dudasAnswers = results
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  await fabricateCueConflicts(page, 2)
  await fabricateListenCard(page)
  await page.reload({ waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const list = await apiJson(page, 'review-list')
  const qs = (await apiJson(page, 'question-list')).questions as Q[]
  const byId = new Map((list.tracks as Row[]).map((r) => [r.contentId, r]))
  // a conflict whose cue is the track's FIRST one is not a question any more (PHA never removes it): the walk needs a real one
  const farConflicts = (id: string): boolean => qs.filter((q) => q.kind === 'cue_conflict' && q.contentId === id).every((q) => (q.newCueSeconds ?? 0) > 5)
  const used = new Set<string>()
  const pick = (kind: string): Row => {
    const q = qs.find((x) => x.kind === kind && !used.has(x.contentId) && byId.has(x.contentId) && (kind !== 'cue_conflict' || farConflicts(x.contentId)))
    if (!q) throw new Error(`no open ${kind} question on a track not used yet: the sample needs one per option (fabricate it on the sandbox)`)
    used.add(q.contentId)
    return byId.get(q.contentId) as Row
  }
  await openReview(page)
  const cases: [string, string, string][] = [
    ['voz', 'si', 'si'], ['voz', 'no', 'no'], ['voz', 'no_se_puede', 'close'],
    ['frase', 'candidate:0', 'candidate-0'], ['frase', 'candidate:1', 'candidate-1'], ['frase', 'no_se_puede', 'close'],
    ['cue_conflict', 'mantener_borrado', 'mantener_borrado'], ['cue_conflict', 'aceptar_nuevo', 'aceptar_nuevo'],
    ['revisar', 'revisado', 'revisado'],
  ]
  for (const [kind, option, answer] of cases) {
    results.push(await answerOnce(page, w, kind, option, pick(kind), answer))
    flush()
  }
  expect(await w.check()).toEqual([])
  restoreDecisions()
  flush()
})

test('Deshacer: the last answer is undone (button and Ctrl+Z), the track recalculates and the question comes back - voz, frase, conflicto, compás', async ({ page }) => {
  restoreDecisions()
  restoreQuestionPlans()
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  await fabricateCueConflicts(page, 1)
  await page.reload({ waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const list = await apiJson(page, 'review-list')
  const qs0 = (await apiJson(page, 'question-list')).questions as Q[]
  const byId = new Map((list.tracks as Row[]).map((r) => [r.contentId, r]))
  const farConflicts = (id: string): boolean => qs0.filter((q) => q.kind === 'cue_conflict' && q.contentId === id).every((q) => (q.newCueSeconds ?? 0) > 5)
  const used = new Set<string>()
  const pick = (kind: string): Row => {
    const q = qs0.find((x) => x.kind === kind && !used.has(x.contentId) && byId.has(x.contentId) && (kind !== 'cue_conflict' || farConflicts(x.contentId)))
    if (!q) throw new Error(`no open ${kind} question to undo on`)
    used.add(q.contentId)
    return byId.get(q.contentId) as Row
  }
  const countOf = async (t: Row, kind: string): Promise<number> => ((await apiJson(page, 'question-list')).questions as Q[]).filter((q) => q.contentId === t.contentId && q.kind === kind).length
  const questionsOf = async (t: Row, kind: string): Promise<Q[]> => ((await apiJson(page, 'question-list')).questions as Q[]).filter((q) => q.contentId === t.contentId && q.kind === kind)
  await openReview(page)
  const out: Record<string, unknown>[] = []
  // [kind, option/answer to give, how to undo]
  for (const [kind, option, answer, how] of [['voz', 'si', 'si', 'button'], ['frase', 'candidate:0', 'candidate-0', 'ctrlz'], ['cue_conflict', 'aceptar_nuevo', 'aceptar_nuevo', 'button']] as const) {
    const t = pick(kind)
    const asked = await questionsOf(t, kind) // what was open before answering
    const planAsAsked = recomputed(t.contentId)
    await answerOnce(page, w, kind, option, t, answer)
    const nowOpen = new Set((await questionsOf(t, kind)).map((q) => q.id))
    const closedByAnswer = asked.filter((a) => !nowOpen.has(a.id)).map((a) => a.id)
    expect(closedByAnswer.length, `${kind}: the answer closed the question it answered`).toBeGreaterThan(0)
    // (an answer can also open a neighbour question on the same track, so the count right after it is not asserted: only the round trip is)
    const undo = page.locator('[data-undo]')
    await expect(undo, `${kind}: the result line offers «Deshacer»`).toBeVisible()
    if (how === 'button') await undo.click(); else { await page.locator('body').click({ position: { x: 5, y: 5 } }); await page.keyboard.press('Control+z') }
    await expect(page.locator('[data-testid="dudas-result"]').first(), `${kind}: undone and recalculated`).toContainText(/Deshecho|Listo\.|Quedan \d+ pregunta/, { timeout: 600_000 })
    // the recalculation may re-derive the track's other windows, so what must hold is that THE question that was answered is open again
    await expect.poll(async () => (await questionsOf(t, kind)).some((q) => closedByAnswer.includes(q.id)), { timeout: 60_000, message: `${kind}: the question is asked again` }).toBe(true)
    expect(shapeOf(planOf(t.contentId)), `${kind}: undone - the plan is the one from before answering`).toBe(planAsAsked)
    expectPersists(t.contentId, `${kind} undone`)
    out.push({ kind, how, track: t.name })
    expect(await w.check()).toEqual([])
  }
  // compás: fabricate a blocked track, answer, undo -> blocked again
  const base = (list.tracks as Row[]).find((r) => r.status === 'vigente' && r.hasGrid && r.contentId && r.proposedCues > 0 && !used.has(r.contentId)) as Row
  const donor = fabricate('donor').contentId as string
  expect(fabricate('block', base.contentId, donor).ok).toBe(true)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  await answerOnce(page, w, 'compas', 'candidate:0', base, 'candidate-0')
  await page.locator('[data-undo]').click()
  await expect(page.locator('[data-testid="dudas-result"]').first()).toContainText(/Deshecho|Listo\.|Quedan \d+ pregunta/, { timeout: 600_000 })
  // the block was FABRICATED (not a real doubt of the audio), so after the undo the recalculation may settle on its own: what must hold is
  // that the answer is gone and the track is recalculated, never left stale
  const afterUndo = ((await apiJson(page, 'review-list')).tracks as Row[]).find((x) => x.contentId === base.contentId)
  expect(afterUndo?.status, 'compás: recalculated after the undo, never left desactualizado').not.toBe('desactualizado')
  await expect(page.locator('[data-undo]'), 'compás: nothing left to undo in this session').toHaveCount(0)
  out.push({ kind: 'compas', how: 'button', track: base.name })
  report.undo = out
  expect(await w.check()).toEqual([])
  restoreDecisions()
  restoreQuestionPlans()
  flush()
})

test('Dudas · progress and skipping: "Pregunta N de M de este track · X de Y", → Saltear moves on, voice groups offer "Uno por uno"', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  let sawGroup = false, sawProgress = false, skipped = false
  const n = await rows(page).count()
  for (let i = 0; i < Math.min(n, 40) && !(sawGroup && skipped); i++) {
    await rows(page).nth(i).click(); await settle(page, 500)
    const prog = page.locator('[data-question-progress]')
    if (await prog.count()) {
      sawProgress = true
      expect(await prog.first().innerText()).toMatch(/Pregunta \d+ de \d+ de este track/)
      const next = page.locator('[data-queue-next]')
      if (await next.count() && await next.isEnabled() && !skipped) { const before = await prog.first().innerText(); await next.click(); await page.waitForTimeout(250); expect(await prog.first().innerText()).not.toBe(before); skipped = true
        const prev = page.locator('[data-queue-prev]')
        await expect(prev, 'after moving on there is a previous question').toBeEnabled()
        await prev.click(); await page.waitForTimeout(250)
        expect(await prog.first().innerText(), '‹ Anterior goes back to the question we came from').toBe(before) }
    }
    const group = page.locator('[data-question-card][data-group]').first()
    if (await group.count()) {
      sawGroup = true
      await expect(group.locator('button[data-answer="split"]'), 'a voice group card offers "Uno por uno"').toBeVisible()
      report.voiceGroup = (await group.innerText()).slice(0, 200)
      // «Uno por uno» turns the group into its single stretches: one question at a time instead of all together
      const stretches = Number(await group.getAttribute('data-group'))
      await group.locator('button[data-answer="split"]').click(); await page.waitForTimeout(400)
      expect(stretches).toBeGreaterThan(1)
      await expect(page.locator('[data-question-card]:not([data-group])').first(), `«Uno por uno»: the ${stretches} stretches are asked one at a time`).toBeVisible()
      await expect(page.locator('[data-question-card][data-group]')).toHaveCount(0)
    }
  }
  expect(sawProgress, 'a track with questions shows its progress').toBe(true)
  report.queue = { sawGroup, skipped }
  expect(await w.check()).toEqual([])
  flush()
})

test('Dudas · compás (blocked tracks): listed in «Para revisar», every option clicked for real, blocked -> vigente at once', async ({ page }) => {
  restoreDecisions() // never inherit the answers another test left behind
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const before = await apiJson(page, 'review-list')
  const picks = (before.tracks as Row[]).filter((t) => t.status === 'vigente' && t.hasGrid && t.contentId && t.proposedCues > 0).slice(0, 4)
  expect(picks.length, 'need 4 vigente tracks to fabricate blocked ones').toBe(4)
  const donor = fabricate('donor').contentId as string
  expect(donor, 'a donor plan with blocked_info').toBeTruthy()
  for (const t of picks) expect(fabricate('block', t.contentId, donor).ok, `fabricate block ${t.contentId}`).toBe(true)
  const [a, b, c, d] = picks as [Row, Row, Row, Row]
  const compas: Record<string, unknown> = {}
  report.compas = compas

  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' }) // questions are fetched once at mount: reload to see the fabricated blocks
  await openReview(page)
  const mid = await apiJson(page, 'review-list')
  for (const t of [a, b, c, d]) {
    const e = (mid.tracks as Row[]).find((x) => x.contentId === t.contentId)
    expect(e?.status, `blocked track «${t.name}» must be IN the list with status bloqueado`).toBe('bloqueado')
  }
  // a blocked track is a QUESTION: it is in «Para revisar», never in «Listos para escribir»
  await openZone(page, 'revisar')
  for (const t of [a, b, c, d]) { await search(page, t.name.trim()); expect(await rows(page).filter({ hasText: t.name.trim() }).count(), `«${t.name}» listed in "Para revisar"`).toBeGreaterThan(0) }
  await openZone(page, 'escribir')
  for (const t of [a, b, c, d]) { await search(page, t.name.trim()); expect(await rows(page).filter({ hasText: t.name.trim() }).count(), `«${t.name}» must NOT be in "Listos para escribir"`).toBe(0) }

  const out: Record<string, unknown>[] = []
  for (const [t, option, answer] of [[a, 'candidate:0', 'candidate-0'], [b, 'candidate:1', 'candidate-1'], [c, 'fix_grid', 'fix_grid'], [d, 'no_se_puede', 'close']] as const) {
    const card = await openQuestion(page, t.name, 'compas')
    await expect(card.locator('[data-question-text]').first()).toContainText('¿En cuál de estos puntos cae el primer tiempo fuerte?')
    await expect(card, 'compás is not the frase question').not.toContainText('¿Dónde arranca un bloque de 4 compases?')
    if (answer === 'fix_grid') await expect(card.locator('button[data-answer="fix_grid"]')).toContainText(/Corregí la grilla en Rekordbox/)
    if (answer === 'close') await expect(card.locator('button[data-answer="close"]')).toContainText('Usá la grilla de Rekordbox')
    const r = await answerOnce(page, w, 'compas', option, t, answer)
    compas[t.contentId] = { ...r, before: 'bloqueado' }
    out.push(r)
  }
  await page.waitForTimeout(1500)
  await openReview(page)
  const after = await apiJson(page, 'review-list')
  const questions = (await apiJson(page, 'question-list')).questions as Q[]
  for (const t of [a, b, c, d]) {
    const e = (after.tracks as Row[]).find((x) => x.contentId === t.contentId)
    expect(e?.status, `«${t.name}» after its answer`).toBe('vigente')
    expect(e?.proposedCues ?? 0, `«${t.name}» plan really recomputed (cues projected)`).toBeGreaterThan(0)
    expect(questions.some((q) => q.contentId === t.contentId && q.kind === 'compas'), `no open compás question left for «${t.name}»`).toBe(false)
  }
  // the fabricated compás moves the windows: a voice answer given on screen that no longer fits a block is NAMED on the track, never
  // silent (and the recalculation above did not report a failure)
  const unapplied: Record<string, string[]> = {}
  report.unappliedVoice = unapplied
  for (const t of [a, b, c, d]) {
    const notes = ((after.tracks as (Row & { padNotes?: string[] })[]).find((x) => x.contentId === t.contentId)?.padNotes ?? []).filter((n) => n.includes('no se aplicó'))
    if (!notes.length) continue
    unapplied[t.name] = notes
    for (const zone of ['escribir', 'revisar'] as const) {
      await openZone(page, zone)
      await search(page, t.name.trim())
      const row = rows(page).filter({ hasText: t.name.trim() }).first()
      if (!(await row.count())) continue
      await row.click(); await settle(page, 700)
      await expect(page.locator('[data-pad-note]', { hasText: 'no se aplicó' }).first(), `«${t.name}»: the unapplied voice answer is on screen`).toBeVisible()
      await page.screenshot({ path: 'C:/phc/unapplied_voice.png', fullPage: true })
      break
    }
  }
  expect(await w.check()).toEqual([])
  report.compasAnswers = out
  flush()
  restoreDecisions()
})

test('Dudas · grilla: its own look («Se arregla en Rekordbox»), the first beat said, «Corregí la grilla» re-reads and closes it', async ({ page }) => {
  restoreDecisions()
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const t = ((await apiJson(page, 'review-list')).tracks as Row[]).find((x) => x.status === 'vigente' && x.hasGrid && x.contentId && x.proposedCues > 0)
  expect(t, 'a vigente track to fabricate the offset on').toBeTruthy()
  expect(fabricate('gridoffset', (t as Row).contentId).ok).toBe(true)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' }) // questions are fetched once at mount
  await openReview(page)
  const card = await openQuestion(page, (t as Row).name, 'grilla')
  await expect(card.locator('[data-grid-outside]')).toContainText('Se arregla en Rekordbox')
  await expect(card.locator('[data-question-text]').first()).toContainText('115 ms')
  await expect(card.locator('[data-grid-proposed]')).toContainText('0:00,000')
  await expect(card.locator('button[data-answer="fix_grid"]')).toContainText(/Corregí la grilla en Rekordbox/)
  await expect(card.locator('button[data-answer="close"]'), 'there is no way to dismiss it inside PHA').toHaveCount(0)
  await page.screenshot({ path: 'C:/phc/grilla_card.png', fullPage: true })
  const r = await answerOnce(page, w, 'grilla', 'fix_grid', t as Row, 'fix_grid')
  const after = (await apiJson(page, 'question-list')).questions as Q[]
  expect(after.some((q) => q.contentId === (t as Row).contentId && q.kind === 'grilla'), 'the question closed: the recomputed plan no longer shows the offset').toBe(false)
  expect(String(r.notice), 'the result line says the grid was measured again and is fine').toMatch(/quedó bien/)
  expect(await w.check()).toEqual([])
  restoreDecisions()
})

test('Quitar / Devolver a cue: the plan really changes, stays changed after reloading, and comes back', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  const list = await apiJson(page, 'review-list')
  const track = (list.tracks as { contentId: string; name: string; key: string; status: string; inRekordbox: boolean; proposedCues: number }[])
    .find((t) => t.status === 'vigente' && t.inRekordbox && t.proposedCues >= 4)
  expect(track, 'a track with a current plan and several cues').toBeTruthy()
  /** what the server would write: the cue positions of the plan, not what the screen claims */
  const planned = async (): Promise<number[]> => {
    const res = await page.request.post(`${BASE}/api/rekordbox-review/preview`, { data: { key: track!.key } })
    return ((await res.json()).after as { analyzer_ms: number }[]).map((c) => Math.round(c.analyzer_ms))
  }
  const before = await planned()
  const openCues = async (): Promise<void> => {
    await openTrackAnywhere(page, track!.name)
    await page.locator('[data-cues-panel-open]').click()
    await expect(page.locator('[data-cue-table] [data-cue-row]')).not.toHaveCount(0, { timeout: 120_000 })
  }
  await openCues()
  const row = page.locator('[data-cue-row]').filter({ has: page.locator('[data-cue-delete]') }).nth(1)
  const at = Number(await row.getAttribute('data-cue-row'))
  await row.locator('[data-cue-delete]').click()
  await expect(page.locator(`[data-deleted-cue="${at}"]`), 'listed as removed').toBeVisible({ timeout: 300_000 })
  expect(await planned(), 'the plan no longer has that cue').toEqual(before.filter((ms) => ms !== at))
  expectPersists(track!.contentId, 'cue removed')
  expect(await planned()).toEqual(before.filter((ms) => ms !== at))
  await page.reload({ waitUntil: 'domcontentloaded' })
  await openReview(page)
  await openCues()
  await expect(page.locator(`[data-deleted-cue="${at}"]`)).toBeVisible()
  await expect(page.locator(`[data-cue-row="${at}"]`)).toHaveCount(0)
  await page.locator(`[data-deleted-cue="${at}"] [data-cue-undelete]`).click()
  await expect(page.locator(`[data-cue-row="${at}"]`), 'back in the plan').toBeVisible({ timeout: 300_000 })
  expect(await planned()).toEqual(before)
  expectPersists(track!.contentId, 'cue given back')
  expect(await planned()).toEqual(before)
  const issues = await w.check()
  expect(issues, issues.join(' | ')).toEqual([])
})

test('«Qué decidió PHA»: real reasons on tracks where PHA replaced or compressed something', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  const found: Record<string, string> = {}
  for (const z of ['avisos', 'escribir', 'revisar'] as const) {
    await openZone(page, z)
    const n = Math.min(await rows(page).count(), 60)
    if (Object.keys(found).length >= 3) break
    for (let i = 0; i < n; i++) {
      await rows(page).nth(i).click(); await settle(page, 300)
      const toggle = page.locator('[data-pha-toggle]').first()
      await toggle.waitFor({ timeout: 4000 }).catch(() => undefined) // the preview loads after the row opens
      if (!(await toggle.count())) continue
      if ((await page.locator('[data-pha-note]').count()) === 0) await toggle.click().catch(() => undefined)
      for (const note of await page.locator('[data-pha-note]').all()) {
        const kind = (await note.getAttribute('data-pha-note')) ?? '?'
        found[kind] ??= (await note.innerText()).trim()
      }
    }
  }
  report.phaDecided = found
  expect(Object.keys(found).length, 'at least one real «Qué decidió PHA» note exists in the sandbox library').toBeGreaterThan(0)
  for (const [k, text] of Object.entries(found)) expect(text.length, `note ${k} has a real reason`).toBeGreaterThan(25)
  expect(await w.check()).toEqual([])
  flush()
})

const SHOTS = 'C:/Users/mateh/AppData/Local/Temp/claude/06672e25b4987047/dde032d9-cad7-4297-bf66-3b7abf22cb3d/scratchpad/shots'

test('Secciones: a DRAFT until «Guardar secciones»; marked from the player, order-checked live, "No tiene" (N), unsaved-marks warning, saved together', async ({ page }) => {
  restoreDecisions()
  mkdirSync(SHOTS, { recursive: true })
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const list = await apiJson(page, 'review-list')
  const candidates = (list.tracks as Array<Row & { sectionsState?: string }>).filter((r) => r.status === 'vigente' && r.hasGrid && r.contentId && r.sectionsState === 'sin_marcar')
  expect(candidates.length, 'the sandbox library has tracks with no sections marked').toBeGreaterThan(1)
  await nav(page, 'Preparar').click(); await waitLoaded(page)
  await openZone(page, 'revisar')
  // a track with nothing to review is in no zone: Secciones is reached through «Marcar secciones», which opens the first unmarked track
  await page.locator('[data-sections-session]').click()
  await settle(page, 900)
  const openName = (await page.locator('[data-track-name]').first().innerText()).trim()
  const first = candidates.find((c) => openName.includes(c.name.trim())) ?? (candidates[0] as Row)
  expect(first, `the track opened by «Marcar secciones» («${openName}») is one with no sections marked`).toBeTruthy()
  await expect(page.locator('[data-rail="detail"]')).toBeVisible({ timeout: 60_000 })
  if (!(await page.locator('[data-sections-panel]').count())) await page.locator('[data-sections-toggle]').click()
  await expect(page.locator('[data-sections-panel]')).toBeVisible()
  await expect(page.locator('[data-rail="detail"]'), 'the same waveform stays on screen').toBeVisible()
  await expect(page.locator('[data-rail="overview"]')).toBeVisible()
  const slot = (tipo: string): Locator => page.locator(`[data-section-slot="${tipo}"]`)
  const value = async (tipo: string): Promise<string> => (await slot(tipo).locator('[data-section-value]').innerText()).trim()
  await expect(slot('intro_buildup').locator('button', { hasText: /^Marcar acá/ }), 'the 8-bar blocks have loaded').toBeEnabled({ timeout: 90_000 })
  for (const t of ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro']) expect(await value(t)).toBe('sin marcar')
  // the player must have the audio (a duration), or the keyboard jumps have nowhere to go
  await page.waitForFunction(() => { const m = [...document.body.innerText.matchAll(/(\d+:\d{2}) \/ (\d+:\d{2})/g)]; return m.length > 0 && m.every((x) => x[2] !== '0:00') }, null, { timeout: 180_000 })
  report.playerText = ((await page.locator('main').innerText()).match(/\d+:\d{2} \/ \d+:\d{2}/g) ?? []).join(' | '); flush()
  const save = page.locator('[data-sections-save]')
  await expect(save).toContainText('Guardar secciones')
  await expect(save, 'nothing can be saved with 4 slots undecided').toBeDisabled()
  await page.locator('[data-rail="overview"]').click({ position: { x: 300, y: 20 } })
  await page.waitForTimeout(500)
  for (const t of ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro']) expect(await value(t), 'an overview click does not mark').toBe('sin marcar')

  const jump = async (key: 'ArrowLeft' | 'ArrowRight', n: number): Promise<void> => { for (let i = 0; i < n; i++) { await page.keyboard.press(key); await page.waitForTimeout(40) } }
  // where the jumps land depends on the track: a mark can also fall close to another one, and then the screen asks first
  const mark = async (key: '2' | '3'): Promise<void> => {
    await page.keyboard.press(key)
    await page.waitForTimeout(300)
    const yes = page.locator('[data-section-confirm-yes]')
    if (await yes.count()) await yes.click()
  }
  await page.keyboard.press('1')
  await expect(page.locator('[data-section-landed]')).toContainText(/quedó en \d+:\d{2}.*compás \d+/)
  const v1 = await value('intro_buildup')
  expect(v1).toMatch(/^\d+:\d{2} \(compás \d+\)$/)
  await expect(page.locator('[data-sections-draft]'), 'marks are a draft until saved').toBeVisible()
  // leaving with unsaved marks asks first: dismiss it (stay), the marks survive
  let asked = ''
  page.once('dialog', (d) => { asked = d.message(); void d.dismiss() })
  await search(page, '') // the list showed only the searched track
  await rows(page).filter({ hasNotText: first.name.trim() }).first().click()
  await page.waitForTimeout(500)
  expect(asked, 'a warning about the unsaved marks').toMatch(/sin guardar/)
  expect(await value('intro_buildup'), 'dismissing keeps the draft').toBe(v1)
  // every other way of taking the track off the screen asks too: another zone, a pill of a zone, another tab, another
  // section of the app, ending the marking session
  for (const [what, leave] of [
    ['another zone', () => zoneCard(page, 'escribir').click()],
    // a pill of a zone exists only while some track has an aviso: that depends on what earlier tests left, so no pill, no path
    ...((await page.locator('[data-zone-aviso]').count()) ? [['a zone pill', () => page.locator('[data-zone-aviso]').first().click()]] : []),
    ['the «Sin analizar» tab', () => page.locator('main button', { hasText: /^Sin analizar$/ }).click()],
    ['the menu', () => nav(page, 'Biblioteca').click()],
    ['ending the session', () => page.locator('[data-sections-session]').click()],
  ] as Array<[string, () => Promise<void>]>) {
    asked = ''
    page.once('dialog', (d) => { asked = d.message(); void d.dismiss() })
    await leave()
    await page.waitForTimeout(300)
    expect(asked, `${what}: a warning about the unsaved marks`).toMatch(/sin guardar/)
    expect(await value('intro_buildup'), `${what}: dismissing keeps the draft`).toBe(v1)
  }
  asked = ''
  await zoneCard(page, 'revisar').click(); await nav(page, 'Preparar').click() // where we already are: nothing to ask
  expect(asked).toBe('')
  await page.locator('[data-rail="overview"]').click({ position: { x: 200, y: 20 } }) // give the keyboard back to the player
  await page.waitForTimeout(400)
  await jump('ArrowRight', 8)
  await mark('2')
  const v2 = await value('buildup_main')
  expect(v2).not.toBe(v1)
  // a mark on top of another one asks first, and Esc leaves the slot as it was
  await page.keyboard.press('3')
  await expect(page.locator('[data-section-confirm]')).toContainText('Quedan muy juntas')
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-section-confirm]')).toHaveCount(0)
  expect(await value('main_builddown'), 'not marked until confirmed').toBe('sin marcar')
  await jump('ArrowLeft', 4)
  await mark('3')
  await expect(slot('main_builddown').locator('[data-section-error]')).toContainText(/Tiene que ir después de «[^»]+»/)
  await expect(save).toBeDisabled()
  await jump('ArrowRight', 8)
  await mark('3')
  await expect(slot('main_builddown').locator('[data-section-error]')).toHaveCount(0)
  // "No tiene" (N) is a valid decision for the last transition
  await slot('builddown_outro').locator('[data-section-value]').click() // N acts on the SELECTED transition
  await page.keyboard.press('n')
  expect(await value('builddown_outro'), 'N = this transition does not exist in the track').toMatch(/no la tiene/i)
  await expect(save, 'all four decided and in order: saveable').toBeEnabled()
  await page.screenshot({ path: `${SHOTS}/sections-ready.png` })
  await save.click()
  await expect(page.locator('[data-sections-result]')).toContainText(/Listo\.|Quedan \d+ pregunta|recalculado/, { timeout: 600_000 })
  expect(await page.locator('[data-sections-result]').innerText()).not.toMatch(/no se pudo/i)
  const after = ((await apiJson(page, 'review-list')).tracks as Array<Row & { sectionsState?: string }>).find((r) => r.contentId === first.contentId)
  expect(after?.sectionsState, 'the four decisions were stored').toBe('completas')
  expect(after?.status, 'recalculated at once, never left desactualizado').not.toBe('desactualizado')
  const slots = async (): Promise<Array<{ status: string; ms: number | null }>> => ((await (await page.request.post(`${BASE}/api/rekordbox-review/preview`, { data: { key: (after as unknown as { key: string }).key } })).json()) as { sections: { slots: Array<{ status: string; ms: number | null }> } }).sections.slots
  const savedSlots = await slots()
  expect(savedSlots.map((s) => s.status)).toEqual(['marcado', 'marcado', 'marcado', 'no_existe'])
  expect([...savedSlots.slice(0, 3).map((s) => s.ms as number)].sort((x, y) => x - y), 'saved in order').toEqual(savedSlots.slice(0, 3).map((s) => s.ms))
  expectPersists(first.contentId, 'sections saved')
  expect(await slots()).toEqual(savedSlots)
  report.sections2 = { first: first.name, sectionsStateAfter: after?.sectionsState, statusAfter: after?.status }
  expect(await w.check()).toEqual([])
  restoreDecisions()
  flush()
})

test('Voz · a group of adjacent stretches answered at once: every stretch takes the answer, also after computing again', async ({ page }) => {
  restoreDecisions()
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const qs = (await apiJson(page, 'question-list')).questions as Array<Q & { quadrature?: number }>
  const byId = new Map(((await apiJson(page, 'review-list')).tracks as Row[]).map((r) => [r.contentId, r]))
  const voz = (id: string): number[] => qs.filter((q) => q.kind === 'voz' && q.contentId === id).map((q) => q.quadrature as number)
  const id = [...byId.keys()].find((k) => { const v = voz(k); return v.length > 1 && v[1] === (v[0] as number) + 1 })
  expect(id, 'a track whose first voice question has an adjacent one').toBeTruthy()
  const t = byId.get(id as string) as Row
  const before = decisionsOf(t.contentId).length
  await openReview(page)
  await answerOnce(page, w, 'voz', 'si', t, 'si')
  expect(decisionsOf(t.contentId).slice(before).filter((d) => d.kind === 'voz').length, 'one stored answer per stretch of the group').toBeGreaterThan(1)
  restoreDecisions()
  flush()
})

test('Escribir, Deshacer la escritura and «Tomar mi cambio»: what Rekordbox (the sandbox copy) holds is what the plan says', async ({ page }) => {
  restoreDecisions()
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  const openDialog = async (): Promise<string> => {
    await openZone(page, 'escribir')
    await search(page, '')
    await page.locator('[data-write-all]').click()
    await page.locator('[data-write-stage="uno"]').click()
    return (await page.locator('[data-write-list] li').first().innerText()).split('\n')[0]!.trim()
  }
  const name = await openDialog()
  await page.locator('main button, [role="dialog"] button', { hasText: /^Cancelar$/ }).first().click()
  const t = ((await apiJson(page, 'review-list')).tracks as Array<Row & { key: string }>).find((r) => name.replace(/\s+/g, ' ').includes(r.name.trim().replace(/\s+/g, ' '))) as Row & { key: string }
  expect(t, `the track named in the dialog («${name}»)`).toBeTruthy()
  // four section marks on 16-beat steps from the plan's own origin, so no question opens and the track stays writable
  const grid = (readJson(join(SANDBOX, 'data', 'harm_grid_cache', `${t.contentId}.json`)) as { grid: Array<{ time_ms: number }> }).grid
  const origin = planOf(t.contentId)?.unified_phase?.origin ?? 0
  const at = (beats: number): number => (grid[origin + beats] as { time_ms: number }).time_ms / 1000
  const tipos = ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro']
  const saved = await page.request.post(`${BASE}/api/rekordbox-review/decision`, { timeout: 600_000, data: { kind: 'secciones', contentId: t.contentId, items: tipos.map((tipo, i) => ({ tipo, answer: 'marcado', seconds: at(64 * (i + 1)) })) } })
  expect(saved.ok(), await saved.text()).toBe(true)
  type Live = { memory: number[]; hot: Record<string, number> }
  const live = (): Live => fabricate('livecues', t.contentId) as unknown as Live
  const inRekordbox = (label: string): void => {
    const l = live()
    for (const c of (planOf(t.contentId) as Plan).projected_cues) expect(l.memory.some((ms) => Math.abs(ms - c.start_seconds * 1000) <= 50), `${label}: memory cue at ${c.start_seconds.toFixed(2)} s is in Rekordbox`).toBe(true)
    expect(Math.abs((l.hot['2'] ?? -1e9) - at(64) * 1000), `${label}: hot cue B on the Build Up mark`).toBeLessThanOrEqual(50)
  }
  const write = async (): Promise<void> => {
    await page.reload({ waitUntil: 'domcontentloaded' })
    await openReview(page)
    expect(await openDialog()).toBe(name)
    await page.locator('[data-write-backup]').check()
    const done = page.waitForResponse((r) => r.url().includes('/api/rekordbox-review/write') && !!r.request().postDataJSON()?.confirm, { timeout: 600_000 })
    await page.locator('[data-write-confirm]').click()
    expect((await done).ok()).toBe(true)
  }
  const original = live()
  await write()
  inRekordbox('written')
  expectPersists(t.contentId, 'written')
  inRekordbox('written, computed again')

  await page.reload({ waitUntil: 'domcontentloaded' })
  await openReview(page)
  await openZone(page, 'escribir')
  await page.locator('[data-undo-write-open]').click()
  await page.getByRole('dialog', { name: 'Deshacer la última escritura' }).getByRole('button', { name: 'Cancelar' }).click() // asking and thinking better of it
  await expect(page.locator('[data-undo-write-confirm]')).toHaveCount(0)
  await page.locator('[data-undo-write-open]').click()
  const undone = page.waitForResponse((r) => r.url().includes('/api/rekordbox-review/undo-write'), { timeout: 600_000 })
  await page.locator('[data-undo-write-confirm]').click()
  expect((await undone).ok()).toBe(true)
  expect(live(), 'undone: Rekordbox holds what it held before writing').toEqual(original)

  // the user moves the Build Up hot cue 8 bars later in Rekordbox; «Tomar mi cambio» makes that the mark
  await write()
  const moved = Math.round(at(96) * 1000)
  expect(fabricate('movehotcue', t.contentId, 'B', String(moved)).ok).toBe(true)
  await page.reload({ waitUntil: 'domcontentloaded' })
  await openReview(page)
  await openTrackAnywhere(page, t.name)
  await page.locator('[data-take-hotcue]').click()
  await expect(page.locator('[data-take-hotcue-result]')).toContainText('nueva marca', { timeout: 600_000 })
  const mark = async (): Promise<number> => ((await (await page.request.post(`${BASE}/api/rekordbox-review/preview`, { data: { key: t.key } })).json()) as { sections: { slots: Array<{ ms: number }> } }).sections.slots[0]!.ms
  expect(Math.abs((await mark()) - moved), 'the mark is where the hot cue was moved to').toBeLessThanOrEqual(50)
  expectPersists(t.contentId, 'hot cue taken')
  expect(Math.abs((await mark()) - moved)).toBeLessThanOrEqual(50)
  expect(await w.check()).toEqual([])
  restoreDecisions()
  flush()
})

// ---- the two colour games (Entrenamiento 5 and 6): every control has an effect --------------------------------------
const WHEEL = ['RED', 'ORANGE', 'YELLOW', 'AQUAMARINE', 'BLUE', 'PURPLE']
type ColorGame = { title: string; right: (page: Page, base: string) => Promise<void>; wrong: (page: Page, base: string) => Promise<void> }
const button = (page: Page, name: string): Locator => page.getByRole('button', { name, exact: true })
const option = (page: Page, name: string): Locator => page.locator(`button[data-option="${name}"]`)
const COLOR_GAMES: ColorGame[] = [
  {
    title: 'Qué significa el color',
    right: async (page, base) => { await option(page, base).click(); await expect(option(page, base)).toHaveAttribute('aria-pressed', 'true') },
    wrong: async (page, base) => { await page.locator(`button[data-option]:not([data-option="${base}"])`).first().click() },
  },
  {
    title: 'Colores compatibles',
    right: async (page, base) => {
      const at = WHEEL.indexOf(base)
      expect(at, `${base} is one of the six arcs`).toBeGreaterThanOrEqual(0)
      await expect(page.locator('button[data-option]')).toHaveCount(6)
      // a second click unmarks: the mark is a toggle
      await option(page, base).click(); await option(page, base).click()
      await expect(option(page, base)).toHaveAttribute('aria-pressed', 'false')
      for (const d of [0, 1, 5]) await option(page, WHEEL[(at + d) % 6]!).click()
    },
    wrong: async (page, base) => { await option(page, WHEEL[(WHEEL.indexOf(base) + 3) % 6]!).click() },
  },
]
for (const game of COLOR_GAMES) {
  test(`Entrenamiento · «${game.title}»: setup, right and wrong answers, lives, time out, record, back to the menu`, async ({ page }) => {
    const w = watch(page)
    await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
    await page.evaluate(() => { for (const k of Object.keys(localStorage)) if (k.startsWith('mixtrainer.color')) localStorage.removeItem(k) })
    await nav(page, 'Entrenamiento').click()
    await page.locator('button', { hasText: game.title }).click()
    await expect(page.locator('[data-glossary]')).toBeVisible()
    const swatch = async (): Promise<string> => (await page.locator('[data-swatch]').getAttribute('data-swatch'))!
    const streak = page.locator('[data-streak]')
    const lives = page.locator('[data-lives]')
    const confirm = button(page, 'CONFIRMAR')
    const answer = async (right: boolean): Promise<string> => {
      await expect(confirm).toBeEnabled({ timeout: 5000 })
      const base = await swatch()
      await (right ? game.right : game.wrong)(page, base)
      await confirm.click()
      return base
    }

    // no time limit, 3 lives
    await button(page, 'Sin límite').click(); await button(page, '3').click(); await button(page, 'EMPEZAR').click()
    await expect(page.locator('[data-glossary]'), 'the answers are not on screen while playing').toHaveCount(0)
    await expect(page.getByText(/^\d+\.\ds$/)).toHaveCount(0)
    await expect(lives).toHaveAttribute('data-lives', '3')
    const first = await answer(true)
    await expect(streak).toHaveText('1')
    if (game.title === 'Colores compatibles') {
      await expect(page.locator('button[data-option]', { hasText: /^Compatible ·/ })).toHaveCount(3)
      await expect(page.locator('button[data-option]', { hasText: /^No compatible ·/ })).toHaveCount(3)
    }
    await expect(confirm).toBeEnabled({ timeout: 5000 })
    expect(await swatch(), 'the next question is another colour').not.toBe(first)
    await answer(false)
    await expect(streak).toHaveText('0')
    await expect(lives).toHaveAttribute('data-lives', '2')

    // leaving and coming back keeps what was chosen and the record; no lives limit = no hearts
    await button(page, 'Salir del ejercicio').click()
    await page.locator('button', { hasText: game.title }).click()
    await expect(page.getByText('Mejor racha: 1')).toBeVisible()
    await button(page, 'EMPEZAR').click()
    await expect(lives).toHaveAttribute('data-lives', '3')
    await expect(page.getByText(/^\d+\.\ds$/)).toHaveCount(0)
    await button(page, 'Salir del ejercicio').click()
    await page.locator('button', { hasText: game.title }).click()
    await button(page, 'Ilimitado').click(); await button(page, 'EMPEZAR').click()
    await expect(lives).toHaveCount(0)
    await answer(false)
    await expect(confirm).toBeEnabled({ timeout: 5000 })

    // 1 life and 5 seconds: not answering ends the game
    await button(page, 'Salir del ejercicio').click()
    await page.locator('button', { hasText: game.title }).click()
    await button(page, '1').click(); await button(page, '5s').click(); await button(page, 'EMPEZAR').click()
    await expect(page.getByText(/^\d+\.\ds$/)).toBeVisible()
    await expect(page.getByText('¡Se acabó el tiempo!')).toBeVisible({ timeout: 8000 })
    await expect(page.getByText('FIN DEL JUEGO')).toBeVisible({ timeout: 5000 })
    await button(page, 'JUGAR DE NUEVO').click()
    await expect(lives).toHaveAttribute('data-lives', '1')
    await answer(false)
    await expect(page.getByText('FIN DEL JUEGO')).toBeVisible({ timeout: 5000 })
    await button(page, 'CONFIGURACIÓN').click()
    await expect(page.locator('[data-glossary]')).toBeVisible()

    await button(page, 'Salir del ejercicio').click()
    await expect(page.getByRole('heading', { name: 'Entrenamiento' })).toBeVisible()
    expect(await w.check()).toEqual([])
  })
}

// ---- «Planificar una mezcla» and its section editor: every control has an effect ------------------------------------
/** Clicks a waveform overview at a fraction of its width. */
const clickAt = async (canvas: Locator, frac: number): Promise<void> => {
  await expect(canvas).toBeVisible({ timeout: 60_000 })
  const box = (await canvas.boundingBox())!
  await canvas.click({ position: { x: box.width * frac, y: box.height / 2 } })
}

test('Entrenamiento · «Planificar una mezcla»: every step, the booth, the memory test and the result', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await page.evaluate(() => localStorage.removeItem('mixtrainer.fullMixPlanning.guidance'))
  await nav(page, 'Entrenamiento').click()
  await page.locator('button', { hasText: 'Planificar una mezcla' }).click()
  const [a, b] = [page.locator('select').nth(0), page.locator('select').nth(1)]
  await expect(a).toBeVisible({ timeout: 120_000 })
  // two tracks of the current library, both with a plan, so both show cues
  const ids = await a.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
  const withCues: string[] = []
  for (const id of ids) {
    const body = (await (await page.request.get(`${BASE}/api/pha-analysis/memory-cues?trackId=${id}`)).json()) as { exists: boolean }
    if (body.exists) withCues.push(id)
    if (withCues.length === 2) break
  }
  expect(withCues.length, 'two tracks with a plan').toBe(2)
  await a.selectOption(withCues[0]!); await b.selectOption(withCues[1]!)
  await button(page, 'Empezar').click()
  const cuesToggle = page.getByRole('checkbox', { name: 'Mostrar memory cues' })
  await expect(cuesToggle).toBeChecked()
  await button(page, 'Empezar').click()

  const canvas = (i: number): Locator => page.locator('canvas').nth(i)
  const legend = page.locator('[data-cue-legend]')
  await expect(page.getByRole('heading', { name: 'Marcá los Pivot' })).toBeVisible({ timeout: 120_000 })
  await expect(legend).toContainText('G/D · Em/Bm')
  const confirmPivot = button(page, 'Confirmar Pivot')
  await expect(confirmPivot).toBeDisabled()
  await clickAt(canvas(1), 0.4); await clickAt(canvas(3), 0.3)
  await confirmPivot.click()

  await button(page, '← Volver').click()
  await expect(page.getByRole('heading', { name: 'Marcá los Pivot' })).toBeVisible()
  await confirmPivot.click()
  const send = button(page, 'ENVIAR')
  await expect(send).toBeDisabled()
  await clickAt(canvas(1), 0.2)
  await page.locator('input[type="number"]').fill('4')
  await send.click()
  await expect(page.getByText('Punto de Play:')).toBeVisible()
  await expect(page.getByText('Cuadraturas declaradas:')).toBeVisible()
  await button(page, 'Seguir con el cierre').click()
  const close = page.getByRole('button', { name: /^Confirmar el cierre de A/ })
  await expect(close).toBeDisabled()
  await clickAt(canvas(3), 0.8)
  await close.click()

  // the booth
  await expect(page.getByText('Armá la mezcla')).toBeVisible()
  await expect(legend).toBeVisible()
  const next = page.getByRole('button', { name: 'Seguir →' })
  await expect(next).toBeDisabled()
  const add = page.getByTitle('Agregar sección')
  const tag = (n: string, side: number): Locator => page.getByText(n, { exact: true }).nth(side)
  const structure = page.getByText(/^A [\d.]+Q · B [\d.]+Q —/)
  await add.nth(0).click(); await add.nth(1).click()
  await expect(structure).toContainText('A 1Q · B 1Q — COINCIDEN')
  await page.getByRole('button', { name: '▷' }).nth(1).click() // section A (the first ▷ is PRE/POST)
  await expect(structure).toContainText('A 2Q · B 1Q — DIFERENCIA 1Q')
  await page.getByRole('button', { name: '◁' }).nth(1).click() // section A: back to 1Q
  await expect(structure).toContainText('A 1Q · B 1Q')
  await page.getByRole('button', { name: '8', exact: true }).nth(1).click() // loop of 8 beats on B
  await expect(structure).toContainText('B 1.25Q')
  await page.getByRole('button', { name: '4', exact: true }).nth(1).click()
  await expect(structure).toContainText('B 1.125Q')
  await tag('S1', 0).click(); await tag('S1', 1).click()
  const link = page.getByRole('button', { name: 'A·S1 → B·S1' })
  await expect(link).toBeVisible()
  await link.click()
  await expect(link).toHaveCount(0)
  await tag('S1', 0).click(); await tag('S1', 1).click()
  await add.nth(0).click()
  await expect(page.getByTitle('Quitar sección')).toHaveCount(3)
  await page.getByTitle('Quitar sección').nth(1).click()
  await expect(page.getByTitle('Quitar sección')).toHaveCount(2)
  await page.getByTitle('Cambiar entre PRE y POST').nth(1).click()
  await expect(page.getByTitle('Quitar sección')).toHaveCount(0)
  await add.nth(0).click(); await add.nth(1).click()
  await expect(next).toBeEnabled()
  await button(page, 'Cambiar la marca de Play (track A)').click()
  await button(page, '← Volver').click()
  await expect(page.getByText('Armá la mezcla')).toBeVisible()
  await next.click()

  await expect(page.getByRole('heading', { name: 'Plan completo' })).toBeVisible()
  await button(page, '← Volver').click()
  await expect(page.getByText('Armá la mezcla')).toBeVisible()
  await next.click()
  await button(page, 'Empezar la prueba de memoria').click()
  await expect(page.locator('canvas'), 'the memory test has no waveforms').toHaveCount(0)
  await expect(legend).toHaveCount(0)
  const addStep = page.getByRole('button', { name: '+ Agregar paso de mezcla' })
  await addStep.nth(0).click()
  await button(page, 'Terminar la prueba de memoria').click()
  await expect(page.getByText(/tiene que ser un entero positivo/)).toBeVisible()
  await button(page, '+ agregar sección A').click()
  await expect(page.getByPlaceholder('#')).toHaveCount(3)
  await page.getByRole('button', { name: '×' }).nth(1).click()
  await expect(page.getByPlaceholder('#')).toHaveCount(2)
  await page.getByPlaceholder('#').nth(0).fill('1'); await page.getByPlaceholder('Q').nth(0).fill('1')
  await page.getByPlaceholder('#').nth(1).fill('1'); await page.getByPlaceholder('Q').nth(1).fill('2')
  await button(page, '+ Agregar loop').click()
  await button(page, 'Quitar loop').click()
  await expect(page.getByText('Sin extensión')).toBeVisible()
  await addStep.nth(1).click()
  await button(page, 'Quitar paso').nth(1).click()
  await expect(button(page, 'Quitar paso')).toHaveCount(1)
  await button(page, '← Volver').click()
  await button(page, 'Seguir la prueba de memoria').click()
  await expect(page.getByPlaceholder('Q').nth(1), 'the draft is kept').toHaveValue('2')
  await button(page, 'Terminar la prueba de memoria').click()
  await expect(page.getByRole('heading', { name: 'PRECISIÓN DE LA MEMORIA' })).toBeVisible()
  await expect(page.getByText('La duración es distinta')).toBeVisible()
  await button(page, '← Volver').click()
  await button(page, 'Ir a la validación final').click()
  await expect(page.getByRole('heading', { name: 'VALIDACIÓN DEL PLAN' })).toBeVisible()
  await button(page, 'Volver al menú').click()
  await expect(a).toBeVisible()

  // without the cue guidance there is no cue legend (and no cue on the waveforms)
  await button(page, 'Empezar').click()
  await cuesToggle.uncheck()
  await button(page, 'Empezar').click()
  await expect(page.getByRole('heading', { name: 'Marcá los Pivot' })).toBeVisible({ timeout: 120_000 })
  await expect(legend).toHaveCount(0)
  expect(await w.check()).toEqual([])
})

// The section editor SAVES (a ground-truth file per track, and the track registry notes it). Keep what the sandbox had,
// start with no saved sections whatever an earlier run left, and give the returned function to put everything back.
function setAsideSavedSections(): () => void {
  if (!existsSync(join(SANDBOX, '.gate_sandbox'))) throw new Error(`${SANDBOX} is not a sandbox: refusing to touch its files`)
  const data = join(SANDBOX, 'data')
  const analysis = join(data, 'new_library_analysis')
  const folders = new Set(readdirSync(analysis))
  const sectionFiles = (): string[] => readdirSync(analysis)
    .flatMap((t) => ['section_ground_truth.json', 'section_ground_truth.json.bak'].map((f) => join(analysis, t, f)))
    .filter((f) => existsSync(f))
  const kept = new Map([...sectionFiles(), ...['track_registry.json', 'track_registry.json.bak'].map((f) => join(data, f)).filter((f) => existsSync(f))]
    .map((f) => [f, readFileSync(f)] as const))
  for (const f of sectionFiles()) rmSync(f)
  return () => {
    for (const f of sectionFiles()) rmSync(f)
    for (const [f, bytes] of kept) writeFileSync(f, bytes)
    for (const t of readdirSync(analysis)) if (!folders.has(t)) rmSync(join(analysis, t), { recursive: true })
  }
}

test('Biblioteca · section editor of «Planificar una mezcla»: real waveform, add, move, delete and save', async ({ page }) => {
  const restore = setAsideSavedSections()
  try {
    const w = watch(page)
    await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
    await nav(page, 'Biblioteca').click()
    await page.locator('[data-playlist-rail] button', { hasText: 'Warm' }).click({ timeout: 90_000 })
    await rows(page).first().click({ timeout: 120_000 })
    const open = button(page, 'Secciones para «Planificar una mezcla»')
    await open.click()
    const canvas = page.locator('[data-section-waveform] canvas').last()
    await expect(canvas).toBeVisible({ timeout: 120_000 })
    const limits = page.getByText(/^Límites \(\d+\)$/i)
    const before = Number((await limits.innerText()).match(/\d+/)![0])
    expect(before, 'the track starts without sections').toBe(0)
    const addLimit = button(page, 'Agregar límite')
    await expect(addLimit).toBeDisabled()
    // only whole quadratures, so that every resulting section has a valid length
    const pickWhole = async (frac: number): Promise<void> => {
      for (let f = frac; f < frac + 0.1; f += 0.006) {
        await clickAt(canvas, f)
        if (/^Q\d+$/.test((await page.locator('[data-pending]').innerText()).trim())) return
      }
      throw new Error(`no whole quadrature near ${frac}`)
    }
    await pickWhole(0.2); await addLimit.click()
    await pickWhole(0.6); await addLimit.click()
    await expect(limits).toContainText('(2)')
    await expect(page.getByText(/SECCIÓN 1/)).toBeVisible()
    const row = page.locator('div[style*="cursor: pointer"]', { hasText: /^Q\d+(\.5)?$/ })
    const second = await row.nth(1).innerText()
    await row.nth(1).click()
    await pickWhole(0.8)
    await button(page, 'Mover el elegido a la marca').click()
    await expect(row.nth(1)).not.toHaveText(second)
    await button(page, 'Borrar el elegido').click()
    await expect(limits).toContainText('(1)')
    await pickWhole(0.4); await addLimit.click()
    await button(page, 'Guardar').click()
    await expect(page.getByText(/Guardado \(versión 1\)/)).toBeVisible({ timeout: 60_000 })
    await button(page, '← Volver a Biblioteca').click()
    await rows(page).first().click()
    await open.click()
    await expect(limits, 'saved on disk').toContainText('(2)', { timeout: 120_000 })
    expect(await w.check()).toEqual([])
  } finally {
    restore()
  }
})

test('COVERAGE: every kind of question and every option the BACKEND declares was exercised with a real click', async ({ request }) => {
  const declared = (await (await request.get(`${BASE}/api/rekordbox-review/question-list`)).json()) as { optionsByKind: Record<string, string[]> }
  const kinds = Object.keys(declared.optionsByKind).sort()
  expect(kinds, 'the backend declares exactly the kinds the app knows (DUDA_KINDS): a new kind needs a case here').toEqual([...DUDA_KINDS].sort())
  const handled = new Set<string>(HANDLED_OPTIONS)
  const noCase = kinds.flatMap((k) => (declared.optionsByKind[k] ?? []).filter((o) => !handled.has(o)).map((o) => `${k}:${o}`))
  const required = kinds.flatMap((k) => (declared.optionsByKind[k] ?? []).flatMap((o) => expandOption(o).map((x) => `${k}:${x}`)))
  const missing = required.filter((r) => !exercised.has(r))
  report.coverage = { declaredByBackend: declared.optionsByKind, required, exercised: [...readExercised()].sort(), missing, noCase, unknownOptions: [...unknownOptions] }
  flush()
  expect(noCase, `the backend declares options this walk has no case for (add a case, then list it in HANDLED_OPTIONS): ${noCase.join(', ')}`).toEqual([])
  expect(unknownOptions.size, `buttons on a question card that the backend does not declare: ${[...unknownOptions].join(', ')}`).toBe(0)
  expect(missing, `declared by the backend but not exercised: ${missing.join(', ')}`).toEqual([])
})
