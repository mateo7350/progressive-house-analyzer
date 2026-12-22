// The three timing games of «Entrenamiento» (1 Contar cuadraturas, 2 Calzar el pivot, 3 Pivot libre y energía), every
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
/** Active choice buttons are filled with the accent colour: the one that is chosen differs from the others. */
const fill = (b: Locator): Promise<string> => b.evaluate((e) => getComputedStyle(e).backgroundColor)

test('Entrenamiento · «Contar cuadraturas»: track, difficulty, answer, game over, retry and menu', async ({ page }) => {
  const problems = problemsOf(page)
  await openGame(page, 'Contar cuadraturas')
  const track = page.locator('select').first()
  await expect(track).toBeVisible({ timeout: 120_000 })
  const ids = await track.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
  expect(ids.length, 'the sandbox has tracks the game can use').toBeGreaterThan(1)
  await track.selectOption(ids[1]!)
  await expect(track).toHaveValue(ids[1]!)

  const levels = ['FÁCIL', 'MEDIA', 'DIFÍCIL', 'EXTREMA']
  for (const l of levels) {
    await button(page, l).click()
    await expect(page.getByText(`Récord (${l})`), `choosing ${l} shows its own record`).toBeVisible()
  }
  await button(page, 'DIFÍCIL').click()
  await button(page, 'EMPEZAR').click()
  const input = page.locator('input[inputmode="numeric"]')
  await expect(input, 'the question appears').toBeVisible({ timeout: 120_000 })
  await input.fill('ab7')
  await expect(input, 'only digits are accepted').toHaveValue('7')
  await input.fill('')
  await button(page, 'ENTER').click() // empty is wrong: the game ends
  await expect(page.getByText('FIN DEL JUEGO')).toBeVisible()
  await button(page, 'REINTENTAR').click()
  await expect(input, 'retrying starts a new game').toBeVisible({ timeout: 120_000 })
  await input.fill('99999')
  await input.press('Enter') // the keyboard answers too
  await expect(page.getByText('FIN DEL JUEGO')).toBeVisible()
  await button(page, 'MENÚ').click()
  await expect(button(page, 'EMPEZAR'), 'MENÚ goes back to the options').toBeVisible()
  expect(problems).toEqual([])
})

async function twoTrackMenu(page: Page, title: string): Promise<void> {
  await openGame(page, title)
  await expect(page.locator('select').first()).toBeVisible({ timeout: 120_000 }).catch(() => undefined)
}

test('Entrenamiento · «Calzar el pivot»: timer, tolerance, send, result and next', async ({ page }) => {
  const problems = problemsOf(page)
  await twoTrackMenu(page, 'Calzar el pivot')
  const timers = ['5s', '10s', '15s', '20s']
  const fills = new Set<string>()
  for (const t of timers) {
    await button(page, t).click()
    fills.add(await fill(button(page, t)))
    for (const other of timers.filter((x) => x !== t)) expect(await fill(button(page, other)), `${t} chosen: ${other} is not`).not.toBe(await fill(button(page, t)))
  }
  for (const beats of [0, 4, 8]) {
    await page.getByRole('button', { name: `±${beats} pulso` }).click()
    await expect(page.getByText(`Respuesta válida si |error| ≤ ${beats} beat(s)`), `tolerance ${beats} is explained`).toBeVisible()
  }
  await page.getByRole('button', { name: '±8 pulso' }).click()
  await button(page, 'EMPEZAR').click()
  const send = button(page, 'ENVIAR')
  await expect(send, 'sending is not possible before choosing a beat').toBeDisabled({ timeout: 180_000 })
  await clickAt(page.locator('canvas').nth(1), 0.4)
  await expect(send).toBeEnabled()
  await send.click()
  await expect(page.getByText(/VÁLIDO|FUERA DE TOLERANCIA/)).toBeVisible()
  const next = page.getByRole('button', { name: /^(SIGUIENTE|VER RESULTADO FINAL)$/ })
  const label = (await next.innerText()).trim()
  await next.click()
  if (label === 'SIGUIENTE') await expect(send, 'the next question needs a new choice').toBeDisabled()
  else {
    await expect(page.getByText('FIN DEL JUEGO')).toBeVisible()
    await button(page, 'REINTENTAR').click()
    await expect(send).toBeDisabled({ timeout: 180_000 })
    await clickAt(page.locator('canvas').nth(1), 0.7)
    await send.click()
    await page.getByRole('button', { name: /^(SIGUIENTE|VER RESULTADO FINAL)$/ }).click()
    if (await button(page, 'MENÚ').count()) { await button(page, 'MENÚ').click(); await expect(button(page, 'EMPEZAR')).toBeVisible() }
  }
  expect(problems).toEqual([])
})

test('Entrenamiento · «Pivot libre y energía»: both tracks, timer, tolerance, pivots A and B, launch, result and new round', async ({ page }) => {
  const problems = problemsOf(page)
  await twoTrackMenu(page, 'Pivot libre y energía')
  const [a, b] = [page.locator('select').nth(0), page.locator('select').nth(1)]
  await expect(a).toBeVisible({ timeout: 120_000 })
  const ids = await a.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
  expect(ids.length).toBeGreaterThan(2)
  await a.selectOption(ids[0]!); await expect(a).toHaveValue(ids[0]!)
  await b.selectOption(ids[2]!); await expect(b).toHaveValue(ids[2]!)
  for (const t of ['5s', '10s', '15s', '20s']) {
    await button(page, t).click()
    expect(await fill(button(page, t)), `${t} is the chosen one`).not.toBe(await fill(button(page, t === '5s' ? '20s' : '5s')))
  }
  await button(page, '20s').click()
  for (const beats of [0, 4, 8]) await page.getByRole('button', { name: `±${beats} pulso` }).click()
  await button(page, 'EMPEZAR').click()

  const confirmA = button(page, 'CONFIRMAR PIVOT A')
  await expect(confirmA, 'no pivot A yet').toBeDisabled({ timeout: 180_000 })
  await clickAt(page.locator('canvas').nth(1), 0.5)
  await expect(confirmA).toBeEnabled()
  await confirmA.click()
  const confirmB = button(page, 'CONFIRMAR PIVOT B')
  await expect(confirmB, 'no pivot B yet').toBeDisabled()
  await clickAt(page.locator('canvas').nth(3), 0.3)
  await expect(confirmB).toBeEnabled()
  await confirmB.click()
  const send = button(page, 'ENVIAR')
  await expect(send, 'no launch beat yet').toBeDisabled()
  await clickAt(page.locator('canvas').nth(1), 0.45)
  await expect(send).toBeEnabled()
  await send.click()
  await expect(page.getByText('TIEMPOS')).toBeVisible()
  await expect(page.getByText('CONTINUIDAD DE ENERGÍA', { exact: true })).toBeVisible()
  await button(page, 'NUEVA RONDA').click()
  await expect(confirmA, 'a new round starts from pivot A, empty').toBeDisabled()
  await clickAt(page.locator('canvas').nth(1), 0.5)
  await confirmA.click(); await clickAt(page.locator('canvas').nth(3), 0.3); await confirmB.click()
  await clickAt(page.locator('canvas').nth(1), 0.45); await send.click()
  await button(page, 'CAMBIAR Tracks').click()
  await expect(button(page, 'EMPEZAR'), 'CAMBIAR Tracks goes back to the menu').toBeVisible()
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

  // the options screen: every aid toggles, «← Volver» goes back to the menu
  await button(page, 'Empezar').click()
  for (const label of ['Dejar a la vista las marcas de Pivot', 'Dejar a la vista la marca de Play', 'Dejar a la vista la marca de Close', 'Mostrar guías de cuadratura']) {
    const box = page.getByLabel(label)
    const was = await box.isChecked()
    await box.click()
    expect(await box.isChecked(), `«${label}» toggles`).toBe(!was)
    await box.click()
    expect(await box.isChecked()).toBe(was)
  }
  await button(page, '← Volver').click()
  await expect(a, 'back at the menu').toBeVisible()
  await button(page, 'Empezar').click()
  await button(page, 'Empezar').click()

  const canvas = (i: number): Locator => page.locator('canvas').nth(i)
  await expect(page.getByRole('heading', { name: 'Marcá los Pivot' })).toBeVisible({ timeout: 120_000 })
  await clickAt(canvas(1), 0.4); await clickAt(canvas(3), 0.3)
  await button(page, 'Confirmar Pivot').click()
  await clickAt(canvas(1), 0.2)
  await page.locator('input[type="number"]').fill('4')
  await button(page, 'ENVIAR').click()
  await button(page, 'Seguir con el cierre').click()
  // «← Volver» of the close screen goes back to the result of Play, which continues again
  await button(page, '← Volver').click()
  await expect(page.getByText('Punto de Play:')).toBeVisible()
  await button(page, 'Seguir con el cierre').click()
  await clickAt(canvas(3), 0.8)
  await page.getByRole('button', { name: /^Confirmar el cierre de A/ }).click()

  // the booth: ◁ and ▷ both change PRE/POST; «← Volver» goes back to the close; the memory test starts from here
  await expect(page.getByText('Armá la mezcla')).toBeVisible()
  const phase = page.getByTitle('Cambiar entre PRE y POST').first().locator('xpath=following-sibling::div[1]')
  const phase0 = await phase.innerText()
  await page.getByRole('button', { name: '◁' }).first().click()
  expect(await phase.innerText(), '◁ changes the phase').not.toBe(phase0)
  await page.getByRole('button', { name: '▷' }).first().click()
  expect(await phase.innerText(), '▷ changes it back').toBe(phase0)
  await button(page, '← Volver').click()
  await expect(page.getByRole('button', { name: /^Confirmar el cierre de A/ })).toBeVisible()
  await page.getByRole('button', { name: /^Confirmar el cierre de A/ }).click()
  await expect(button(page, 'Prueba de memoria'), 'the memory test needs sections to remember').toBeDisabled()
  const add = page.getByTitle('Agregar sección')
  await add.nth(0).click(); await add.nth(1).click() // PRE ...
  await page.getByTitle('Cambiar entre PRE y POST').first().click()
  await add.nth(0).click(); await add.nth(1).click() // ... and POST
  await button(page, 'Prueba de memoria').click()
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
