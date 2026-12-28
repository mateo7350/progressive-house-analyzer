// Quality gate item 5: walk the real app in a real browser. Fails on ANY console error, uncaught exception, React
// error boundary, HTTP >= 400, invalid JSON from /api, failed request, or a visible contract-error notice.
//
//   (sandbox server running on :5199)   npx playwright test
import { type Page, type Locator } from '@playwright/test'
import { test, expect } from './fixtures'
import { existsSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: the walk is only allowed against the sandbox server on :5199`)
const SANDBOX = process.env.PHA_SANDBOX_DIR ?? 'C:\\phc\\gate'
const REPORT = join(process.cwd(), 'e2e', 'report.json')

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

const settle = async (page: Page, ms = 700): Promise<void> => {
  await page.waitForLoadState('networkidle', { timeout: 10_000 }).catch(() => { /* long polls keep the network busy */ })
  await page.waitForTimeout(ms)
}
const nav = (page: Page, label: string): Locator => page.locator('nav button', { hasText: label }).first()

const rows = (page: Page): Locator => page.locator('[data-track-row]')

test.beforeAll(() => {
  if (!existsSync(join(SANDBOX, '.gate_sandbox'))) throw new Error('the sandbox marker is missing: this is not the quality-gate sandbox')
})
test.afterAll(() => { flush() })

test('the five sections open without a single error', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 2500)
  const sections = report.sections as Record<string, string>
  for (const label of ['Biblioteca', 'Descubrir', 'Preparar', 'Entrenamiento', 'Ajustes']) {
    await nav(page, label).click()
    await settle(page, 2500)
    if (label === 'Preparar') { await page.locator('[data-unanalyzed]').click(); await settle(page, 1500) }
    sections[label] = 'opened'
    const issues = await w.check()
    expect(issues, `${label}: ${issues.join(' | ')}`).toEqual([])
  }
  flush()
})

test('Ajustes opens on top of the screen: what was there stays as it was, out of reach', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  const search = page.locator('[data-search]')
  await search.fill('zz sin resultados')
  await nav(page, 'Ajustes').click()
  await expect(page.locator('[data-settings-layer]')).toBeVisible()
  await expect(search, 'the screen under it is still there').toHaveValue('zz sin resultados')
  expect(await search.evaluate((e) => !!e.closest('[inert]')), 'and cannot be used').toBe(true)
  await nav(page, 'Preparar').click()
  await expect(page.locator('[data-settings-layer]')).toHaveCount(0)
  await expect(search).toHaveValue('zz sin resultados')
  expect(await search.evaluate((e) => !!e.closest('[inert]'))).toBe(false)
  expect(await w.check()).toEqual([])
})

test('Biblioteca: a Rekordbox playlist in its own order, its detail with waveform, the legend and the four phases', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Biblioteca').click()
  await page.locator('[data-playlist-rail] button', { hasText: 'Warm' }).click({ timeout: 90_000 })
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 })
  await page.getByRole('button', { name: 'Más opciones', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Qué significa cada color' }).click()
  await expect(page.locator('[data-color-legend]')).toBeInViewport()
  await page.getByRole('dialog').getByRole('button', { name: 'Cerrar' }).click()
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
    const confirm = button(page, 'Contestar')
    const back = page.getByRole('button', { name: 'Entrenamiento', exact: true }).last()
    const pick = (group: string, name: string): Promise<void> => page.getByRole('group', { name: group }).getByRole('button', { name, exact: true }).click()
    const time = (name: string): Promise<void> => pick('Tiempo por pregunta', name)
    const chances = (name: string): Promise<void> => pick('Vidas', name)
    const clock = page.locator('[data-clock]')
    const over = page.locator('[data-gameover]')
    const answer = async (right: boolean): Promise<string> => {
      await expect(confirm).toBeEnabled({ timeout: 5000 })
      const base = await swatch()
      await (right ? game.right : game.wrong)(page, base)
      await confirm.click()
      return base
    }

    // no time limit, 3 lives
    await time('Sin límite'); await chances('3'); await button(page, 'Empezar').click()
    await expect(page.locator('[data-glossary]'), 'the answers are not on screen while playing').toHaveCount(0)
    await expect(clock).toHaveCount(0)
    await expect(lives).toHaveAttribute('data-lives', '3')
    const first = await answer(true)
    await expect(streak).toHaveText('1')
    if (game.title === 'Colores compatibles') {
      await expect(page.locator('button[data-option]', { hasText: /Va: / })).toHaveCount(3)
      await expect(page.locator('button[data-option]', { hasText: /No va: / })).toHaveCount(3)
    }
    await expect(confirm).toBeEnabled({ timeout: 5000 })
    expect(await swatch(), 'the next question is another colour').not.toBe(first)
    await answer(false)
    await expect(streak).toHaveText('0')
    await expect(lives).toHaveAttribute('data-lives', '2')

    // leaving and coming back keeps what was chosen and the record; no lives limit = no hearts
    await back.click()
    await expect(page.locator('button', { hasText: game.title })).toContainText('Mejor racha 1')
    await page.locator('button', { hasText: game.title }).click()
    await expect(page.getByText('Tu récord: 1')).toBeVisible()
    await button(page, 'Empezar').click()
    await expect(lives).toHaveAttribute('data-lives', '3')
    await expect(clock).toHaveCount(0)
    await back.click()
    await page.locator('button', { hasText: game.title }).click()
    await chances('Sin límite'); await button(page, 'Empezar').click()
    await expect(lives).toHaveCount(0)
    await answer(false)
    await expect(confirm).toBeEnabled({ timeout: 5000 })

    // 1 life and 5 seconds: not answering ends the game
    await back.click()
    await page.locator('button', { hasText: game.title }).click()
    await chances('1'); await time('5 s'); await button(page, 'Empezar').click()
    await expect(clock).toHaveText(/^\d+,\d s$/)
    await expect(page.getByText('¡Se acabó el tiempo!')).toBeVisible({ timeout: 8000 })
    await expect(over).toBeVisible({ timeout: 5000 })
    await button(page, 'Otra vez').click()
    await expect(lives).toHaveAttribute('data-lives', '1')
    await answer(false)
    await expect(over).toBeVisible({ timeout: 5000 })
    await button(page, 'Cambiar opciones').click()
    await expect(page.locator('[data-glossary]')).toBeVisible()

    await back.click()
    await expect(page.getByRole('heading', { name: 'Entrenamiento' })).toBeVisible()
    expect(await w.check()).toEqual([])
  })
}

// ---- the three games on real tracks, played with the keyboard: one Enter answers once and the result stays on screen ----
const openGame = async (page: Page, title: string): Promise<void> => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Entrenamiento').click()
  await page.locator('button', { hasText: title }).click()
}

test('Entrenamiento · «Contar cuadraturas»: a wrong answer with Enter shows the result and waits', async ({ page }) => {
  const w = watch(page)
  await openGame(page, 'Contar cuadraturas')
  await button(page, 'Empezar').click()
  await page.locator('#pha-count').fill('999')
  await page.keyboard.press('Enter')
  const over = page.locator('[data-gameover]')
  await expect(over).toContainText('pusiste 999')
  await page.waitForTimeout(800)
  await expect(over, 'the same Enter did not start another round').toContainText('pusiste 999')
  await expect(button(page, 'Otra vez')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#pha-count')).toBeFocused()
  expect(await w.check()).toEqual([])
})

test('Entrenamiento · «Calzar el pivot»: arrows mark, Enter launches once and the result waits', async ({ page }) => {
  await openGame(page, 'Calzar el pivot')
  await button(page, 'Empezar').click()
  const launch = button(page, 'Lanzar acá')
  await expect(launch).toBeDisabled({ timeout: 90_000 })
  await page.keyboard.press('ArrowRight')
  await expect(launch).toBeEnabled()
  await page.keyboard.press('Enter')
  const next = page.getByRole('button', { name: /^(Siguiente|Otra vez)$/ })
  await expect(next).toBeFocused()
  await page.waitForTimeout(800)
  await expect(next, 'the same Enter did not go on by itself').toBeVisible()
  await expect(launch).toHaveCount(0)
})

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
  const cuesToggle = page.getByRole('checkbox', { name: 'Cues', exact: true })
  await expect(cuesToggle).toBeChecked()
  await button(page, 'Empezar').click()

  const canvas = (i: number): Locator => page.locator('canvas').nth(i)
  const legend = page.locator('[data-cue-legend]')
  await expect(page.getByText('Tocá la vista general de cada track para poner su pivot')).toBeVisible({ timeout: 120_000 })
  await expect(legend).toContainText('G/D · Em/Bm')
  const confirmPivot = button(page, 'Confirmar pivots')
  await expect(confirmPivot).toBeDisabled()
  await clickAt(canvas(1), 0.4); await clickAt(canvas(3), 0.3)
  await confirmPivot.click()

  await button(page, '← Volver').click()
  await expect(page.getByText('Tocá la vista general de cada track para poner su pivot')).toBeVisible()
  await confirmPivot.click()
  const send = button(page, 'Enviar')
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
  await cuesToggle.uncheck()
  await button(page, 'Empezar').click()
  await expect(page.getByText('Tocá la vista general de cada track para poner su pivot')).toBeVisible({ timeout: 120_000 })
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
    // the option is in the open track's «⋯», once the track list has been read
    const openPlanning = async (): Promise<void> => {
      const item = page.getByRole('menuitem', { name: 'Secciones para «Planificar una mezcla»' })
      await expect(async () => {
        await page.keyboard.press('Escape')
        await page.getByRole('button', { name: 'Más opciones del track' }).click()
        await item.click({ timeout: 3000 })
      }).toPass({ timeout: 120_000 })
    }
    await openPlanning()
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
    await openPlanning()
    await expect(limits, 'saved on disk').toContainText('(2)', { timeout: 120_000 })
    expect(await w.check()).toEqual([])
  } finally {
    restore()
  }
})
