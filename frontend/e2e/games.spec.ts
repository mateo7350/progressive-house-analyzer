// The three timing games of «Entrenamiento» (1 Contar cuadraturas, 2 Calzar el pivot, 3 Pivot libre), every
// control clicked for real in the sandbox (:5199); each click checks the effect it must have.
import { type Locator, type Page } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)

const button = (page: Page, name: string): Locator => page.getByRole('button', { name, exact: true })
// the games probe every track for its exported data (grid, phrases, waveform); a track without it answers 404 and is left out of the game
const problemsOf = (page: Page): string[] => {
  const problems: string[] = []
  page.on('response', (r) => { if (r.status() >= 400 && !(r.status() === 404 && /\/[a-z-]+\/[0-9a-f]+\.json$/.test(r.url()))) problems.push(`HTTP ${r.status()} ${r.url().slice(0, 160)}`) })
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) problems.push(`console.error: ${m.text().slice(0, 300)}`) })
  page.on('pageerror', (e) => problems.push(`uncaught exception: ${e.message.slice(0, 300)}`))
  return problems
}
async function openGame(page: Page, title: string): Promise<void> {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await page.locator('nav button', { hasText: 'Entrenamiento' }).first().click()
  await page.locator('button', { hasText: title }).first().click()
}
const clickAt = async (canvas: Locator, frac: number): Promise<void> => {
  await expect(canvas).toBeVisible({ timeout: 120_000 })
  const box = (await canvas.boundingBox())!
  await canvas.click({ position: { x: box.width * frac, y: box.height / 2 } })
}
/** Picks one answer of a setup question: it is the pressed one and every other of that question is not. */
async function choose(page: Page, question: string, name: string, all: string[]): Promise<void> {
  const group = page.getByRole('group', { name: question })
  await group.getByRole('button', { name, exact: true }).click()
  for (const other of all) await expect(group.getByRole('button', { name: other, exact: true }), `${name} chosen: ${other}`).toHaveAttribute('aria-pressed', String(other === name))
}

test('Entrenamiento · «Contar cuadraturas»: track, difficulty, answer, game over, retry and menu', async ({ page }) => {
  const problems = problemsOf(page)
  await openGame(page, 'Contar cuadraturas')
  const track = page.locator('select').first()
  await expect(track).toBeVisible({ timeout: 120_000 })
  const ids = await track.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
  expect(ids.length, 'the sandbox has tracks the game can use').toBeGreaterThan(1)
  await track.selectOption(ids[1]!)
  await expect(track).toHaveValue(ids[1]!)

  const levels = ['Fácil', 'Media', 'Difícil', 'Extrema']
  for (const level of levels) await choose(page, 'Dificultad', level, levels)
  await choose(page, 'Dificultad', 'Difícil', levels)
  await button(page, 'Empezar').click()
  const input = page.locator('#pha-count')
  await expect(input, 'the question appears').toBeVisible({ timeout: 120_000 })
  await input.fill('ab7')
  await expect(input, 'only digits are accepted').toHaveValue('7')
  await input.fill('')
  const over = page.locator('[data-gameover]')
  await button(page, 'Contestar').click() // empty is wrong: the game ends
  await expect(over).toContainText('pusiste nada')
  await button(page, 'Otra vez').click()
  await expect(input, 'trying again starts a new game').toBeVisible({ timeout: 120_000 })
  await input.fill('99999')
  await input.press('Enter') // the keyboard answers too
  await expect(over).toContainText('pusiste 99999')
  await button(page, 'Cambiar opciones').click()
  await expect(button(page, 'Empezar'), '«Cambiar opciones» goes back to them').toBeVisible()
  expect(problems).toEqual([])
})

test('Entrenamiento · «Calzar el pivot»: timer, tolerance, send, result and next', async ({ page }) => {
  const problems = problemsOf(page)
  await openGame(page, 'Calzar el pivot')
  const timers = ['5 s', '10 s', '15 s', '20 s']
  for (const s of timers) await choose(page, 'Tiempo para contestar', s, timers)
  const margins = ['Exacto', '±4 pulsos', '±8 pulsos']
  for (const m of margins) await choose(page, 'Margen', m, margins)
  await button(page, 'Empezar').click()
  const launch = button(page, 'Lanzar acá')
  await expect(launch, 'launching is not possible before choosing a beat').toBeDisabled({ timeout: 180_000 })
  await clickAt(page.locator('canvas').nth(1), 0.4)
  await expect(launch).toBeEnabled()
  await launch.click()
  // a valid launch goes on with «Siguiente»; one outside the margin ends the game
  const next = button(page, 'Siguiente')
  const again = button(page, 'Otra vez')
  await expect(next.or(again)).toBeVisible()
  await expect(page.locator('[role="status"]').filter({ hasText: /pulso|Terminaste/ }).first()).toBeVisible()
  if (await next.isVisible()) {
    await next.click()
    await expect(launch, 'the next question needs a new choice').toBeDisabled({ timeout: 180_000 })
  } else {
    await again.click()
    await expect(launch).toBeDisabled({ timeout: 180_000 })
    await clickAt(page.locator('canvas').nth(1), 0.7)
    await launch.click()
    await expect(next.or(again)).toBeVisible()
    if (await again.isVisible()) {
      await button(page, 'Cambiar opciones').click()
      await expect(button(page, 'Empezar')).toBeVisible()
    }
  }
  expect(problems).toEqual([])
})

test('Entrenamiento · «Pivot libre»: both tracks, timer, tolerance, pivots A and B, launch, result and new round', async ({ page }) => {
  const problems = problemsOf(page)
  await openGame(page, 'Pivot libre')
  const [a, b] = [page.locator('select').nth(0), page.locator('select').nth(1)]
  await expect(a).toBeVisible({ timeout: 120_000 })
  const ids = await a.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
  expect(ids.length).toBeGreaterThan(2)
  await a.selectOption(ids[0]!); await expect(a).toHaveValue(ids[0]!)
  await b.selectOption(ids[2]!); await expect(b).toHaveValue(ids[2]!)
  const timers = ['5 s', '10 s', '15 s', '20 s']
  for (const s of timers) await choose(page, 'Tiempo para lanzar', s, timers)
  const margins = ['Exacto', '±4 pulsos', '±8 pulsos']
  for (const m of margins) await choose(page, 'Margen', m, margins)
  await button(page, 'Empezar').click()

  const confirmA = button(page, 'Confirmar pivot A')
  await expect(confirmA, 'no pivot A yet').toBeDisabled({ timeout: 180_000 })
  await clickAt(page.locator('canvas').nth(1), 0.5)
  await expect(confirmA).toBeEnabled()
  await confirmA.click()
  const confirmB = button(page, 'Confirmar pivot B')
  await expect(confirmB, 'no pivot B yet').toBeDisabled()
  await clickAt(page.locator('canvas').nth(3), 0.3)
  await expect(confirmB).toBeEnabled()
  await confirmB.click()
  const send = button(page, 'Lanzar acá')
  await expect(send, 'no launch beat yet').toBeDisabled()
  await clickAt(page.locator('canvas').nth(1), 0.45)
  await expect(send).toBeEnabled()
  await send.click()
  const result = page.locator('[data-gameover]')
  await expect(result.getByText('Tiempo', { exact: true })).toBeVisible()
  await expect(result.getByText('Energía', { exact: true })).toBeVisible()
  await button(page, 'Otra ronda').click()
  await expect(confirmA, 'a new round starts from pivot A, empty').toBeDisabled()
  await clickAt(page.locator('canvas').nth(1), 0.5)
  await confirmA.click(); await clickAt(page.locator('canvas').nth(3), 0.3); await confirmB.click()
  await clickAt(page.locator('canvas').nth(1), 0.45); await send.click()
  await button(page, 'Cambiar tracks').click()
  await expect(button(page, 'Empezar'), '«Cambiar tracks» goes back to the options').toBeVisible()
  expect(problems).toEqual([])
})

test('Entrenamiento · «Planificar una mezcla» (options, returns, memory test from the booth and its loops)', async ({ page }) => {
  const problems = problemsOf(page)
  await openGame(page, 'Planificar una mezcla')
  await page.evaluate(() => localStorage.removeItem('mixtrainer.fullMixPlanning.guidance'))
  const [a, b] = [page.locator('select').nth(0), page.locator('select').nth(1)]
  await expect(a).toBeVisible({ timeout: 120_000 })
  const ids = await a.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
  const withCues: string[] = []
  for (const id of ids) {
    const body = (await (await page.request.get(`${BASE}/api/pha-analysis/memory-cues?trackId=${id}`)).json()) as { exists: boolean }
    if (body.exists) withCues.push(id)
    if (withCues.length === 2) break
  }
  expect(withCues.length, 'two tracks with a plan').toBe(2)
  await a.selectOption(withCues[0]!); await b.selectOption(withCues[1]!)

  // tracks and aids are one screen: every aid toggles, and «Empezar» starts from there
  for (const label of ['Pivot', 'Play', 'Close', 'Cues', 'Guías de cuadratura']) {
    const box = page.getByRole('checkbox', { name: label, exact: true })
    const was = await box.isChecked()
    await box.click()
    expect(await box.isChecked(), `«${label}» toggles`).toBe(!was)
    await box.click()
    expect(await box.isChecked()).toBe(was)
  }
  await button(page, 'Empezar').click()

  const canvas = (i: number): Locator => page.locator('canvas').nth(i)
  await expect(page.getByText('Tocá la vista general de cada track para poner su pivot')).toBeVisible({ timeout: 120_000 })
  await clickAt(canvas(1), 0.4); await clickAt(canvas(3), 0.3)
  await button(page, 'Confirmar pivots').click()
  await clickAt(canvas(1), 0.2)
  await page.locator('input[type="number"]').fill('4')
  await button(page, 'Enviar').click()
  await button(page, 'Seguir con el cierre').click()
  // «Volver» of the close screen goes back to the result of Play, which continues again
  await button(page, 'Volver').click()
  await expect(page.getByText('Punto de Play:')).toBeVisible()
  await button(page, 'Seguir con el cierre').click()
  await clickAt(canvas(3), 0.8)
  await page.getByRole('button', { name: /^Confirmar el cierre de A/ }).click()

  // the booth: ◁ and ▷ both change PRE/POST; «Volver» goes back to the close; the memory test starts from here
  await expect(page.getByText('Armá la mezcla')).toBeVisible()
  const phase = page.getByTitle('Cambiar entre PRE y POST').first().locator('xpath=following-sibling::div[1]')
  const phase0 = await phase.innerText()
  await page.getByRole('button', { name: 'Cambiar entre PRE y POST' }).first().click()
  expect(await phase.innerText(), '◁ changes the phase').not.toBe(phase0)
  await page.getByRole('button', { name: 'Cambiar entre PRE y POST' }).nth(1).click()
  expect(await phase.innerText(), '▷ changes it back').toBe(phase0)
  await button(page, 'Volver').click()
  await expect(page.getByRole('button', { name: /^Confirmar el cierre de A/ })).toBeVisible()
  await page.getByRole('button', { name: /^Confirmar el cierre de A/ }).click()
  const toPlan = button(page, 'Seguir')
  await expect(toPlan, 'the plan needs sections').toBeDisabled()
  const add = page.getByTitle('Agregar sección')
  await add.nth(0).click(); await add.nth(1).click() // PRE ...
  await page.getByTitle('Cambiar entre PRE y POST').first().click()
  await add.nth(0).click(); await add.nth(1).click() // ... and POST
  await toPlan.click()
  await button(page, 'Empezar la prueba de memoria').click()
  await expect(page.locator('canvas'), 'the memory test has no waveforms').toHaveCount(0)

  // the loop of a step: side, section, length and repetitions are each editable
  await page.getByRole('button', { name: '+ Agregar paso de mezcla' }).first().click()
  await button(page, '+ Agregar loop').click()
  const loop = button(page, 'Quitar loop').locator('xpath=ancestor::div[1]')
  const side = loop.locator('select').nth(0)
  await side.selectOption('B')
  await expect(side).toHaveValue('B')
  await button(page, '+ agregar sección A').click()
  await page.getByPlaceholder('#').nth(0).fill('1'); await page.getByPlaceholder('Q').nth(0).fill('1')
  await side.selectOption('A')
  const section = loop.locator('select').nth(1)
  await section.selectOption({ index: 1 })
  expect(await section.inputValue(), 'a section of that side is chosen').not.toBe('')
  const length = loop.getByRole('textbox').nth(0); const count = loop.getByRole('textbox').nth(1)
  await length.fill('2'); await expect(length).toHaveValue('2')
  await count.fill('3'); await expect(count).toHaveValue('3')
  expect(problems).toEqual([])
})
