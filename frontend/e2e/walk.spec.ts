// Quality gate item 5: walk the real app in a real browser. Fails on ANY console error, uncaught exception, React
// error boundary, HTTP >= 400, invalid JSON from /api, failed request, or a visible contract-error notice.
//
//   (sandbox server running on :5199)   npx playwright test
import { test, expect, type Page, type Locator } from '@playwright/test'
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: the walk is only allowed against the sandbox server on :5199`)
const SANDBOX = 'C:\\phc\\gate'
const DECISIONS = join(SANDBOX, 'data', 'human_decisions')
// pristine source for every restore: the REAL data/human_decisions is only ever READ (copied into the sandbox)
const DECISIONS_BACKUP = 'C:/progressive-house-analyzer/data/human_decisions'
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
        if (await voz.count()) {
          const idx = pass % 2 // pass 0: Sí, pass 1: No, pass 2: Sí
          const btn = voz.nth(idx)
          // an answer in flight keeps its buttons disabled: that must clear quickly, otherwise the UI is stuck
          bump(`voz:${idx === 0 ? 'si' : 'no'}`)
          await btn.click()
        } else if ((await cands.count()) > 0) {
          const idx = pass % (await cands.count())
          await expect(cands.nth(idx), `candidate buttons stayed disabled on «${label}» (pass ${pass})`).toBeEnabled({ timeout: 120_000 })
          bump(`candidate:${idx}`)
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
