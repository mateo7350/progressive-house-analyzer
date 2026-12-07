// Quality gate item 5: walk the real app in a real browser. Fails on ANY console error, uncaught exception, React
// error boundary, HTTP >= 400, invalid JSON from /api, failed request, or a visible contract-error notice.
//
//   (sandbox server running on :5199)   npx playwright test
import { test, expect, type Page, type Locator } from '@playwright/test'
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { DUDA_KINDS } from '../src/api/reviewSchemas'
import { join } from 'node:path'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: the walk is only allowed against the sandbox server on :5199`)
const SANDBOX = 'C:\\phc\\gate'
const DECISIONS = join(SANDBOX, 'data', 'human_decisions')
// pristine source for every restore: the REAL data/human_decisions is only ever READ (copied into the sandbox)
const DECISIONS_BACKUP = 'C:/progressive-house-analyzer/data/human_decisions'
const REPORT = join(process.cwd(), 'e2e', 'report.json')

// ---- coverage rule (2026-11-14, for good; 2026-12-07: required options now come from the BACKEND): every KIND of Dudas
// question and every ANSWER OPTION the backend declares for it (question-list -> optionsByKind, review_questions_v1.
// QUESTION_OPTIONS) must be exercised with a real click by this file, or the last test fails. The only thing written here
// is HOW to exercise an option: if the backend declares an option this file has no case for, the last test fails by itself.
const HANDLED_OPTIONS = ['si', 'no', 'no_se_puede', 'candidate', 'fix_grid', 'shown'] as const
/** "candidate" means "pick one of the offered candidates": every question offers at most 2, so both are required. */
const expandOption = (option: string): string[] => (option === 'candidate' ? ['candidate:0', 'candidate:1'] : [option])
// persisted to a file (not memory): Playwright restarts the worker after a failed test and would lose the set
const COVERAGE_FILE = join(process.cwd(), 'e2e', 'exercised.json')
const readExercised = (): Set<string> => new Set<string>(existsSync(COVERAGE_FILE) ? (JSON.parse(readFileSync(COVERAGE_FILE, 'utf8')) as string[]) : [])
const exercised = { add: (k: string): void => { const s = readExercised(); s.add(k); writeFileSync(COVERAGE_FILE, JSON.stringify([...s])) }, has: (k: string): boolean => readExercised().has(k) }
const unknownOptions = new Set<string>()
const KNOWN_BUTTON = /^(Escuchar|Sí hay voz|No hay voz|No se puede saber)$|\banclas?\b|Corregí la grilla/
const PY_ROOT = 'C:/progressive-house-analyzer'
const sandboxEnv = { ...process.env, APPDATA: join(SANDBOX, 'appdata'), PHA_SANDBOX_DIR: SANDBOX }
const fabricate = (...args: string[]): Record<string, unknown> =>
  JSON.parse(execFileSync(`${PY_ROOT}/.venv-rekordbox-audit/Scripts/python.exe`, ['-I', join(SANDBOX, 'scripts', 'dev', 'fabricate_gate_states_v1.py'), ...args], { env: sandboxEnv, encoding: 'utf8', timeout: 120_000 }).trim().split('\n').pop() ?? '{}') as Record<string, unknown>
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
    if (r.status() >= 400) { problems.push(`HTTP ${r.status()} ${r.request().method()} ${url.slice(0, 160)}`); return }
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

const KIND_BY_LABEL: Record<string, string> = { 'Compás': 'compas', 'Frase': 'frase', 'Voz': 'voz', 'Conflicto de cue': 'cue_conflict' }
/** The kind of the question card a button belongs to, read from the card's own badge. */
const cardKindOf = (btn: Locator): Promise<string | null> => btn.evaluate((el, labels) => {
  for (let n: HTMLElement | null = el as HTMLElement; n; n = n.parentElement) {
    const badge = [...n.querySelectorAll(':scope > div > span')].map((x) => (x as HTMLElement).innerText.trim()).find((t) => t in labels)
    if (badge) return (labels as Record<string, string>)[badge] ?? null
  }
  return null
}, KIND_BY_LABEL)
/** Marks display-only kinds as seen and flags any button on a question card that the coverage table does not know. */
async function scanCards(page: Page): Promise<void> {
  const found = await page.evaluate((labels) => {
    const out: { kind: string; buttons: string[] }[] = []
    for (const badge of document.querySelectorAll('main span')) {
      const t = (badge as HTMLElement).innerText.trim()
      if (!(t in labels) || (badge as HTMLElement).style.pointerEvents !== 'none') continue
      const card = badge.parentElement?.parentElement
      if (card) out.push({ kind: (labels as Record<string, string>)[t] ?? '?', buttons: [...card.querySelectorAll('button')].map((b) => (b as HTMLElement).innerText.trim()) })
    }
    return out
  }, KIND_BY_LABEL)
  for (const c of found) {
    if (c.kind === 'cue_conflict') exercised.add('cue_conflict:shown')
    for (const b of c.buttons) if (b && !KNOWN_BUTTON.test(b)) unknownOptions.add(`${c.kind}: «${b}»`)
  }
}

const settle = async (page: Page, ms = 700): Promise<void> => {
  await page.waitForLoadState('networkidle', { timeout: 10_000 }).catch(() => { /* long polls keep the network busy */ })
  await page.waitForTimeout(ms)
}
const nav = (page: Page, label: string): Locator => page.locator('nav button', { hasText: label }).first()

async function openReview(page: Page): Promise<void> {
  await nav(page, 'Prepare').click()
  await page.locator('main button', { hasText: 'Review' }).first().click()
  // review-list is slow on the full library (~1 min): wait for it to stop saying "Actualizando"
  await page.waitForFunction(() => ![...document.querySelectorAll('main button')].some((b) => (b as HTMLElement).innerText.includes('Actualizando')), null, { timeout: 300_000 })
  // the counts of the review categories depend on the Dudas list: they show "…" until it has loaded
  await page.waitForFunction(() => !document.body.innerText.includes('Para revisar (…)'), null, { timeout: 300_000 })
  await page.waitForTimeout(1200)
}

async function chooseStatusFilter(page: Page, label: string): Promise<number> {
  const toggle = page.locator('main button', { hasText: 'Filtros' }).first()
  if ((await page.locator('main button', { hasText: new RegExp(`^${label} \\(\\d+\\)$`) }).count()) === 0) await toggle.click()
  const opt = page.locator('main button', { hasText: new RegExp(`^${label} \\(\\d+\\)$`) }).first()
  const n = Number(((await opt.innerText()).match(/\((\d+)\)/) ?? [])[1] ?? 0)
  await opt.click()
  await page.waitForTimeout(600)
  return n
}

const rows = (page: Page): Locator => page.locator('main button', { hasText: /\d+ cues/ })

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
  for (const label of ['Library', 'Discover', 'Prepare', 'Mix Trainer', 'Settings']) {
    await nav(page, label).click()
    await settle(page, 2500)
    if (label === 'Prepare') for (const sub of ['Finder', 'Pipeline']) { await page.locator('main button', { hasText: sub }).first().click(); await settle(page, 1500) }
    sections[label] = 'opened'
    const issues = await w.check()
    expect(issues, `${label}: ${issues.join(' | ')}`).toEqual([])
  }
  flush()
})

test('Prepare > Review: every track (all 213), every tab, panels and the cue list', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  const visited = new Set<string>()
  const perFilter: Record<string, number> = {}
  // the four categories of the review list PARTITION the library: every track is in exactly one of them
  for (const filter of ['Con dudas', 'Para procesar', 'Errores del sistema', 'Al día']) {
    const expected = await chooseStatusFilter(page, filter)
    const n = await rows(page).count()
    perFilter[filter] = n
    expect(Math.abs(n - expected), `${filter}: list shows ${n} rows but the filter says ${expected}`).toBeLessThanOrEqual(1)
    for (let i = 0; i < n; i++) {
      const row = rows(page).nth(i)
      const name = ((await row.innerText()).split('\n')[0] ?? `#${i}`).trim()
      await row.click()
      await settle(page, 900)
      for (const tab of ['Corregir cues', 'Dudas']) {
        const t = page.locator('main button', { hasText: new RegExp(`^${tab}`) }).first()
        if ((await t.count()) && (await t.isEnabled())) { await t.click(); await page.waitForTimeout(250) }
      }
      const back = page.locator('main button', { hasText: /^Corregir cues/ }).first()
      if ((await back.count()) && (await back.isEnabled())) await back.click()
      // the cue list panel ("⋯ Cues") and the quadrature view, when this track has a preview
      const panel = page.locator('main button', { hasText: '⋯ Cues' }).first()
      if (await panel.count()) {
        await panel.click()
        await page.waitForTimeout(200)
        const table = page.locator('button', { hasText: /Ajustar un cue en particular|Cues del track/ }).first()
        if (await table.count()) await table.click().catch(() => undefined)
        await page.locator('button', { hasText: '✕ Cerrar' }).first().click().catch(() => undefined)
      }
      const edit = page.locator('main button[title^="Ver cada cuadratura"], main button[title^="Salir del modo edición"]').first()
      if (await edit.count()) { await edit.click(); await page.waitForTimeout(300); await edit.click() }
      const issues = await w.check()
      if (issues.length) {
        ;(report.problems as unknown[]).push({ track: name, filter, issues })
        flush()
      }
      expect(issues, `${filter} #${i} «${name}»: ${issues.join(' | ')}`).toEqual([])
      visited.add(name)
      ;(report.tracks as Record<string, unknown>)[name] = { filter }
    }
  }
  report.reviewFilters = perFilter
  report.reviewTracksVisited = visited.size
  flush()
  const total = ((await apiJson(page, 'review-list')).tracks as unknown[]).length
  expect(Object.values(perFilter).reduce((a, b) => a + b, 0), 'each track is in exactly ONE category (the counts add up to the whole library)').toBe(total)
  expect(visited.size, 'distinct tracks visited').toBeGreaterThanOrEqual(total - 1)
  expect(total).toBeGreaterThanOrEqual(213)
})

test('Prepare > Escribir: the writing screen has pending / approved / writable, and the batch write button lives only there', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await openReview(page)
  const batch = page.locator('main button', { hasText: /^Escribir los \d+ pendientes/ })
  expect(await batch.count(), 'the batch write button is NOT on the review screen').toBe(0)
  for (const stale of ['Decisión vieja', 'Estado inválido', 'Aprobados', 'Pendientes de escribir']) {
    expect(await page.locator('main button', { hasText: new RegExp(`^${stale}`) }).count(), `«${stale}» is not a filter of the review screen`).toBe(0)
  }
  await page.locator('main button', { hasText: /^Escribir$/ }).first().click()
  await page.waitForFunction(() => ![...document.querySelectorAll('main button')].some((b) => (b as HTMLElement).innerText.includes('Actualizando')), null, { timeout: 300_000 })
  await settle(page, 1200)
  expect(await batch.count(), 'the batch write button IS on the writing screen').toBeGreaterThan(0)
  const counts: Record<string, number> = {}
  for (const label of ['Pendientes de escribir', 'Aprobados', 'Todos los escribibles']) counts[label] = await chooseStatusFilter(page, label)
  report.escribirCounts = counts
  await chooseStatusFilter(page, 'Pendientes de escribir')
  const first = rows(page).first()
  if (await first.count()) { await first.click(); await settle(page, 900) }
  const issues = await w.check()
  expect(issues, issues.join(' | ')).toEqual([])
  flush()
})

async function apiJson(page: Page, route: string): Promise<Record<string, any>> { // eslint-disable-line @typescript-eslint/no-explicit-any
  return page.evaluate(async (r) => (await fetch(`/api/rekordbox-review/${r}`)).json() as Promise<Record<string, any>>, route) // eslint-disable-line @typescript-eslint/no-explicit-any
}
type Row = { contentId: string; name: string; status: string; proposedCues: number; hasGrid: boolean }
type Q = { id: string; kind: string; contentId: string }

function restoreDecisions(): void {
  rmSync(DECISIONS, { recursive: true, force: true }); mkdirSync(DECISIONS, { recursive: true })
  for (const f of readdirSync(DECISIONS_BACKUP)) cpSync(join(DECISIONS_BACKUP, f), join(DECISIONS, f), { recursive: true })
}

/** Selects a track in Review by name (whichever of the two lists it is in), opens its Dudas tab and reads the cards. */
async function openDudas(page: Page, name: string): Promise<void> {
  for (const filter of ['Con dudas', 'Al día']) {
    await chooseStatusFilter(page, filter)
    const row = rows(page).filter({ hasText: name.trim() }).first()
    if (await row.count()) {
      await row.click(); await settle(page, 700)
      await page.locator('main button', { hasText: /^Dudas \(\d+\)/ }).first().click(); await page.waitForTimeout(400)
      await scanCards(page)
      return
    }
  }
  throw new Error(`track «${name}» is in neither Review list`)
}

/** One real click on one option of one question, then: the answer is recalculated IN THE SAME interaction (a result line
 * saying so, the question gone from the backend list, the track's status as the backend now reports it). */
async function answerOnce(page: Page, w: ReturnType<typeof watch>, kind: string, option: string, t: Row, how: Locator): Promise<Record<string, unknown>> {
  await openDudas(page, t.name)
  await expect(how, `«${t.name}»: the "${option}" button of a ${kind} question is on screen`).toBeVisible()
  exercised.add(`${kind}:${option}`)
  const t0 = Date.now()
  await how.click()
  const notice = page.locator('[data-testid="dudas-result"]').first()
  await expect(notice, `«${t.name}» ${kind}:${option} - the answer must be recalculated in the same interaction`).toContainText(/recalculado|ahora está/, { timeout: 600_000 })
  const text = await notice.innerText()
  expect(text, 'the recalculation must not fail').not.toMatch(/no se pudo recalcular/)
  const seconds = Math.round((Date.now() - t0) / 1000)
  const entry = ((await apiJson(page, 'review-list')).tracks as Row[]).find((x) => x.contentId === t.contentId)
  expect(entry?.status, `«${t.name}» must not be left "desactualizado" after ${kind}:${option}`).not.toBe('desactualizado')
  expect(await w.check()).toEqual([])
  return { track: t.name, option: `${kind}:${option}`, seconds, notice: text, statusAfter: entry?.status }
}

test('Dudas · voz and frase: every option the backend declares, clicked for real on a different track, recalculated at once', async ({ page }) => {
  restoreDecisions()
  const w = watch(page)
  const results: Record<string, unknown>[] = []
  report.dudasAnswers = results
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const list = await apiJson(page, 'review-list')
  const qs = (await apiJson(page, 'question-list')).questions as Q[]
  const byId = new Map((list.tracks as Row[]).map((r) => [r.contentId, r]))
  // one DIFFERENT track per (kind, option): answering recalculates its track, so tracks must not be shared
  const used = new Set<string>()
  const pick = (kind: string): Row => {
    const q = qs.find((x) => x.kind === kind && !used.has(x.contentId) && byId.has(x.contentId))
    if (!q) throw new Error(`no open ${kind} question on a track not used yet: the sample needs one per option (fabricate it on the sandbox)`)
    used.add(q.contentId)
    return byId.get(q.contentId) as Row
  }
  await openReview(page)
  const voz = (re: RegExp): Locator => page.locator('main button', { hasText: re })
  const cands = page.locator('main button', { hasText: /\banclas?\b/ })
  const cases: [string, string, () => Locator][] = [
    ['voz', 'si', () => voz(/^Sí hay voz$/).first()], ['voz', 'no', () => voz(/^No hay voz$/).first()], ['voz', 'no_se_puede', () => voz(/^No se puede saber$/).first()],
    ['frase', 'candidate:0', () => cands.nth(0)], ['frase', 'candidate:1', () => cands.nth(1)], ['frase', 'no_se_puede', () => voz(/^No se puede saber$/).first()],
  ]
  for (const [kind, option, locator] of cases) {
    const t = pick(kind)
    results.push(await answerOnce(page, w, kind, option, t, locator()))
    flush()
  }
  // conflicts of cues are display-only: they must be on screen for at least one track
  const conflict = qs.find((q) => q.kind === 'cue_conflict' && byId.has(q.contentId))
  expect(conflict, 'the sample has a cue_conflict question').toBeTruthy()
  await openDudas(page, (byId.get((conflict as Q).contentId) as Row).name)
  expect(await w.check()).toEqual([])
  restoreDecisions()
  flush()
})

test('Dudas · compás (blocked tracks): listed in Review, every option clicked for real, blocked -> vigente at once', async ({ page }) => {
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

  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' }) // Dudas is fetched once at mount: reload to see the fabricated blocks
  await openReview(page)
  const mid = await apiJson(page, 'review-list')
  for (const t of [a, b, c, d]) {
    const e = (mid.tracks as Row[]).find((x) => x.contentId === t.contentId)
    expect(e?.status, `blocked track «${t.name}» must be IN the Review list with status bloqueado`).toBe('bloqueado')
  }
  // a blocked track is a DOUBT: it is listed under "Con dudas", never under "Al día"
  await chooseStatusFilter(page, 'Con dudas')
  for (const t of [a, b, c, d]) expect(await rows(page).filter({ hasText: t.name.trim() }).count(), `«${t.name}» listed in "Con dudas"`).toBeGreaterThan(0)
  await chooseStatusFilter(page, 'Al día')
  for (const t of [a, b, c, d]) expect(await rows(page).filter({ hasText: t.name.trim() }).count(), `«${t.name}» must NOT be in "Al día"`).toBe(0)

  const cands = page.locator('main button', { hasText: /\banclas?\b/ })
  const out: Record<string, unknown>[] = []
  for (const [t, option, loc] of [
    [a, 'candidate:0', cands.nth(0)], [b, 'candidate:1', cands.nth(1)],
    [c, 'fix_grid', page.locator('main button', { hasText: /^Corregí la grilla/ }).first()],
    [d, 'no_se_puede', page.locator('main button', { hasText: /^No se puede saber$/ }).first()],
  ] as const) {
    const r = await answerOnce(page, w, 'compas', option, t, loc)
    compas[t.contentId] = { ...r, before: 'bloqueado' }
    out.push(r)
  }
  // the Review list refreshed by itself (nobody pressed "Actualizar") and the plans are really recomputed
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
  expect(await w.check()).toEqual([])
  report.compasAnswers = out
  flush()
  restoreDecisions()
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
