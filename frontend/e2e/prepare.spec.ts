// «Preparar» (and two checks of «Sin analizar» and «Ajustes»): every control clicked for real in the sandbox (:5199) and its
// effect checked, a new track taken all the way to «Completo», and the two cases of an out-of-date plan. Writes go to the
// sandbox's copy of master.db only; removals are stopped in the browser (the sandbox's data points at the real audio).
//
//   (sandbox server running on :5199)   npx playwright test prepare
import { type Page, type Locator, type Route } from '@playwright/test'
import { test, expect } from './fixtures'
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { DUDA_KINDS } from '../src/api/reviewSchemas'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)
const SANDBOX = process.env.PHA_SANDBOX_DIR ?? 'C:\\phc\\gate'
const PY_ROOT = 'C:/progressive-house-analyzer'
const DECISIONS = join(SANDBOX, 'data', 'human_decisions')
// only ever READ: the pristine source the sandbox's decisions are put back from
const DECISIONS_SOURCE = `${PY_ROOT}/data/human_decisions`
const LONG = 600_000

// ------------------------------------------------------------------------------------------------------------- helpers
type Row = { key: string; contentId: string; source: string; name: string; status: string; sectionsState: string; proposedCues: number; hasGrid: boolean; inRekordbox: boolean; audioMissing?: boolean; manualEdit?: unknown; flags: Array<{ code: string; severity: string; reason_es: string; data: unknown }> }
type Q = { id: string; kind: string; contentId: string }
const readJson = (file: string): any => (existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : null) // eslint-disable-line @typescript-eslint/no-explicit-any
const fabricate = (...args: string[]): Record<string, unknown> => {
  const out = execFileSync(`${PY_ROOT}/.venv-rekordbox-audit/Scripts/python.exe`, ['-I', join(SANDBOX, 'scripts', 'dev', 'fabricate_gate_states_v1.py'), ...args],
    { env: { ...process.env, APPDATA: join(SANDBOX, 'appdata'), PHA_SANDBOX_DIR: SANDBOX }, encoding: 'utf8', timeout: LONG })
  const result = JSON.parse(out.trim().split('\n').pop() ?? '{}') as Record<string, unknown>
  expect(result.ok, `fabricate ${args.join(' ')}: ${JSON.stringify(result)}`).toBe(true)
  return result
}
const get = async <T>(page: Page, route: string): Promise<T> => (await (await page.request.get(`${BASE}/api/rekordbox-review/${route}`, { timeout: LONG })).json()) as T
const post = async <T>(page: Page, route: string, data: unknown): Promise<T> => (await (await page.request.post(`${BASE}/api/rekordbox-review/${route}`, { data, timeout: LONG })).json()) as T
const tracks = async (page: Page): Promise<Row[]> => (await get<{ tracks: Row[] }>(page, 'review-list')).tracks
const entryOf = async (page: Page, contentId: string): Promise<Row> => (await tracks(page)).find((t) => t.contentId === contentId) as Row
const questionsOf = async (page: Page, contentId: string): Promise<Q[]> => (await get<{ questions: Q[] }>(page, 'question-list')).questions.filter((q) => q.contentId === contentId)
const live = (contentId: string): number => ((readJson(join(DECISIONS, `${contentId}.json`))?.decisions ?? []) as Array<{ revoked_at?: string | null }>).filter((d) => !d.revoked_at).length
const reply = (route: Route, body: unknown, status = 200): Promise<void> => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
/** The server's real answer, changed on its way to the screen. */
async function alter<T>(page: Page, path: string, change: (body: T) => void): Promise<void> {
  await page.route(`**/api/rekordbox-review/${path}`, async (route) => {
    const res = await route.fetch({ timeout: LONG })
    const body = (await res.json()) as T
    change(body)
    await route.fulfill({ response: res, json: body })
  })
}

const used = new Set<string>()
/** A track no other test of this run touched: in Rekordbox, with a grid, its plan up to date. Every run restores the sandbox's
 *  decisions, which leaves the plans of the run before out of date: when none fits, they are brought up to date one by one. */
async function freshTrack(page: Page, want: (t: Row, qs: Q[]) => boolean = () => true): Promise<Row> {
  const usable = (x: Row): boolean => x.inRekordbox && x.hasGrid && !!x.contentId && !x.audioMissing && !x.manualEdit && !used.has(x.contentId)
  const pick = async (): Promise<Row | undefined> => {
    const all = await tracks(page)
    const qs = (await get<{ questions: Q[] }>(page, 'question-list')).questions
    return all.find((x) => x.status === 'vigente' && usable(x) && want(x, qs.filter((q) => q.contentId === x.contentId)))
  }
  let t = await pick()
  if (!t) {
    const saved = (x: Row): number => statSync(join(SANDBOX, 'data', 'harm_plans', `${x.contentId}.json`), { throwIfNoEntry: false })?.mtimeMs ?? 0
    const stale = (await tracks(page)).filter((x) => x.status === 'desactualizado' && x.source === 'old' && usable(x)).sort((a, b) => saved(b) - saved(a))
    for (const x of stale.slice(0, 30)) {
      fabricate('recompute', x.contentId)
      if ((t = await pick())) break
    }
  }
  expect(t, 'the sandbox has a track for this case').toBeTruthy()
  used.add((t as Row).contentId)
  return t as Row
}

/** Section marks on the plan's own 4-bar blocks, `shift` beats off for each (all 0 = no phrase question). */
function marksOnGrid(contentId: string, shift: number[] = [0, 0, 0, 0]): Array<{ tipo: string; answer: 'marcado'; seconds: number }> {
  const grid = (readJson(join(SANDBOX, 'data', 'harm_grid_cache', `${contentId}.json`)) as { grid: Array<{ time_ms: number }> }).grid
  const origin: number = readJson(join(SANDBOX, 'data', 'harm_plans', `${contentId}.json`))?.plan?.unified_phase?.origin ?? 0
  return ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro'].map((tipo, i) => ({ tipo, answer: 'marcado' as const, seconds: grid[origin + 64 * (i + 1) + shift[i]!]!.time_ms / 1000 }))
}
async function markSections(page: Page, contentId: string, shift?: number[]): Promise<void> {
  const r = await post<{ ok?: boolean; message?: string }>(page, 'decision', { kind: 'secciones', contentId, items: marksOnGrid(contentId, shift) })
  expect(r.ok, r.message).not.toBe(false)
}

const nav = (page: Page, label: string): Locator => page.locator('nav button', { hasText: label }).first()
const value = (page: Page, tab: string): Locator => page.locator(`[data-count="${tab}"] [data-count-value]`)
const card = (page: Page): Locator => page.locator('[data-question-card]')
const screen = (page: Page): Locator => page.locator('[data-track-screen]')
const playing = (page: Page): Locator => page.locator('[data-track-player]')
const nothingFocused = (page: Page): Promise<void> => page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
/** «Listos para escribir» has read Rekordbox: before that its rows are the saved plans and nothing can be chosen. */
async function compared(page: Page): Promise<void> {
  await expect(page.locator('[data-write-comparing]')).toHaveCount(0, { timeout: LONG })
}

async function home(page: Page): Promise<void> {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await expect(value(page, 'falta'), 'loading is over').not.toHaveText('…', { timeout: LONG })
}
/** Opens the track from whichever of the three groups lists it. */
async function openTrack(page: Page, t: Row): Promise<void> {
  await home(page)
  for (const tab of ['falta', 'completos']) {
    await page.locator(`[data-count="${tab}"]`).click()
    await page.locator('[data-search]').fill(t.name.split(' — ').pop()!) // by title: the screen renames a missing artist
    const row = page.locator(`[data-row=${JSON.stringify(t.key)}] [data-row-action]`)
    if (await row.count()) { await row.click(); await expect(screen(page)).toBeVisible(); return }
  }
  await page.locator('[data-count="listos"]').click()
  const ready = page.locator(`[data-write-row=${JSON.stringify(t.key)}]`)
  await ready.locator('[data-write-toggle]').click() // «Abrir el track» is inside the opened row
  await ready.locator('[data-row-open]').click()
  await expect(screen(page)).toBeVisible()
}
/** «Deshacer» recalculates before the question is back. When it was the only one there is no card meanwhile, so nothing on
 *  screen says "busy" for settled() to wait on: wait for the question itself. */
async function askedAgain(page: Page): Promise<void> {
  await expect(card(page), 'the question is asked again').toBeVisible({ timeout: LONG })
  await settled(page)
}
/** Waits for the answer just given to be saved and the track recalculated. */
async function settled(page: Page): Promise<void> {
  await page.waitForTimeout(500)
  // the card says it while there is one; when the last question is gone only the greyed «Deshacer» does, and Ctrl+Z pressed
  // meanwhile is rightly ignored
  await expect(page.locator('[data-testid="dudas-busy"], [data-undo]:disabled')).toHaveCount(0, { timeout: LONG })
  await page.waitForTimeout(1500)
}

/** Resolves when the server has the next answer: one that changes nothing is saved behind, the screen does not wait for it. */
const answerSaved = (page: Page): Promise<unknown> => page.waitForResponse((r) => /\/(decision|fix-grid)$/.test(r.url()), { timeout: LONG })

const exercised = new Set<string>()
async function answer(page: Page, option: string, button: string): Promise<void> {
  const kind = (await card(page).getAttribute('data-kind')) as string
  const saved = answerSaved(page)
  await card(page).locator(`[data-answer="${button}"]`).click()
  await saved
  await settled(page)
  await expect(page.locator('[data-answer-error]')).toHaveCount(0)
  exercised.add(`${kind}:${option}`)
}

let problems: string[] = []
test.beforeEach(({ page }) => {
  problems = []
  page.on('pageerror', (e) => problems.push(`uncaught exception: ${e.message.slice(0, 300)}`))
})
test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  expect(problems).toEqual([])
})

test.beforeAll(() => {
  if (!existsSync(join(SANDBOX, '.gate_sandbox'))) throw new Error('the sandbox marker is missing: this is not the quality-gate sandbox')
  rmSync(DECISIONS, { recursive: true, force: true, maxRetries: 20, retryDelay: 250 })
  // marks taken and not saved by an earlier run would show on the track a test picks
  rmSync(join(SANDBOX, 'data', 'section_drafts'), { recursive: true, force: true, maxRetries: 20, retryDelay: 250 })
  mkdirSync(DECISIONS, { recursive: true })
  for (const f of readdirSync(DECISIONS_SOURCE)) cpSync(join(DECISIONS_SOURCE, f), join(DECISIONS, f), { recursive: true })
})

// ---------------------------------------------------------------------------------------------------------------- list
test('list: loading is said, counts, search, playlists, «Actualizar», «Archivos sin analizar», «Empezar por el primero»', async ({ page }) => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await expect(page.locator('[data-loading]'), 'while loading it says so').toBeVisible()
  await expect(value(page, 'falta'), 'and never counts 0').toHaveText('…')
  await expect(value(page, 'falta')).not.toHaveText('…', { timeout: LONG })
  const rows = page.locator('[data-row]')
  const all = Number(await value(page, 'falta').innerText())
  await expect(rows).toHaveCount(all)

  await page.locator('[data-count="completos"]').click()
  await expect(page.locator('[data-count="completos"]')).toHaveAttribute('aria-pressed', 'true')
  await expect(rows).toHaveCount(Number(await value(page, 'completos').innerText()))
  await page.locator('[data-count="falta"]').click()

  // the start of the track's NAME: the row shows its title first, which need not be how the name starts
  const firstKey = await rows.first().getAttribute('data-row')
  const first = (await tracks(page)).find((x) => x.key === firstKey)!.name.slice(0, 8)
  await page.locator('[data-search]').fill('zzz no track has this')
  await expect(page.locator('[data-empty]')).toBeVisible()
  await page.locator('[data-search]').fill(first)
  await expect(rows.first()).toBeVisible()
  expect(await rows.count()).toBeLessThan(all)
  await page.locator('[data-search]').fill('')
  await expect(rows).toHaveCount(all)

  expect(await page.locator('[data-playlist] option').count()).toBeGreaterThan(1)
  await page.locator('[data-playlist]').selectOption({ index: 1 })
  expect(await rows.count(), 'a playlist never shows more than everything').toBeLessThanOrEqual(all)
  await page.locator('[data-playlist]').selectOption({ index: 0 })
  await expect(rows).toHaveCount(all)
  await expect(rows.first(), 'and a filter taken off leaves the order it had').toHaveAttribute('data-row', firstKey!)

  const listed = page.waitForResponse((r) => r.url().includes('/review-list'), { timeout: LONG })
  await page.locator('[data-refresh]').click()
  await expect(page.locator('[data-refresh]')).toBeDisabled()
  await listed
  await expect(page.locator('[data-refresh]')).toBeEnabled({ timeout: LONG })
  await expect(value(page, 'falta')).not.toHaveText('…', { timeout: LONG })

  await page.locator('[data-unanalyzed]').click()
  await expect(page.locator('[data-unanalyzed]')).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByText(/Tracks de Rekordbox sin analizar/)).toBeVisible({ timeout: LONG })
  await page.locator('[data-unanalyzed]').click()
  await expect(page.getByText(/Tracks de Rekordbox sin analizar/)).toHaveCount(0)

  await page.locator('[data-start-first]').click()
  await expect(page.locator('[data-track-name]')).toContainText(first)
  await page.locator('[data-back]').click()
  await expect(page.locator('[data-prepare-list]')).toBeVisible()
})

test('list: system errors are one line apart, with the detail to copy', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await alter<{ tracks: Row[] }>(page, 'review-list', (body) => { body.tracks[0]!.audioMissing = true })
  await home(page)
  const errors = page.locator('[data-errors]')
  await expect(errors).toContainText('1 track tiene un error del sistema.')
  await page.locator('[data-copy-errors]').click()
  await expect(page.locator('[data-copy-errors]')).toHaveText('Copiado')
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('Falta el archivo de audio')
  await expect(errors.locator('[data-row]')).toHaveCount(0)
  await page.locator('[data-show-errors]').click()
  await expect(errors.locator('[data-row]')).toHaveCount(1)
  await page.locator('[data-show-errors]').click()
  await expect(errors.locator('[data-row]')).toHaveCount(0)
})

test('list: «Sacar tracks…» - nothing leaves Rekordbox unless asked, and deleting there needs the typed phrase', async ({ page }) => {
  const sent: Array<{ url: string; body: unknown }> = []
  await page.route(/\/(delete-batch|forget-batch)$/, (r) => { sent.push({ url: r.request().url(), body: r.request().postDataJSON() }); return reply(r, { ok: false, message: 'no se saca en esta prueba' }, 500) })
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  const go = dialog.getByRole('button', { name: 'Sacar', exact: true })
  const choose = async (): Promise<void> => {
    await home(page)
    await page.locator('[data-select-mode]').click()
    await expect(page.locator('[data-remove-chosen]')).toHaveCount(0)
    await page.locator('[data-row-check]').nth(0).check()
    await page.locator('[data-row-check]').nth(1).check()
    await expect(page.locator('[data-remove-chosen]')).toHaveText('Sacar 2 tracks')
    await page.locator('[data-remove-chosen]').click()
    await expect(dialog.getByRole('radio', { name: 'Solo de PHA' })).toBeChecked({ timeout: LONG })
  }
  await choose()
  await dialog.getByRole('button', { name: 'Cancelar' }).click()
  expect(sent).toEqual([])
  await expect(page.locator('[data-row-check]'), 'closing the dialog leaves the selection mode').toHaveCount(0)

  await choose()
  await dialog.getByText('Entiendo lo que va a pasar').click()
  await go.click()
  await expect.poll(() => sent.length).toBe(1)
  expect(sent[0]!.url).toMatch(/forget-batch$/)

  sent.length = 0
  await choose()
  await dialog.getByRole('radio', { name: 'También de Rekordbox' }).check()
  await dialog.getByText('Entiendo lo que va a pasar').click()
  await expect(go, 'the box alone is not enough').toBeDisabled()
  await dialog.getByPlaceholder('BORRAR 2').fill('BORRAR 2')
  await go.click()
  await expect.poll(() => sent.length).toBeGreaterThan(0)
  expect(sent[0]!.url).toMatch(/delete-batch$/)
  expect((sent[0]!.body as { keys: string[] }).keys).toHaveLength(2)

  await home(page)
  await page.locator('[data-select-mode]').click()
  await page.locator('[data-select-mode]').click()
  await expect(page.locator('[data-row-check]')).toHaveCount(0)
})

// ------------------------------------------------------------------------------------------------- an out-of-date plan
/** A track whose sections are marked and whose plan is then out of date: the one case that waits for it. */
async function markedAndStale(page: Page): Promise<Row> {
  const t = await freshTrack(page, (x) => x.sectionsState !== 'completas')
  await markSections(page, t.contentId)
  fabricate('stale', t.contentId)
  return entryOf(page, t.contentId)
}
/** What recalc-status answers, for the looks that must not depend on how long the calculation takes. */
const queueSays = (over: Record<string, unknown>) => ({ ok: true, running: [], queued: [], stages: {}, batch: null, finished: 0, failed: {}, ...over })
/** The screen hears that this track is still being calculated until `release`; the server gets every request and calculates. */
async function holdCalculation(page: Page, contentId: string, stages: unknown[] = []): Promise<{ release: () => void }> {
  let held = true
  const busy = (): unknown => queueSays({ running: [contentId], stages: { [contentId]: stages } })
  await page.route('**/api/rekordbox-review/recalc-status', (r) => (held ? reply(r, busy()) : r.continue()))
  await page.route('**/api/rekordbox-review/recalculate', async (r) => {
    if (!held) return r.continue()
    await r.fetch({ timeout: LONG })
    return reply(r, busy())
  })
  return { release: () => { held = false } }
}

test('out-of-date plan of a marked track: opening it recalculates it on its own; meanwhile only listening and passing on', async ({ page }) => {
  await home(page)
  const t = await markedAndStale(page)
  // held so that the calculation cannot end before the audio arrives: the screen would move on and drop the «Escuchar»
  const calculation = await holdCalculation(page, t.contentId)
  await openTrack(page, t)
  const preparing = page.locator('[data-preparing]')
  await expect(preparing).toBeVisible()
  await expect(card(page), 'no question of the old plan').toHaveCount(0)
  await expect(page.locator('[data-preparing-bar]')).toBeVisible()
  await preparing.locator('[data-play]').click()
  await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 60_000 })
  await preparing.locator('[data-play]').click()
  await expect(playing(page)).toHaveAttribute('data-playing', 'false')
  calculation.release()
  await expect(preparing, 'without pressing anything').toHaveCount(0, { timeout: LONG })
  expect((await entryOf(page, t.contentId)).status).toBe('vigente')
})

test('a track still to mark opens on Secciones while PHA calculates; saving moves on and says when it has finished', async ({ page }) => {
  await home(page)
  const t = await freshTrack(page, (x) => x.sectionsState !== 'completas')
  fabricate('stale', t.contentId)
  // the calculation is held at its second stage while the marks are taken
  const calculation = await holdCalculation(page, t.contentId, [{ stage: 'leer', seconds: 2, running: false }, { stage: 'colores', seconds: 3, running: true }])
  await openTrack(page, t)
  await expect(page.locator('[data-sections-step]'), 'no waiting before marking').toBeVisible()
  await expect(page.locator('[data-preparing]')).toHaveCount(0)
  await expect(page.locator('[data-step="0"]')).toContainText('Calculando, 25 %')
  await expect(page.locator('[data-still-calculating]')).toHaveText('PHA sigue calculando mientras marcás')
  await expect(page.locator('[data-sections-step]').getByText(/^0:00 de/)).toBeVisible({ timeout: 120_000 })
  await nothingFocused(page)
  for (const key of ['1', '2', '3', '4']) {
    await page.keyboard.press('ArrowRight'); await page.keyboard.press('ArrowRight')
    await page.keyboard.press(key)
  }
  await page.screenshot({ path: test.info().outputPath('e2-marcando.png') })
  await page.locator('[data-sections-save]').click()
  const saved = page.locator('[data-sections-saved]')
  await expect(saved).toContainText('Secciones guardadas. Seguí con otro', { timeout: LONG })
  await expect(saved.locator('[data-stage="leer"]')).toHaveAttribute('data-state', 'done')
  await expect(saved.locator('[data-stage="colores"]')).toHaveAttribute('data-state', 'running')
  await expect(saved.locator('[data-stage="grilla"]')).toHaveAttribute('data-state', 'pending')
  await page.screenshot({ path: test.info().outputPath('e3-guardadas.png') })
  calculation.release()
  await expect(saved.locator('[data-calculated]')).toContainText('PHA terminó', { timeout: LONG })
  await page.screenshot({ path: test.info().outputPath('e3-termino.png') })
  expect((await entryOf(page, t.contentId)).status).toBe('vigente')
  expect((await entryOf(page, t.contentId)).sectionsState).toBe('completas')
})

test('list: a batch being calculated says how far it is, and each row what it is waiting for', async ({ page }) => {
  await home(page)
  const mine = (await tracks(page)).filter((x) => x.inRekordbox && x.hasGrid && !x.audioMissing && !x.manualEdit && x.sectionsState !== 'completas').slice(0, 3)
  const [running, queued] = mine as [Row, Row]
  await alter<{ tracks: Array<Row & { planMissing?: boolean }> }>(page, 'review-list', (body) => {
    for (const x of body.tracks) if (mine.some((m) => m.contentId === x.contentId)) Object.assign(x, { status: 'pendiente_de_reanalisis', planMissing: true, flags: [] })
  })
  await page.route('**/api/rekordbox-review/recalc-status', (r) => reply(r, queueSays({ running: [running.contentId], queued: [queued.contentId], batch: { done: 4, total: 12, secondsLeft: 170 } })))
  await home(page)
  const batch = page.locator('[data-batch]')
  await expect(batch).toContainText('PHA está calculando la tanda. Faltan unos 3 minutos. Ya podés marcar')
  await expect(batch.locator('[data-batch-count]')).toHaveText('4 de 12')
  await expect(page.locator(`[data-row=${JSON.stringify(running.key)}] [data-row-calculation]`)).toHaveText('Calculando ahora')
  await expect(page.locator(`[data-row=${JSON.stringify(queued.key)}] [data-row-calculation]`)).toHaveText('Espera su turno')
  await expect(page.locator(`[data-row=${JSON.stringify(running.key)}] [data-row-action]`)).toContainText('Marcar secciones')
  await page.screenshot({ path: test.info().outputPath('e1-tanda.png') })
})

test('out-of-date plan: a recalculation that fails says why and can be retried; «Pasar al siguiente» moves on', async ({ page }) => {
  const asked: string[] = []
  await page.route('**/api/rekordbox-review/recalculate', (r) => {
    const id = (r.request().postDataJSON() as { contentId: string }).contentId
    asked.push(id)
    return reply(r, queueSays({ failed: { [id]: 'falla simulada' } }))
  })
  await home(page)
  const stale = await markedAndStale(page)
  await home(page)
  // opened from the whole list (a search would leave it as «1 de 1», with nothing to pass on to)
  await page.locator(`[data-row=${JSON.stringify(stale.key)}] [data-row-action]`).click()
  await expect(page.locator('[data-recalc-failed]')).toContainText('falla simulada')
  const before = asked.length
  await page.locator('[data-recalc-retry]').click()
  await expect.poll(() => asked.length).toBeGreaterThan(before)
  const name = await page.locator('[data-track-name]').innerText()
  await page.locator('[data-next-track]').click()
  await expect(page.locator('[data-track-name]')).not.toHaveText(name)
})

// -------------------------------------------------------------------------------------------- moving inside a track
test('moving inside a track: its audio is asked for once, nothing is announced and nothing moves', async ({ page }) => {
  const asked: string[] = []
  page.on('request', (r) => { if (r.url().includes('/cue-audio')) asked.push(r.url()) })
  // the audio is held back first: the notice is then the only thing that may appear, and it takes no room
  let release!: () => void
  const held = new Promise<void>((done) => { release = done })
  await page.route('**/api/rekordbox-review/cue-audio**', async (route) => { await held; await route.continue() })
  await home(page)
  const t = await freshTrack(page, (x) => x.sectionsState !== 'completas')
  await openTrack(page, t)
  const step = page.locator('[data-sections-step]')
  await expect(step.getByText(/^0:00 de/)).toBeVisible({ timeout: 120_000 })
  const player = step.locator('[data-track-player]')
  await expect(player.locator('[data-rail="overview"]')).toBeVisible({ timeout: 120_000 })
  const place = async (): Promise<string> => JSON.stringify([await player.boundingBox(), await player.locator('[data-rail="overview"]').boundingBox()])
  const still = await place()
  await step.locator('[data-play]').click()
  await expect(page.locator('[data-audio-loading]'), 'a slow first load is said').toBeVisible()
  expect(await place(), 'without pushing anything').toBe(still)
  release()
  await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 120_000 })
  await expect(page.locator('[data-audio-loading]')).toHaveCount(0)

  await page.evaluate(() => {
    const w = window as unknown as { announced: number }
    w.announced = 0
    new MutationObserver(() => { if (document.querySelector('[data-audio-loading]')) w.announced++ }).observe(document.body, { childList: true, subtree: true })
  })
  const move = async (): Promise<void> => {
    await nothingFocused(page)
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press(i < 8 ? 'ArrowRight' : 'ArrowLeft')
      await page.waitForTimeout(i % 3 === 0 ? 500 : 40) // some of them one right after the other
    }
    const b = (await player.locator('[data-rail="overview"]').boundingBox())!
    await page.mouse.click(b.x + b.width * 0.85, b.y + b.height / 2) // far from what has been heard
    await page.mouse.move(b.x + b.width * 0.6, b.y + b.height / 2)
    await page.mouse.down()
    await page.mouse.move(b.x + b.width * 0.15, b.y + b.height / 2, { steps: 12 })
    await page.mouse.up()
    await page.waitForTimeout(1000)
  }
  await move()
  await expect(playing(page), 'it goes on playing').toHaveAttribute('data-playing', 'true')
  await nothingFocused(page)
  await page.keyboard.press('Space')
  await expect(playing(page)).toHaveAttribute('data-playing', 'false')
  await move()
  await expect(playing(page), 'moving while paused does not start it').toHaveAttribute('data-playing', 'false')
  await nothingFocused(page)
  await page.keyboard.press('Space')
  await expect(playing(page)).toHaveAttribute('data-playing', 'true')
  expect(await page.evaluate(() => (window as unknown as { announced: number }).announced), 'no notice while moving').toBe(0)
  expect(await place()).toBe(still)
  expect(asked, 'the audio of the track was asked for once').toHaveLength(1)
})

// -------------------------------------------------------------------------------------------- the track and its menu
test('sections: listen, jump, mark, «No tiene», «Cambiar», marks too close, the keys, and marks not saved yet survive leaving and reloading', async ({ page }) => {
  const saved: Array<{ items: Array<{ answer: string }> }> = []
  await page.route('**/api/rekordbox-review/decision', (r) => { saved.push(r.request().postDataJSON() as (typeof saved)[number]); return reply(r, { ok: true, message: 'Guardado (simulado).' }) })
  await home(page)
  const t = await freshTrack(page, (x) => x.sectionsState !== 'completas')
  await openTrack(page, t)
  const at = page.locator('[data-sections-step]').getByText(/^\d+:\d\d de \d+:\d\d$/)
  const slot = (i: number): Locator => page.locator('[data-section-slot]').nth(i)
  await expect(at).toHaveText(/^0:00 de/, { timeout: 120_000 })
  await page.locator('[data-jump="1"]').click()
  await expect(at).not.toHaveText(/^0:00 de/)
  await page.locator('[data-jump="-1"]').click()
  await expect(at).toHaveText(/^0:0[01] de/)
  await page.locator('[data-play]').click()
  await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 60_000 })
  await page.locator('[data-play]').click()
  await expect(playing(page)).toHaveAttribute('data-playing', 'false')
  // a click on the whole-track rail only moves the player
  const rail = (await page.locator('[data-rail="overview"]').boundingBox())!
  await page.mouse.click(rail.x + rail.width * 0.2, rail.y + rail.height / 2)
  await expect(at).not.toHaveText(/^0:0[01] de/)
  await expect(page.locator('[data-section-slot][data-status="marcado"]')).toHaveCount(0)

  await expect(page.locator('[data-sections-save]')).toBeDisabled()
  await slot(0).locator('[data-section-mark]').click()
  await expect(slot(0)).toHaveAttribute('data-status', 'marcado')
  await slot(1).locator('[data-section-mark]').click() // in the same place: too close
  await expect(page.locator('[data-section-confirm]')).toBeVisible()
  await page.locator('[data-section-confirm-no]').click()
  await expect(slot(1)).toHaveAttribute('data-status', 'sin_marcar')
  await slot(1).locator('[data-section-mark]').click()
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-section-confirm]')).toHaveCount(0)
  await slot(1).locator('[data-section-mark]').click()
  await page.locator('[data-section-confirm-yes]').click()
  await expect(slot(1)).toHaveAttribute('data-status', 'marcado')
  await slot(1).locator('[data-section-change]').click()
  await expect(slot(1)).toHaveAttribute('data-status', 'sin_marcar')
  await slot(1).locator('[data-section-none]').click()
  await expect(slot(1)).toHaveAttribute('data-status', 'no_existe')

  // every mark is kept the moment it is made: leaving and coming back, or reloading the page, shows the same ones
  const statuses = () => page.locator('[data-section-slot]').evaluateAll((all) => all.map((x) => x.getAttribute('data-status')))
  const marked = await statuses()
  await page.locator('[data-back]').click()
  await expect(page.locator('[data-sections-step]')).toHaveCount(0)
  await openTrack(page, t)
  await expect.poll(statuses, { timeout: 60_000 }).toEqual(marked)
  await page.reload()
  await expect(page.locator('[data-sections-step]'), 'back on the same track and step').toBeVisible({ timeout: LONG })
  await expect.poll(statuses, { timeout: 60_000 }).toEqual(marked) // they show once the track's plan has been read again
  await expect(at).toHaveText(/^0:00 de/, { timeout: 120_000 })

  await nothingFocused(page)
  await page.keyboard.press(' ')
  await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 60_000 })
  await page.keyboard.press(' ')
  await expect(playing(page)).toHaveAttribute('data-playing', 'false')
  const where = await at.innerText()
  await page.keyboard.press('ArrowRight')
  await expect(at).not.toHaveText(where)
  await page.keyboard.press('ArrowLeft')
  // the reload put the player back at the start: the next marks have to come after the first one
  const again = (await page.locator('[data-rail="overview"]').boundingBox())!
  await page.mouse.click(again.x + again.width * 0.5, again.y + again.height / 2)
  await expect(at).not.toHaveText(/^0:0\d de/)
  await nothingFocused(page)
  for (const key of ['3', '4']) {
    await page.keyboard.press('ArrowRight'); await page.keyboard.press('ArrowRight')
    await page.keyboard.press(key)
  }
  await slot(1).locator('[data-section-change]').click()
  await page.keyboard.press('n')
  await expect(slot(1)).toHaveAttribute('data-status', 'no_existe')
  await expect(page.locator('[data-sections-save]')).toBeEnabled()
  await nothingFocused(page)
  await page.keyboard.press('Enter')
  await expect.poll(() => saved.length).toBe(1)
  expect(saved[0]!.items.map((i) => i.answer)).toEqual(['marcado', 'no_existe', 'marcado', 'marcado'])
  // the save above never reached the server, so its draft is still there: the next test starts clean
  await post(page, 'section-draft', { contentId: t.contentId, draft: null })
})

test('sections: saving says so at once, nothing can be pressed twice, it moves on alone, and a failure keeps the marks', async ({ page }) => {
  await home(page)
  const t = await freshTrack(page, (x) => x.sectionsState !== 'completas')
  await openTrack(page, t)
  await expect(page.locator('[data-sections-step]').getByText(/^0:00 de/)).toBeVisible({ timeout: 120_000 })
  await nothingFocused(page)
  for (const key of ['1', '2', '3', '4']) {
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
    await page.keyboard.press(key)
  }
  const marked = page.locator('[data-section-slot][data-status="marcado"]')
  await expect(marked).toHaveCount(4)

  // every save is held until the test lets it go; the first one then fails
  let sent = 0
  let go = (): void => {}
  await page.route('**/api/rekordbox-review/decision', async (route) => {
    const nth = ++sent
    await new Promise<void>((r) => { go = r })
    if (nth === 1) return reply(route, { ok: false, message: 'Falla a propósito.' }, 500)
    return route.continue()
  })
  const save = page.locator('[data-sections-save]')
  const working = page.locator('[data-working="secciones"]')
  await save.click()
  await expect(working.locator('[data-headline]')).toHaveText('Guardando tus secciones…')
  await expect(working.locator('progress')).toBeVisible()
  await expect(save).toBeHidden()
  go()
  await expect(page.locator('[data-sections-result]')).toContainText('Falla a propósito.')
  await expect(working).toHaveCount(0)
  await expect(marked, 'the marks are still there').toHaveCount(4)

  await save.click()
  await expect(working).toBeVisible()
  await nothingFocused(page)
  await page.keyboard.press('Enter') // nothing can be sent twice, by key either
  await page.keyboard.press('1')
  expect(sent).toBe(2)
  go()
  await expect(working.locator('[data-headline]'), 'saved, and said so while the list is read').toHaveText('Secciones guardadas', { timeout: LONG })
  await expect(page.locator('[data-sections-step]'), 'on to the next step without pressing anything').toHaveCount(0, { timeout: LONG })
  await expect(working).toHaveCount(0)
})

test('menu ⋯: remove a cue and put it back, what PHA decided, change the sections, take the track out', async ({ page }) => {
  await home(page)
  const t = await freshTrack(page, (x) => x.proposedCues > 3)
  await markSections(page, t.contentId)
  await openTrack(page, t)
  const more = page.locator('[data-more]')
  const panel = page.locator('[data-side-panel]')
  const cues = async (): Promise<number> => (await entryOf(page, t.contentId)).proposedCues

  await more.click()
  await expect(more).toHaveAttribute('aria-expanded', 'true')
  const dots = (await more.boundingBox())!
  await page.mouse.click(dots.x + dots.width / 2, dots.y + dots.height / 2) // a second click on «⋯» lands on what closes the menu
  await expect(page.locator('[role="menu"]')).toHaveCount(0)

  const before = await cues()
  await more.click(); await page.locator('[data-menu="cue"]').click()
  await expect(panel).toBeVisible()
  await panel.locator('[data-cue-delete]').nth(1).click()
  await expect(panel.locator('[data-cue-undelete]').first(), 'it can be put back').toBeVisible({ timeout: LONG })
  await expect.poll(cues, { timeout: LONG }).not.toBe(before)
  await panel.locator('[data-cue-undelete]').first().click()
  await expect(panel.locator('[data-cue-undelete]')).toHaveCount(0, { timeout: LONG })
  await expect.poll(cues, { timeout: LONG }).toBe(before)
  await page.locator('[data-panel-close]').click()
  await expect(panel).toHaveCount(0)

  await more.click(); await page.locator('[data-menu="decidido"]').click()
  await expect(panel).toBeVisible()
  await page.locator('[data-panel-close]').click()
  await expect(panel).toHaveCount(0)

  await more.click(); await page.locator('[data-menu="secciones"]').click()
  await expect(page.locator('[data-sections-step]')).toBeVisible()
  await more.click(); await page.locator('[data-menu="volver-paso"]').click()
  await expect(page.locator('[data-sections-step]')).toHaveCount(0)

  await more.click(); await page.locator('[data-menu="sacar"]').click()
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Cancelar' }).click()
  await expect(dialog).toHaveCount(0)
})

test('too many cues: the only step is choosing which to remove', async ({ page }) => {
  await home(page)
  const t = await freshTrack(page, (x) => x.proposedCues > 1) // the first cue cannot be removed: it needs another
  await markSections(page, t.contentId)
  await alter<{ tracks: Row[] }>(page, 'review-list', (body) => {
    const mine = body.tracks.find((x) => x.contentId === t.contentId)!
    mine.flags = [...mine.flags, { code: 'OVER_LIMIT', severity: 'review', reason_es: 'Más de 10 cues', data: {} }]
  })
  await alter<{ questions: Q[] }>(page, 'question-list', (body) => { body.questions = body.questions.filter((q) => q.contentId !== t.contentId) })
  await openTrack(page, t)
  await expect(screen(page)).toHaveAttribute('data-step-kind', 'cues')
  await page.locator('[data-choose-cues]').click()
  // the panel lists the cues once the track has been read, which can take a while
  await expect(page.locator('[data-side-panel] [data-cue-delete]').first()).toBeVisible({ timeout: LONG })
  await page.locator('[data-panel-close]').click()
})

// ----------------------------------------------------------------------------------------------------------- questions
test('voice: listen to the stretch, «Sí», «No», «Que decida PHA», their keys, one by one, «Deshacer» and Ctrl+Z', async ({ page }) => {
  await home(page)
  const voice = (_: Row, qs: Q[]): boolean => qs.some((q) => q.kind === 'voz') && !qs.some((q) => q.kind === 'grilla' || q.kind === 'compas')
  for (const [option, key] of [['si', 's'], ['no', 'n'], ['no_se_puede', 'd']] as const) {
    const t = await freshTrack(page, voice)
    await markSections(page, t.contentId)
    await openTrack(page, t)
    await expect(card(page)).toHaveAttribute('data-kind', 'voz')
    const open = (await questionsOf(page, t.contentId)).length
    const decided = live(t.contentId)

    const listen = page.locator('[data-listen]')
    await expect(listen).toContainText(/Escuchar \d+:\d\d a \d+:\d\d/)
    await listen.click()
    await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 60_000 })
    await listen.click()
    await expect(playing(page)).toHaveAttribute('data-playing', 'false')
    await nothingFocused(page)
    await page.keyboard.press('r')
    await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 60_000 })
    await page.keyboard.press(' ')
    await expect(card(page).locator('[data-answer-effect]')).toHaveCount(3)

    await answer(page, option, option)
    expect(live(t.contentId), 'the answer is stored').toBeGreaterThan(decided)
    expect((await questionsOf(page, t.contentId)).length).toBeLessThan(open)

    await page.locator('[data-undo]').first().click()
    await askedAgain(page)
    expect(live(t.contentId), '«Deshacer» takes it back').toBe(decided)
    await nothingFocused(page)
    const saved = answerSaved(page)
    await page.keyboard.press(key)
    await saved
    await settled(page)
    expect(live(t.contentId), 'the key answers too').toBeGreaterThan(decided)
    await page.keyboard.press('Control+z')
    await askedAgain(page)
    expect(live(t.contentId), 'Ctrl+Z takes it back').toBe(decided)
  }
  const grouped = await freshTrack(page, voice)
  await markSections(page, grouped.contentId)
  await openTrack(page, grouped)
  if (await card(page).locator('[data-answer="split"]').count()) {
    await card(page).locator('[data-answer="split"]').click()
    await expect(page.locator('[data-question-card][data-group]')).toHaveCount(0)
  } else test.info().annotations.push({ type: 'note', description: 'no adjacent voice stretches on the chosen track' })
})

test('a track list read while an answer is being saved never takes the question off the screen', async ({ page }) => {
  await home(page)
  const t = await freshTrack(page, (_, qs) => qs.filter((q) => q.kind === 'voz').length >= 3 && !qs.some((q) => q.kind === 'grilla' || q.kind === 'compas'))
  await markSections(page, t.contentId)
  await openTrack(page, t)
  await expect(card(page)).toHaveAttribute('data-kind', 'voz')

  // the list asked for after the first answer is held back until the second answer is being saved
  let letList = (): void => {}
  let letAnswer = (): void => {}
  let lists = 0
  let answers = 0
  const listHeld = new Promise<void>((asked) => {
    void page.route('**/api/rekordbox-review/review-list', async (route) => {
      if (lists++) return route.fallback()
      const res = await route.fetch({ timeout: LONG })
      const body = (await res.json()) as { tracks: Row[] }
      body.tracks.find((x) => x.contentId === t.contentId)!.status = 'desactualizado' // as if it had caught the track half-way
      const go = new Promise<void>((r) => { letList = r })
      asked()
      await go
      await route.fulfill({ response: res, json: body })
    })
  })
  // the first answer may be either; the second is one that changes its block, the kind the screen waits for
  await answer(page, 'si', 'si')
  await listHeld
  const shown = (await questionsOf(page, t.contentId)) as Array<Q & { keeps?: string[]; seconds: number }>
  const changes = [...shown].sort((a, b) => a.seconds - b.seconds)[0]!.keeps?.includes('si') ? 'no' : 'si'
  await page.route('**/api/rekordbox-review/decision', async (route) => {
    if (answers++) return route.fallback()
    await new Promise<void>((r) => { letAnswer = r })
    await route.continue()
  })
  await card(page).locator(`[data-answer="${changes}"]`).click()
  await expect(page.locator('[data-testid="dudas-busy"]')).toBeVisible()
  const arrived = page.waitForResponse('**/api/rekordbox-review/review-list')
  letList()
  await arrived
  await page.waitForTimeout(1500)
  await expect(card(page), 'the question stays while its answer is saved').toBeVisible()
  await expect(page.locator('[data-preparing]')).toHaveCount(0)
  letAnswer()
  await settled(page)
  await expect(page.locator('[data-preparing]')).toHaveCount(0)
})

test('voice: an answer that confirms what is there moves on at once and calculates nothing', async ({ page }) => {
  await home(page)
  type Keeping = Q & { keeps?: string[] }
  const keeping = (qs: Q[]): boolean => (qs as Keeping[]).some((q) => q.kind === 'voz' && q.keeps?.length)
  const t = await freshTrack(page, (_, qs) => keeping(qs) && !qs.some((q) => q.kind === 'grilla' || q.kind === 'compas' || q.kind === 'frase'))
  await markSections(page, t.contentId)
  await openTrack(page, t)
  await expect(card(page)).toHaveAttribute('data-kind', 'voz')
  if (await card(page).locator('[data-answer="split"]').count()) await card(page).locator('[data-answer="split"]').click()
  const calculated = (): string => readJson(join(SANDBOX, 'data', 'harm_plans', `${t.contentId}.json`)).computed_at
  const before = { at: calculated(), open: (await questionsOf(page, t.contentId)).length, decided: live(t.contentId) }

  // the server is held back: the screen moves on all the same
  let letIt = (): void => {}
  await page.route('**/api/rekordbox-review/decision', async (route) => {
    await new Promise<void>((r) => { letIt = r })
    await route.continue()
  })
  const stretch = await page.locator('[data-listen]').innerText() // «Escuchar 1:02 a 1:18»: which question is on screen
  await card(page).locator('[data-answer="no_se_puede"]').click()
  if (before.open > 1) await expect(page.locator('[data-listen]')).not.toHaveText(stretch)
  else await expect(card(page)).toHaveCount(0)
  await expect(page.locator('[data-testid="dudas-busy"], [data-working]')).toHaveCount(0)
  expect(live(t.contentId), 'not saved yet: the screen did not wait').toBe(before.decided)
  const saved = answerSaved(page)
  letIt()
  await saved
  await page.unroute('**/api/rekordbox-review/decision')
  expect(live(t.contentId)).toBeGreaterThan(before.decided)
  expect((await questionsOf(page, t.contentId)).length).toBe(before.open - 1)
  expect(calculated(), 'nothing was calculated').toBe(before.at)

  await nothingFocused(page)
  const undone = answerSaved(page)
  await page.keyboard.press('Control+z')
  await undone
  await askedAgain(page)
  expect(live(t.contentId)).toBe(before.decided)
  expect((await questionsOf(page, t.contentId)).length).toBe(before.open)
  expect(calculated(), 'taking it back calculates nothing either').toBe(before.at)
})

test('phrase: only after the sections, when the marks disagree - keep it, move it, or close it', async ({ page }) => {
  await home(page)
  // a phrase question already answered (the sandbox carries the real decisions) is rightly never asked again
  const answered = (contentId: string): boolean => ((readJson(join(DECISIONS, `${contentId}.json`))?.decisions ?? []) as Array<{ kind: string; revoked_at?: string | null }>).some((d) => d.kind === 'frase' && !d.revoked_at)
  const calm = (x: Row, qs: Q[]): boolean => !answered(x.contentId) && !qs.some((q) => q.kind === 'grilla' || q.kind === 'compas')
  const fourth = async (key: string): Promise<number> => (await post<{ sections: { slots: Array<{ ms: number }> } }>(page, 'preview', { key })).sections.slots[3]!.ms
  for (const how of ['keep', 'move'] as const) {
    const t = await freshTrack(page, calm)
    await markSections(page, t.contentId, [0, 0, 0, 4])
    await openTrack(page, t)
    await expect(card(page)).toHaveAttribute('data-kind', 'frase')
    const before = await fourth(t.key)
    await answer(page, 'candidate', how === 'keep' ? 'candidate-0' : 'move')
    expect((await questionsOf(page, t.contentId)).filter((q) => q.kind === 'frase'), 'asked once').toEqual([])
    if (how === 'keep') expect(await fourth(t.key)).toBe(before)
    else expect(await fourth(t.key)).not.toBe(before)
  }
  const split = await freshTrack(page, calm)
  await markSections(page, split.contentId, [0, 0, 4, 4])
  await openTrack(page, split)
  await expect(card(page)).toHaveAttribute('data-kind', 'frase')
  await answer(page, 'no_se_puede', 'close')
  expect((await questionsOf(page, split.contentId)).filter((q) => q.kind === 'frase')).toEqual([])
})

test('compás: each candidate, «fix the grid» and closing it', async ({ page }) => {
  await home(page)
  const donor = fabricate('donor').contentId as string
  const t = await freshTrack(page, (x, qs) => x.contentId !== donor && !qs.some((q) => q.kind === 'grilla'))
  const file = join(DECISIONS, `${t.contentId}.json`)
  const original = existsSync(file) ? readFileSync(file) : null
  for (const [option, button] of [['candidate', 'candidate-0'], ['candidate', 'candidate-1'], ['no_se_puede', 'close'], ['fix_grid', 'fix_grid']] as const) {
    if (original) cpSync(join(DECISIONS_SOURCE, `${t.contentId}.json`), file)
    else rmSync(file, { force: true })
    fabricate('recompute', t.contentId)
    fabricate('block', t.contentId, donor)
    await openTrack(page, t)
    await expect(card(page)).toHaveAttribute('data-kind', 'compas')
    await answer(page, option, button)
    if (option !== 'fix_grid') expect((await questionsOf(page, t.contentId)).filter((q) => q.kind === 'compas'), `${button} closes it`).toEqual([])
  }
})

test('shifted grid: it goes first; «Dejarla así» leaves it and «Ya la corregí» measures again', async ({ page }) => {
  await home(page)
  for (const button of ['dejar_asi', 'fix_grid'] as const) {
    const t = await freshTrack(page, (_, qs) => !qs.some((q) => q.kind === 'compas'))
    fabricate('gridoffset', t.contentId, 'fresh') // the plan says the kicks are 115 ms off the grid
    await openTrack(page, t)
    await expect(screen(page)).toHaveAttribute('data-step-kind', 'grilla')
    await expect(page.locator('[data-grid-steps]')).toContainText('0:00,000')
    // «I fixed it»: a corrected grid makes the plan out of date, so it is measured again (here the grid did not move)
    if (button === 'fix_grid') fabricate('stale', t.contentId)
    await answer(page, button, button)
    await expect(page.locator('[data-question-card][data-kind="grilla"]')).toHaveCount(0)
    expect((await questionsOf(page, t.contentId)).filter((q) => q.kind === 'grilla')).toEqual([])
  }
})

// --------------------------------------------------------------------------------------------- a new track, to the end
test('a new track: prepared, sections, questions, written, «Completo» - stays so when recalculated, and a write can be undone', async ({ page }) => {
  await home(page)
  // «new music» is a track of the new folder: its plan is the one PHA computes on its own
  const t = (await tracks(page)).find((x) => x.source === 'new' && (x.status === 'vigente' || x.status === 'desactualizado') && x.inRekordbox && x.hasGrid && x.sectionsState !== 'completas' && !x.manualEdit && !x.audioMissing && !x.flags.some((f) => f.code === 'GRID_OFFSET') && !used.has(x.contentId)) as Row
  expect(t, 'the sandbox has a track from the new folder').toBeTruthy()
  used.add(t.contentId)
  fabricate('unplan', t.contentId)

  // the server may compute it again on its own before the screen finishes loading, so what the screen is told is held
  // at «no plan yet» (what the server answers until then) for this one look
  let held = true
  await alter<{ tracks: Array<Row & { planMissing?: boolean }> }>(page, 'review-list', (body) => {
    if (!held) return
    const mine = body.tracks.find((x) => x.contentId === t.contentId)!
    mine.status = 'pendiente_de_reanalisis'
    mine.planMissing = true
  })
  await home(page)
  await page.locator('[data-search]').fill(t.name)
  await expect(page.locator(`[data-row=${JSON.stringify(t.key)}] [data-row-action]`), 'waiting for its plan, already to be marked').toContainText('Marcar secciones')
  await expect(page.locator('[data-errors]'), 'is not a system error').toHaveCount(0)
  held = false
  await post(page, 'recalculate', { contentId: t.contentId }) // what the server does on its own when an analysis finishes
  await expect.poll(async () => (await entryOf(page, t.contentId)).status, { timeout: LONG }).toBe('vigente')

  await openTrack(page, t)
  await expect(page.locator('[data-sections-step]').getByText(/^0:00 de/)).toBeVisible({ timeout: 120_000 })
  for (const key of ['1', '2', '3', '4']) {
    await page.keyboard.press('ArrowRight'); await page.keyboard.press('ArrowRight')
    await page.keyboard.press(key)
  }
  await page.locator('[data-sections-save]').click()
  await expect(page.locator('[data-sections-step]')).toHaveCount(0, { timeout: LONG })
  await page.waitForTimeout(3000)
  for (let i = 0; i < 20 && (await card(page).count()); i++) {
    const kind = await card(page).getAttribute('data-kind')
    await card(page).locator(kind === 'voz' ? '[data-answer="no"]' : '[data-answer="candidate-0"]').click()
    await settled(page)
  }
  await expect(page.locator('[data-ready]')).toBeVisible()
  await page.locator('[data-ready] [data-play]').click()
  await expect(playing(page)).toHaveAttribute('data-playing', 'true', { timeout: 60_000 })
  await page.locator('[data-ready] [data-play]').click()
  await page.locator('[data-see-ready]').click()

  await expect(page.locator('[data-write-screen]')).toBeVisible()
  const confirm = page.locator('[data-write-confirm]')
  await expect(confirm).toBeVisible({ timeout: LONG })
  await compared(page)
  await expect(confirm, 'not without the backup').toBeDisabled()
  // the first time it comes with one track marked, and the rest is one click away
  const all = page.locator('[data-write-all]')
  if (await all.count()) {
    await expect(page.locator('[data-write-mark]:checked')).toHaveCount(1)
    await all.click()
  }
  const row = page.locator(`[data-write-row=${JSON.stringify(t.key)}]`)
  await row.locator('[data-write-toggle]').click()
  await expect(row.locator('[data-write-after] [data-write-section="Intro"]')).toBeVisible()
  await expect(row.locator('[data-write-changes]')).toContainText('Se agrega')
  await row.locator('[data-row-open]').click()
  await expect(screen(page)).toBeVisible()
  await page.locator('[data-see-ready]').click()
  await expect(row).toBeVisible({ timeout: LONG })
  await compared(page)
  // some yes and some no: only this one is written
  if (await all.count()) await all.click()
  const marks = page.locator('[data-write-mark]:checked')
  for (const box of await page.locator(`[data-write-row]:not([data-write-row=${JSON.stringify(t.key)}]) [data-write-mark]`).all()) {
    if (await box.isChecked()) await box.uncheck()
  }
  await expect(marks).toHaveCount(1)
  await expect(row.locator('[data-write-mark]')).toBeChecked()
  // what the screen says it will write is what ends up written
  const shown = (await post<{ tracks: Array<{ after: { strip: Array<{ ms: number }>; sections: Array<{ ms: number }> } }> }>(page, 'write-screen', { keys: [t.key] })).tracks[0]!
  await expect(confirm).toBeDisabled()
  await page.locator('[data-write-backup]').check()
  await expect(confirm).toContainText('Escribir 1 track')
  await confirm.click()
  await expect(page.locator('[data-write-result]')).toContainText('1 track escrito y revisado', { timeout: LONG })
  await expect(row, 'what was written leaves the list').toHaveCount(0, { timeout: LONG })
  const inRekordbox = fabricate('livecues', t.contentId) as unknown as { memory: number[]; hot: Record<string, number> }
  expect(inRekordbox.memory.length).toBeGreaterThan(0)
  expect(Object.keys(inRekordbox.hot).length).toBeGreaterThan(0)
  const ordered = (ms: number[]): number[] => [...ms].sort((x, y) => x - y)
  expect(ordered(inRekordbox.memory), 'the memory cues shown are the ones written').toEqual(ordered(shown.after.strip.map((c) => c.ms)))
  expect(ordered(Object.values(inRekordbox.hot)), 'and the section hot cues').toEqual(ordered(shown.after.sections.map((c) => c.ms)))

  await openTrack(page, t)
  await expect(page.locator('[data-complete]')).toBeVisible()
  // the time of the write is asked for apart and costs a Python start (~5 s on its own)
  await expect(page.locator('[data-summary="En Rekordbox"]')).toContainText('escrito hoy a las', { timeout: LONG })
  await page.locator('[data-back-bottom]').click()
  await expect(page.locator('[data-prepare-list]')).toBeVisible()

  // out of date with nothing visible changing: still «Completos», and opening it recalculates and leaves it complete
  fabricate('stale', t.contentId)
  await home(page)
  await page.locator('[data-count="completos"]').click()
  await expect(page.locator(`[data-row=${JSON.stringify(t.key)}]`)).toBeVisible()
  await openTrack(page, t)
  await expect.poll(async () => (await entryOf(page, t.contentId)).status, { timeout: LONG }).toBe('vigente')
  await expect(page.locator('[data-complete]')).toBeVisible({ timeout: LONG })

  // a hot cue moved by hand in Rekordbox stops the track; «Tomar mi cambio» makes it the mark
  fabricate('movehotcue', t.contentId, 'B', String(inRekordbox.hot['2']! + 3000)) // pad B (Kind 2), still before the next one
  await openTrack(page, t)
  await expect(screen(page)).toHaveAttribute('data-step-kind', 'manual')
  await page.locator('[data-take-hotcue]').click()
  await expect(page.locator('[data-take-hotcue-result]')).toContainText('nueva marca', { timeout: 120_000 })

  // «Deshacer la última escritura»: asks, can be cancelled, and puts Rekordbox back
  await home(page)
  await page.locator('[data-count="listos"]').click()
  const undo = async (): Promise<void> => {
    await page.locator('[data-write-more]').click()
    await page.locator('[data-menu="undo"]').click()
  }
  await undo()
  await page.getByRole('dialog', { name: 'Deshacer la última escritura' }).getByRole('button', { name: 'Cancelar' }).click()
  await expect(page.locator('[data-undo-write-confirm]')).toHaveCount(0)
  await undo()
  await page.locator('[data-undo-write-confirm]').click()
  await expect(page.locator('[data-undo-write-result]')).toBeVisible({ timeout: LONG })
  await expect(page.locator('[data-write-empty]'), 'while the list is read again, nothing is claimed to be empty').toHaveCount(0)
})

type Loops = { outdated: boolean; playlists: Array<{ loop: number | string; name: string; willBeCreated: boolean; entries: Array<{ contentId: string }> }> }
type View = { tree: Array<{ name: string; contentIds: string[] }>; tracks: Record<string, { title: string }> }
const loopBackups = (): number => readdirSync(join(SANDBOX, 'appdata', 'Pioneer', 'rekordbox')).filter((f) => /^master\.db\.pha_loops_.*\.bak$/.test(f)).length
/** Writes the loop playlists as the rule gives them now (sandbox only), whatever state the run left them in. */
async function loopsUpToDate(page: Page): Promise<Loops> {
  let state = await get<Loops>(page, 'loop-playlists-state')
  if (state.outdated) {
    const expected = Object.fromEntries(state.playlists.filter((p) => p.willBeCreated).map((p) => [String(p.loop), p.entries.map((e) => e.contentId)]))
    expect((await post<{ ok?: boolean; message?: string }>(page, 'loop-playlists-write', { expected, confirm: true })).ok).not.toBe(false)
    state = await get<Loops>(page, 'loop-playlists-state')
  }
  return state
}

test('the write screen lists the saved plans at once and can write only once Rekordbox has been read', async ({ page }) => {
  await home(page)
  // one ready track of its own: run alone, the copy may hold none
  const t = await freshTrack(page, (x, qs) => x.sectionsState !== 'completas' && !qs.length)
  await markSections(page, t.contentId)
  await home(page)
  await expect(value(page, 'listos'), 'there is something to write').not.toHaveText('0')
  let answer = (): void => {}
  const held = new Promise<void>((go) => { answer = go })
  await page.route('**/api/rekordbox-review/write-screen', async (r) => { await held; await r.continue() })
  await page.locator('[data-count="listos"]').click()
  const rows = page.locator('[data-write-row]')
  await expect(rows.first()).toBeVisible()
  await expect(page.locator('[data-write-comparing]')).toContainText('Comparando con lo que ya tiene Rekordbox')
  await expect(page.locator('[data-write-confirm]')).toBeDisabled()
  await expect(page.locator('[data-write-confirm]')).toHaveText('Comparando…')
  await expect(rows.first().locator('[data-write-mark]')).toBeDisabled()
  await expect(rows.first().locator('[data-write-strip]')).toHaveAttribute('aria-label', /Colores de principio a fin: \S/)
  const places = async (): Promise<Array<[string | null, number]>> => Promise.all((await rows.all()).slice(0, 4).map(async (r): Promise<[string | null, number]> => [await r.getAttribute('data-write-row'), Math.round((await r.boundingBox())!.y)]))
  await page.waitForTimeout(1500) // the screen's own entrance has finished
  const before = await places()
  answer()
  await compared(page)
  await expect(page.locator('[data-rekordbox-state]')).toContainText('Rekordbox está cerrado')
  if (!(await page.locator('[data-write-first]').count())) expect(await places(), 'nothing moved when the comparison arrived').toEqual(before)
})

test('only the loop playlists behind: who enters and who leaves is on screen before the button, and that is what gets written', async ({ page }) => {
  // a track the rule can judge (all its sections marked) is what can be put into a playlist by hand
  await home(page)
  const t = await freshTrack(page, (x) => x.sectionsState !== 'completas')
  await markSections(page, t.contentId)
  const before = await loopsUpToDate(page)
  const numeric = before.playlists.filter((p) => p.willBeCreated && typeof p.loop === 'number')
  const from = numeric.find((p) => p.entries.some((e) => e.contentId !== t.contentId)) ?? numeric.find((p) => p.entries.length > 0)!
  expect(from, 'the sandbox has a track in a loop playlist').toBeTruthy()
  const out = (from.entries.find((e) => e.contentId !== t.contentId) ?? from.entries[0]!).contentId
  const to = numeric.find((p) => p !== from && !p.entries.some((e) => e.contentId === t.contentId))!
  const names = (await get<View>(page, 'playlist-view')).tracks
  // the person takes one track out of a playlist and puts another into one: PHA's own store, Rekordbox not touched yet
  await post(page, 'loop-playlists-decide', { loop: from.loop, contentId: out, action: 'exclude' })
  await post(page, 'loop-playlists-decide', { loop: to.loop, contentId: t.contentId, action: 'pin' })

  const sent: string[] = []
  let letWrite = (): void => {}
  await page.route('**/api/rekordbox-review/loop-playlists-write', async (r) => {
    const dry = (r.request().postDataJSON() as { dryRun?: boolean }).dryRun
    sent.push(dry ? 'dry' : 'real')
    if (!dry) await new Promise<void>((go) => { letWrite = go })
    return r.continue()
  })
  await page.route('**/api/rekordbox-review/write', (r) => { sent.push('cues'); return reply(r, { ok: false }, 500) })
  await alter<{ tracks: Array<{ wouldWrite?: boolean }> }>(page, 'review-list', (body) => { for (const x of body.tracks) x.wouldWrite = false })
  await home(page)
  await page.locator('[data-count="listos"]').click()

  const moved = (contentId: string, way: 'enter' | 'leave') => page.locator(`[data-write-other="${contentId}"] [data-loops-${way}]`)
  await expect(moved(out, 'leave')).toContainText(from.name, { timeout: LONG })
  await expect(moved(t.contentId, 'enter')).toContainText(to.name)
  await expect(page.locator(`[data-write-other="${out}"]`)).toContainText(names[out]!.title)
  const button = page.locator('[data-write-confirm]')
  await expect(button).toContainText('playlists de loops')
  await expect(button, 'not without the backup').toBeDisabled()
  expect(sent.filter((x) => x !== 'dry'), 'seen, and nothing written yet').toEqual([])

  const backups = loopBackups()
  await page.locator('[data-write-backup]').check()
  await button.click()
  await expect(page.locator('[data-writing]'), 'said while it writes').toContainText('No abras Rekordbox')
  await expect(button, 'no button to press twice').toHaveCount(0)
  await expect.poll(() => sent.includes('real'), { timeout: LONG }).toBe(true)
  letWrite()
  await expect(page.locator('[data-write-done]')).toContainText('Playlists de loops actualizadas', { timeout: LONG })
  expect(sent.filter((x) => x !== 'dry'), 'one write, of the playlists alone').toEqual(['real'])
  expect(loopBackups(), 'the automatic backup was made').toBe(backups + 1)
  const inRekordbox = async (name: string): Promise<string[]> => (await get<View>(page, 'playlist-view')).tree.find((n) => n.name === name)?.contentIds ?? []
  expect(await inRekordbox(to.name)).toContain(t.contentId)
  expect(await inRekordbox(from.name)).not.toContain(out)
  await expect(page.locator('[data-write-other]'), 'nothing left to show').toHaveCount(0, { timeout: LONG })

  await post(page, 'loop-playlists-decide', { loop: from.loop, contentId: out, action: 'clear' })
  await post(page, 'loop-playlists-decide', { loop: to.loop, contentId: t.contentId, action: 'clear' })
  await loopsUpToDate(page)
})

test('if what changes in the playlists cannot be worked out, it is said and they are not touched', async ({ page }) => {
  const sent: string[] = []
  await alter<{ tracks: Array<{ wouldWrite?: boolean }> }>(page, 'review-list', (body) => { for (const x of body.tracks) x.wouldWrite = false })
  await page.route('**/api/rekordbox-review/loop-playlists-write', (r) => { sent.push((r.request().postDataJSON() as { dryRun?: boolean }).dryRun ? 'dry' : 'real'); return reply(r, { ok: false, message: 'falla simulada' }, 500) })
  await home(page)
  await page.locator('[data-count="listos"]').click()
  await expect(page.locator('[data-loops-failed]')).toContainText('no se van a tocar: falla simulada', { timeout: LONG })
  await expect(page.locator('[data-write-confirm]'), 'there is nothing else to write').toHaveCount(0)
  expect(sent).not.toContain('real')
})

test('every kind of question and every answer the backend declares was clicked for real', async ({ page }) => {
  const declared = await get<{ optionsByKind: Record<string, string[]> }>(page, 'question-list')
  expect(Object.keys(declared.optionsByKind).sort(), 'a new kind of question needs a test here').toEqual([...DUDA_KINDS].sort())
  const missing = Object.entries(declared.optionsByKind).flatMap(([k, options]) => options.map((o) => `${k}:${o}`)).filter((x) => !exercised.has(x))
  expect(missing, 'declared by the backend but not clicked').toEqual([])
})

// ------------------------------------------------------------------------------------------------ outside this redesign

test('Preparar · «Sin analizar»: search again, select, analyse the selected and all, and «Actualizar» scans the folder again', async ({ page }) => {
  const added: Array<{ items: Array<{ audioPath: string; label: string }> }> = []
  const tracks = [1, 2, 3].map((i) => ({ content_id: `9000${i}`, path: `C:\\fixture\\sin-analizar-${i}.wav`, title: `Sin analizar ${i}`, artist: 'PHA' }))
  let searches = 0
  await page.route('**/api/rekordbox-review/unanalyzed-tracks', (r) => { searches++; return reply(r, { ok: true, rekordboxOpen: false, available: true, tracks }) })
  await page.route('**/api/pha-analysis/queue/add', (r) => { added.push(r.request().postDataJSON() as (typeof added)[number]); return reply(r, { ok: true }, 202) })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await page.locator('[data-unanalyzed]').click()
  await expect(page.getByText('Tracks de Rekordbox sin analizar (3)')).toBeVisible({ timeout: 60_000 })

  const before = searches
  await page.getByRole('button', { name: 'Volver a buscar en Rekordbox' }).click()
  await expect.poll(() => searches).toBeGreaterThan(before)

  const analyseSelected = page.getByRole('button', { name: /^Analizar seleccionados/ })
  await expect(analyseSelected, 'nothing chosen yet').toHaveCount(0)
  await page.getByLabel(/Sin analizar 2/).check()
  await expect(analyseSelected).toHaveText('Analizar seleccionados (1)')
  await page.getByLabel(/Sin analizar 2/).uncheck()
  await expect(analyseSelected).toHaveCount(0)
  await page.getByLabel(/Sin analizar 1/).check(); await page.getByLabel(/Sin analizar 3/).check()
  await analyseSelected.click()
  await expect(page.getByText('2 tracks en la cola: mirá el progreso abajo.')).toBeVisible()
  expect(added.at(-1)?.items.map((i) => i.audioPath), 'only the chosen ones are queued').toEqual([tracks[0]!.path, tracks[2]!.path])
  await page.getByRole('button', { name: 'Analizar todos (3)' }).click()
  await expect(page.getByText('3 tracks en la cola: mirá el progreso abajo.')).toBeVisible()
  expect(added.at(-1)?.items).toHaveLength(3)

  // «Actualizar» also scans the library folder again
  const scanned = page.waitForResponse((r) => r.url().includes('/library-scan'), { timeout: 120_000 })
  await expect(page.locator('[data-refresh]'), 'the list has to have arrived').toBeEnabled({ timeout: LONG })
  await page.locator('[data-refresh]').click()
  expect((await scanned).ok()).toBe(true)
})

test('Ajustes · «Revisar el sistema»: run the check and open the list of backups', async ({ page }) => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Ajustes').click()
  const card = page.locator('[data-settings="health"]')
  const run = card.getByRole('button', { name: 'Revisar', exact: true })
  await run.click()
  await expect(card.getByRole('status'), 'the check finishes with one line').toContainText(/listo|escribir/i, { timeout: 120_000 })
  await expect(run).toBeEnabled()
  await expect(card.locator('[data-check][data-status="ok"]'), 'what is right stays folded').toHaveCount(0)
  await card.getByRole('button', { name: 'Ver detalle' }).click()
  await expect(card.locator('[data-check]')).toHaveCount(10)
  const list = card.getByRole('button', { name: /Ver la lista \(de la más vieja a la más nueva\)/ })
  if (await list.count()) {
    await list.click()
    await expect(card.getByRole('button', { name: 'Ocultar la lista' })).toBeVisible()
    await card.getByRole('button', { name: 'Ocultar la lista' }).click()
    await expect(list).toBeVisible()
  } else test.info().annotations.push({ type: 'note', description: 'the sandbox has no backups yet: the list button is not offered' })
  await card.getByRole('button', { name: 'Ocultar detalle' }).click()
  await expect(card.locator('[data-check][data-status="ok"]')).toHaveCount(0)
})

test('Ajustes · «Revisar el sistema»: a failure stays open on its line, and a check that cannot run says so', async ({ page }) => {
  const check = (id: string, label: string, status: string, fix = '') => ({ id, label, status, message: `${label}: simulado.`, fix })
  const health = { ok: false, ready_to_write: false, generated_at: '2026-01-01T00:00:00', summary: 'Hay cosas para arreglar antes de escribir.', backups: { count: 0, total_mb: 0, files: [] },
    checks: [check('master_db', 'Base de datos', 'fail', 'Abrí Rekordbox una vez.'), check('decisions', 'Respuestas guardadas', 'ok')] }
  let broken = false
  await page.route('**/api/rekordbox-review/health', (r) => r.fulfill(broken ? { status: 500, contentType: 'application/json', body: '{"ok":false,"message":"simulado"}' } : { contentType: 'application/json', body: JSON.stringify({ ok: true, health }) }))
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Ajustes').click()
  const card = page.locator('[data-settings="health"]')
  await card.getByRole('button', { name: 'Revisar', exact: true }).click()
  await expect(card.locator('[data-check="master_db"]')).toContainText('Qué hacer: Abrí Rekordbox una vez.')
  await expect(card.locator('[data-check="decisions"]')).toHaveCount(0)
  broken = true
  await card.getByRole('button', { name: 'Revisar', exact: true }).click()
  await expect(card.getByRole('alert')).toContainText('No se pudo revisar el sistema.')
  await expect(card.locator('[data-check="master_db"]'), 'what was on screen is not erased').toBeVisible()
})

