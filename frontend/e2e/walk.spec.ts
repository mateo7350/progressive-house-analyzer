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

// ---- coverage rule (2026-11-14, for good): every KIND of Dudas question and every ANSWER OPTION of each kind must be
// exercised with a real click by this file, or the last test fails. Add a new kind/option -> it fails until it has a case.
const OPTIONS: Record<(typeof DUDA_KINDS)[number], string[]> = {
  voz: ['si', 'no'],
  frase: ['candidate:0', 'candidate:1'],
  compas: ['candidate:0', 'candidate:1', 'fix_grid'],
  cue_conflict: ['shown'], // display-only: nothing to click, but it must be on screen
}
// persisted to a file (not memory): Playwright restarts the worker after a failed test and would lose the set
const COVERAGE_FILE = join(process.cwd(), 'e2e', 'exercised.json')
const readExercised = (): Set<string> => new Set<string>(existsSync(COVERAGE_FILE) ? (JSON.parse(readFileSync(COVERAGE_FILE, 'utf8')) as string[]) : [])
const exercised = { add: (k: string): void => { const s = readExercised(); s.add(k); writeFileSync(COVERAGE_FILE, JSON.stringify([...s])) }, has: (k: string): boolean => readExercised().has(k) }
const unknownOptions = new Set<string>()
const KNOWN_BUTTON = /^(Escuchar|Sí hay voz|No hay voz)$|\banclas?\b|Corregí la grilla/
const PY_ROOT = 'C:/progressive-house-analyzer'
const sandboxEnv = { ...process.env, APPDATA: join(SANDBOX, 'appdata'), PHA_SANDBOX_DIR: SANDBOX }
const fabricate = (...args: string[]): Record<string, unknown> =>
  JSON.parse(execFileSync(`${PY_ROOT}/.venv-rekordbox-audit/Scripts/python.exe`, ['-I', join(SANDBOX, 'scripts', 'dev', 'fabricate_gate_states_v1.py'), ...args], { env: sandboxEnv, encoding: 'utf8', timeout: 120_000 }).trim().split('\n').pop() ?? '{}') as Record<string, unknown>
/** The offline "Bloque D" run for one track (what answering a compás says will happen "en la próxima corrida"). */
const recompute = (contentId: string): void => { execFileSync(join(SANDBOX, '.venv', 'Scripts', 'python.exe'), [join(SANDBOX, 'scripts', 'product', 'harm_library_batch_v1.py'), '--content-id', contentId, '--json'], { cwd: SANDBOX, env: { ...sandboxEnv, PHA_REAL_DATA_ACCESS: '1' /* = "use ROOT/data"; ROOT is the sandbox, checked by the marker in beforeAll */ }, encoding: 'utf8', timeout: 600_000, maxBuffer: 64 * 1024 * 1024 }) }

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

const rows = (page: Page): Locator => page.locator('main button', { hasText: / cues/ })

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
  for (const filter of ['Con dudas', 'Sin dudas']) {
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
  expect(visited.size, 'distinct tracks visited').toBeGreaterThanOrEqual(213)
})

test('Dudas: every answer option of every compás / frase / voz question, in passes; conflicts are shown', async ({ page }) => {
  const w = watch(page)
  const answers = report.answers as Record<string, number>
  const bump = (k: string): void => { answers[k] = (answers[k] ?? 0) + 1 }
  const PASSES = 2 // every question has at most 2 answer options (voz: sí/no, compás/frase: 2 candidates)
  for (let pass = 0; pass < PASSES; pass++) {
    // every pass starts from the same human_decisions as the sandbox had before the walk (so each question can be answered again)
    rmSync(DECISIONS, { recursive: true, force: true })
    mkdirSync(DECISIONS, { recursive: true })
    for (const f of readdirSync(DECISIONS_BACKUP)) cpSync(join(DECISIONS_BACKUP, f), join(DECISIONS, f), { recursive: true })
    await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
    await openReview(page)
    await chooseStatusFilter(page, 'Con dudas')
    // the list shrinks as tracks get answered: remember the names up front and find each row by name
    const names = (await rows(page).evaluateAll((bs) => bs.map((b) => ((b as HTMLElement).innerText.split('\n')[0] ?? '').trim()))).filter(Boolean)
    const n = names.length
    for (const label of names) {
      const row = rows(page).filter({ hasText: label }).first()
      if (!(await row.count())) continue
      await row.click()
      await settle(page, 700)
      const dudasTab = page.locator('main button', { hasText: /^Dudas \(\d+\)/ }).first()
      if (!(await dudasTab.count())) continue
      await dudasTab.click()
      await page.waitForTimeout(400)
      for (let guard = 0; guard < 12; guard++) {
        // an answer in flight keeps its buttons disabled until the question leaves the list: wait for that, then look again
        await page.waitForFunction(() => ![...document.querySelectorAll('main button[disabled]')].some((b) => /hay voz|ancla/i.test((b as HTMLElement).innerText)), null, { timeout: 180_000 })
        const voz = page.locator('main button', { hasText: /^(Sí|No) hay voz$/ })
        const cands = page.locator('main button', { hasText: /\banclas?\b/ })
        await scanCards(page)
        if (await voz.count()) {
          const idx = pass % 2 // pass 0: Sí, pass 1: No, pass 2: Sí
          const btn = voz.nth(idx)
          exercised.add(`voz:${idx === 0 ? 'si' : 'no'}`)
          // an answer in flight keeps its buttons disabled: that must clear quickly, otherwise the UI is stuck
          bump(`voz:${idx === 0 ? 'si' : 'no'}`)
          await btn.click()
        } else if ((await cands.count()) > 0) {
          const idx = pass % (await cands.count())
          await expect(cands.nth(idx), `candidate buttons stayed disabled on «${label}» (pass ${pass})`).toBeEnabled({ timeout: 120_000 })
          bump(`candidate:${idx}`)
          exercised.add(`${(await cardKindOf(cands.nth(idx))) ?? 'unknown'}:candidate:${idx}`)
          await cands.nth(idx).click()
        } else break
        await settle(page, 900)
        // each answer makes the app re-read the whole library (~1 min): let it finish before the next click
        await page.waitForFunction(() => ![...document.querySelectorAll('main button')].some((b) => (b as HTMLElement).innerText.includes('Actualizando')), null, { timeout: 300_000 })
        const issues = await w.check()
        expect(issues, `pass ${pass} «${label}»: ${issues.join(' | ')}`).toEqual([])
      }
      const issues = await w.check()
      expect(issues, `pass ${pass} «${label}»: ${issues.join(' | ')}`).toEqual([])
    }
    report[`pass${pass}Tracks`] = n
    flush()
  }
  // leave the sandbox decisions as they were before the walk
  rmSync(DECISIONS, { recursive: true, force: true })
  mkdirSync(DECISIONS, { recursive: true })
  for (const f of readdirSync(DECISIONS_BACKUP)) cpSync(join(DECISIONS_BACKUP, f), join(DECISIONS, f), { recursive: true })
  flush()
  expect(Object.keys(answers).length, 'no answer was exercised').toBeGreaterThan(0)
})

async function apiJson(page: Page, route: string): Promise<Record<string, any>> { // eslint-disable-line @typescript-eslint/no-explicit-any
  return page.evaluate(async (r) => (await fetch(`/api/rekordbox-review/${r}`)).json() as Promise<Record<string, any>>, route) // eslint-disable-line @typescript-eslint/no-explicit-any
}

test('Dudas · compás (blocked tracks): listed in Review, every option clicked for real, plan recomputed blocked -> vigente', async ({ page }) => {
  const w = watch(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await settle(page, 1500)
  const before = await apiJson(page, 'review-list')
  type Row = { contentId: string; name: string; status: string; proposedCues: number; hasGrid: boolean }
  const picks = (before.tracks as Row[]).filter((t) => t.status === 'vigente' && t.hasGrid && t.contentId && t.proposedCues > 0).slice(0, 3)
  expect(picks.length, 'need 3 vigente tracks to fabricate blocked ones').toBe(3)
  const donor = fabricate('donor').contentId as string
  expect(donor, 'a donor plan with blocked_info').toBeTruthy()
  for (const t of picks) expect(fabricate('block', t.contentId, donor).ok, `fabricate block ${t.contentId}`).toBe(true)
  const [a, b, c] = picks as [Row, Row, Row]
  const compas: Record<string, unknown> = {}
  report.compas = compas

  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' }) // Dudas is fetched once at mount: reload to see the fabricated blocks
  await openReview(page)
  const mid = await apiJson(page, 'review-list')
  for (const t of [a, b, c]) {
    const e = (mid.tracks as Row[]).find((x) => x.contentId === t.contentId)
    expect(e?.status, `blocked track «${t.name}» must be IN the Review list with status bloqueado`).toBe('bloqueado')
  }
  await chooseStatusFilter(page, 'Con dudas')

  const openTrack = async (t: Row): Promise<void> => {
    const row = rows(page).filter({ hasText: t.name.trim() }).first()
    expect(await row.count(), `row of blocked track «${t.name}» is visible in "Con dudas"`).toBeGreaterThan(0)
    await row.click(); await settle(page, 700)
    await page.locator('main button', { hasText: /^Dudas \(\d+\)/ }).first().click(); await page.waitForTimeout(400)
    await scanCards(page)
  }
  const candidates = page.locator('main button', { hasText: /\banclas?\b/ })
  for (const [t, idx] of [[a, 0], [b, 1]] as const) {
    await openTrack(t)
    expect(await candidates.count(), 'compás offers >= 2 candidates (bar_votes)').toBeGreaterThanOrEqual(2)
    exercised.add(`${await cardKindOf(candidates.nth(idx))}:candidate:${idx}`)
    await candidates.nth(idx).click()
    await expect(candidates, 'the answered question leaves the list').toHaveCount(0, { timeout: 60_000 })
    expect(await w.check()).toEqual([])
  }
  // 3rd track: "Corregí la grilla" - the only option that acts on Rekordbox data (re-export grid + recompute)
  await openTrack(c)
  const fix = page.locator('main button', { hasText: /^Corregí la grilla/ }).first()
  await expect(fix).toBeVisible()
  exercised.add('compas:fix_grid')
  await fix.click()
  await expect(page.locator('[data-testid="fix-grid-result"]').first()).toContainText('ahora está', { timeout: 900_000 })
  compas.fixGridResult = await page.locator('[data-testid="fix-grid-result"]').first().innerText()
  expect(compas.fixGridResult).toContain('vigente')

  // answering a compás only records the decision; the plan changes on the next Bloque D run: run it, then re-read
  for (const t of [a, b]) recompute(t.contentId)
  const after = await apiJson(page, 'review-list')
  const questions = await apiJson(page, 'question-list')
  for (const [t, how] of [[a, 'candidate 0'], [b, 'candidate 1'], [c, 'Corregí la grilla']] as const) {
    const e = (after.tracks as Row[]).find((x) => x.contentId === t.contentId)
    compas[t.contentId] = { name: t.name, how, before: 'bloqueado', after: e?.status, proposedCues: e?.proposedCues }
    expect(e?.status, `«${t.name}» after ${how}`).toBe('vigente')
    expect(e?.proposedCues ?? 0, `«${t.name}» plan really recomputed (cues projected)`).toBeGreaterThan(0)
    expect((questions.questions as { contentId: string; kind: string }[]).some((q) => q.contentId === t.contentId && q.kind === 'compas'), `no open compás question left for «${t.name}»`).toBe(false)
  }
  expect(await w.check()).toEqual([])
  flush()
  // leave the sandbox decisions as they were before the walk (the fabricated tracks stay in the sandbox plan store)
  rmSync(DECISIONS, { recursive: true, force: true }); mkdirSync(DECISIONS, { recursive: true })
  for (const f of readdirSync(DECISIONS_BACKUP)) cpSync(join(DECISIONS_BACKUP, f), join(DECISIONS, f), { recursive: true })
})

test('COVERAGE: every kind of question and every answer option was exercised with a real click', () => {
  const declared = Object.keys(OPTIONS).sort()
  expect(declared, 'OPTIONS must list exactly the kinds the app declares (DUDA_KINDS): a new kind needs a case here').toEqual([...DUDA_KINDS].sort())
  const missing = declared.flatMap((k) => OPTIONS[k as keyof typeof OPTIONS].filter((o) => !exercised.has(`${k}:${o}`)).map((o) => `${k}:${o}`))
  report.coverage = { required: declared.flatMap((k) => OPTIONS[k as keyof typeof OPTIONS].map((o) => `${k}:${o}`)), exercised: [...readExercised()].sort(), missing, unknownOptions: [...unknownOptions] }
  flush()
  expect(unknownOptions.size, `buttons on a question card that the coverage table does not know (new option -> add it to OPTIONS and a case): ${[...unknownOptions].join(', ')}`).toBe(0)
  expect(missing, `not exercised: ${missing.join(', ')}`).toEqual([])
})
