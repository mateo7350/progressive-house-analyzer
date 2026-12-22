// «Preparar» and «Ajustes», every control clicked for real in the sandbox (:5199). Nothing analysed or written for real: the
// analysis queue is a stand-in where a click would start work.
import { type Locator, type Page, type Route } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)

const json = (route: Route, body: unknown, status = 200): Promise<void> => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
const nav = (page: Page, label: string): Locator => page.locator('nav button', { hasText: label }).first()
const problemsOf = (page: Page): string[] => {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(`uncaught exception: ${e.message.slice(0, 300)}`))
  return problems
}

test('Preparar · «Sin analizar»: search again, select, analyse the selected and all, and «Volver a revisar la carpeta»', async ({ page }) => {
  const problems = problemsOf(page)
  const added: Array<{ items: Array<{ audioPath: string; label: string }> }> = []
  const tracks = [1, 2, 3].map((i) => ({ content_id: `9000${i}`, path: `C:\\fixture\\sin-analizar-${i}.wav`, title: `Sin analizar ${i}`, artist: 'PHA' }))
  let searches = 0
  await page.route('**/api/rekordbox-review/unanalyzed-tracks', (r) => { searches++; return json(r, { ok: true, rekordboxOpen: false, available: true, tracks }) })
  await page.route('**/api/pha-analysis/queue/add', (r) => { added.push(r.request().postDataJSON() as (typeof added)[number]); return json(r, { ok: true }, 202) })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await page.locator('main button', { hasText: /^Sin analizar$/ }).click()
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

  // «Volver a revisar la carpeta» scans the library folder again and says what it found
  const scan = page.getByRole('button', { name: 'Volver a revisar la carpeta' })
  await scan.click()
  await expect(scan, 'the scan finishes').toBeEnabled({ timeout: 120_000 })
  expect(problems).toEqual([])
})

test('Ajustes · «Revisar el sistema»: run the check and open the list of backups', async ({ page }) => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Ajustes').click()
  const run = page.getByRole('button', { name: 'Revisar ahora' })
  await run.click()
  await expect(page.getByText(/Qué hacer:|Comprueba|listo|escribir/i).first()).toBeVisible({ timeout: 120_000 })
  await expect(run, 'the check finishes').toBeEnabled({ timeout: 120_000 })
  const list = page.getByRole('button', { name: /Ver la lista \(de la más vieja a la más nueva\)/ })
  if (await list.count()) {
    await list.click()
    await expect(page.getByRole('button', { name: 'Ocultar la lista' })).toBeVisible()
    await page.getByRole('button', { name: 'Ocultar la lista' }).click()
    await expect(list).toBeVisible()
  } else test.info().annotations.push({ type: 'note', description: 'the sandbox has no backups yet: the list button is not offered' })
})

const rows = (page: Page): Locator => page.locator('[data-review-view] [data-track-row]')
async function openZone(page: Page, z: 'revisar' | 'escribir' | 'avisos'): Promise<void> {
  if ((await page.locator(`[data-zone="${z}"]`).count()) === 0) await nav(page, 'Preparar').click()
  await page.waitForFunction(() => { const n = document.querySelector('[data-zone="revisar"] [data-zone-count]'); return !!n && n.textContent !== '…' }, null, { timeout: 300_000 })
  await page.locator(`[data-zone="${z}"]`).click()
  await expect(page.locator(`[data-review-view="${z}"]`)).toBeVisible()
}

test('Preparar · list: «Actualizar», «Filtros», playlists, kind chips, «Empezar a responder» and the question controls', async ({ page }) => {
  const problems = problemsOf(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await openZone(page, 'revisar')
  const refresh = page.getByRole('button', { name: /^(Actualizar|Actualizando…)$/ })
  await refresh.click()
  await expect(page.getByRole('button', { name: 'Actualizar', exact: true }), 'the refresh finishes').toBeEnabled({ timeout: 300_000 })

  // «Filtros» opens the playlist buttons; choosing one narrows the list, «Todas» brings everything back
  const filters = page.getByRole('button', { name: /^Filtros/ })
  await filters.click()
  await expect(filters).toHaveAttribute('aria-expanded', 'true')
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 })
  const all = await rows(page).count()
  const todas = page.locator('button:not([data-filter-pill])', { hasText: /^Todas \(\d+\)$/ })
  await expect(todas).toBeVisible()
  const groups = todas.locator('xpath=following-sibling::button')
  expect(await groups.count(), 'the playlists of the library are offered').toBeGreaterThan(0)
  const narrowed: number[] = []
  for (let i = 0; i < Math.min(await groups.count(), 4); i++) {
    await groups.nth(i).click()
    narrowed.push(await rows(page).count())
    expect(narrowed.at(-1)!, 'a playlist never shows more than the whole list').toBeLessThanOrEqual(all)
  }
  await todas.click()
  await expect(rows(page), '«Todas» brings every track back').toHaveCount(all)
  await filters.click()
  await expect(filters).toHaveAttribute('aria-expanded', 'false')

  // every kind chip of the zone card opens that kind of question; each question has its own controls
  const seen: string[] = []
  const chips = await page.locator('[data-zone-kind]').evaluateAll((els) => els.map((e) => e.getAttribute('data-zone-kind')))
  for (const kind of chips) {
    await page.locator(`[data-zone-kind="${kind}"]`).click()
    const start = page.locator('[data-start-queue]')
    if (await start.count()) await start.click()
    else await rows(page).first().click()
    const card = page.locator('[data-question-card]').first()
    if (!(await card.count())) continue
    seen.push(kind as string)
    const listen = card.locator('[data-answer="listen"]')
    if (await listen.count()) {
      await listen.click(); await card.locator('[data-answer="replay"]').click()
    }
    if (kind === 'frase') {
      await card.locator('[data-frase-sections]').click()
      await expect(page.locator('[data-sections-draft], [data-sections-panel], [data-section-slot]').first(), 'the sections panel opens').toBeVisible({ timeout: 60_000 })
    }
    if (kind === 'over_limit') {
      await card.locator('[data-answer="open_cues"]').click()
      await expect(page.getByRole('complementary', { name: 'Cues del track' })).toBeVisible()
      await page.getByRole('complementary', { name: 'Cues del track' }).click({ position: { x: 4, y: 4 } }) // the backdrop closes it
      await expect(page.getByRole('complementary', { name: 'Cues del track' })).toHaveCount(0)
    }
    if (kind === 'voz' && (await card.locator('[data-answer="split"]').count())) {
      await card.locator('[data-answer="split"]').click()
      await expect(page.locator('[data-question-card][data-group]'), 'split: no longer a group').toHaveCount(0)
    }
  }
  test.info().annotations.push({ type: 'kinds', description: seen.join(',') })
  expect(seen.length, 'at least one kind of question was reachable').toBeGreaterThan(0)
  expect(problems).toEqual([])
})

test('Preparar · open track: previous/next, player (listen full, CUE, jumps, Secciones), cues panel, help and «Sacar track»', async ({ page }) => {
  const problems = problemsOf(page)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await openZone(page, 'escribir')
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 })
  expect(await rows(page).count()).toBeGreaterThan(2)
  await rows(page).first().click()
  const name = page.locator('[data-track-name]').first()
  await expect(name).toBeVisible({ timeout: 60_000 })
  const first = (await name.innerText()).trim()
  await expect(page.locator('[data-nav-prev]'), 'the first track has no previous').toBeDisabled()
  await page.locator('[data-nav-next]').click()
  await expect.poll(async () => (await name.innerText()).trim()).not.toBe(first)
  await page.locator('[data-nav-prev]').click()
  await expect.poll(async () => (await name.innerText()).trim()).toBe(first)

  // the player of the track
  const full = page.getByRole('button', { name: 'Escuchar completo' })
  await expect(full).toBeVisible({ timeout: 60_000 })
  await full.click()
  await expect(page.getByRole('button', { name: 'Volver al fragmento' })).toBeVisible()
  await expect(page.getByText('Reproduciendo el track completo.')).toBeVisible()
  await page.getByRole('button', { name: 'Volver al fragmento' }).click()
  await expect(page.getByText(/Fragmento alrededor del primer cue/)).toBeVisible()
  // in the full-track mode the seek bar is the position: the jumps move it by bars, forwards and back
  await full.click()
  const seekBar = page.locator('[data-review-view] input[type="range"]').first()
  await expect(seekBar).toBeEnabled({ timeout: 60_000 })
  const pos = async (): Promise<number> => Number(await seekBar.inputValue())
  await seekBar.fill('300')
  const rail = page.locator('[data-rail="detail"]').first()
  await expect(rail).toBeVisible()
  // each jump goes to the first cue ± that many bars (not relative to where the player is): the four land in order
  const landed: Record<string, number> = {}
  for (const j of ['◀◀ −8 compases', '◀ −4 compases', '+4 compases ▶', '+8 compases ▶▶']) {
    await page.getByRole('button', { name: j }).click()
    await page.waitForTimeout(400)
    landed[j] = await pos()
  }
  expect(landed['◀ −4 compases']!, '−4 is after −8').toBeGreaterThanOrEqual(landed['◀◀ −8 compases']!)
  expect(landed['+4 compases ▶']!, '+4 is after −4').toBeGreaterThan(landed['◀ −4 compases']!)
  expect(landed['+8 compases ▶▶']!, '+8 is after +4').toBeGreaterThan(landed['+4 compases ▶']!)
  await page.getByRole('button', { name: 'CUE', exact: true }).click() // snaps to the nearest beat without playing
  const b = (await rail.boundingBox())!
  const dragFrom = await pos()
  await page.mouse.move(b.x + b.width * 0.7, b.y + b.height / 2)
  await page.mouse.down(); await page.mouse.move(b.x + b.width * 0.3, b.y + b.height / 2, { steps: 5 }); await page.mouse.up()
  await expect.poll(async () => Math.abs((await pos()) - dragFrom), 'dragging the waveform moves the position').toBeGreaterThan(0)
  await page.getByRole('button', { name: 'Volver al fragmento' }).click()
  const sections = page.locator('[data-sections-toggle]')
  if (await sections.count()) {
    await sections.click()
    await expect(sections).toHaveText('Salir de Secciones')
    await sections.click()
    await expect(sections).toHaveText('Secciones')
  }

  // the cues panel: opens, its box swallows clicks, the backdrop closes it
  const panel = page.getByRole('complementary', { name: 'Cues del track' })
  await page.locator('[data-cues-panel-open]').click()
  await expect(panel).toBeVisible()
  await panel.getByText('Cues del track').click() // inside: stays open
  await expect(panel).toBeVisible()
  await panel.click({ position: { x: 4, y: 4 } })
  await expect(panel).toHaveCount(0)

  // «?» help
  const help = page.getByRole('button', { name: /./ }).filter({ hasText: /^\?$/ }).first()
  if (await help.count()) {
    await help.click()
    await expect(help).toHaveAttribute('aria-expanded', 'true')
    await help.click()
    await expect(help).toHaveAttribute('aria-expanded', 'false')
  }

  // «Escribir en Rekordbox» of the open track asks the server for the plan of THAT track alone (stopped here: nothing is written)
  const planRequests: Array<{ keys: string[]; confirm?: boolean }> = []
  await page.route('**/api/rekordbox-review/write', (r) => { planRequests.push(r.request().postDataJSON() as (typeof planRequests)[number]); return json(r, { message: 'plan simulado: no se escribe' }, 500) })
  const write = page.getByRole('button', { name: 'Escribir en Rekordbox', exact: true }).first()
  if (await write.isEnabled()) {
    await write.click()
    await expect.poll(() => planRequests.length).toBeGreaterThan(0)
    expect(planRequests[0]!.keys, 'only the open track').toHaveLength(1)
    expect(planRequests.some((q) => q.confirm), 'nothing was confirmed for writing').toBe(false)
  }

  // «Sacar track» of the open track: asks, and cancelling removes nothing
  await page.getByRole('button', { name: 'Sacar track', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Cancelar' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(name).toHaveText(first)
  expect(problems).toEqual([])
})

test('Preparar · «Sacar track» that fails says so and closes with «Cerrar»; a track over the limit offers «Elegir cues a quitar»', async ({ page }) => {
  const problems = problemsOf(page)
  // the server refuses every removal: nothing real is removed
  await page.route(/\/(delete-batch|forget-batch)$|\/api\/tracks\/[^/]+\/remove$/, (r) => json(r, { ok: false, message: 'no se pudo sacar (simulado)' }, 500))
  // one track reported over the limit, as the backend flags it when compression found no fit
  await page.route('**/api/rekordbox-review/review-list', async (route) => {
    const res = await route.fetch()
    const body = (await res.json()) as { tracks: Array<{ status: string; flags: unknown[]; proposedCues: number; name: string }> }
    const t = (body.tracks ?? []).find((x) => x.status === 'vigente')
    if (t) { t.flags = [...t.flags, { code: 'OVER_LIMIT', severity: 'review', reason_es: 'Más de 10 cues', data: {} }]; t.proposedCues = 12 }
    return route.fulfill({ response: res, json: body })
  })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await openZone(page, 'revisar')
  const chip = page.locator('[data-zone-kind="over_limit"]')
  await expect(chip, 'the track over the limit is a question of its own kind').toBeVisible({ timeout: 120_000 })
  await chip.click()
  await rows(page).first().click()
  const card = page.locator('[data-question-card][data-kind="over_limit"]')
  for (let i = 0; i < 14 && (await card.count()) === 0; i++) { // the track may have other questions first
    const next = page.locator('[data-queue-next]')
    if (!(await next.count()) || !(await next.isEnabled())) break
    await next.click(); await page.waitForTimeout(250)
  }
  await expect(card).toBeVisible({ timeout: 60_000 })
  await card.locator('[data-answer="open_cues"]').click()
  const panel = page.getByRole('complementary', { name: 'Cues del track' })
  await expect(panel).toBeVisible()
  await panel.getByRole('button', { name: '✕ Cerrar' }).click()
  await expect(panel).toHaveCount(0)

  await page.getByRole('button', { name: 'Sacar track', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  await expect(dialog.getByRole('button', { name: 'Sacar', exact: true })).toBeDisabled({ timeout: 120_000 })
  await dialog.getByText('Entiendo lo que va a pasar').click()
  await dialog.getByRole('button', { name: 'Sacar', exact: true }).click()
  await expect(dialog.getByText(/no se pudo sacar \(simulado\)/)).toBeVisible({ timeout: 60_000 })
  await dialog.getByRole('button', { name: 'Cerrar', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  expect(problems).toEqual([])
})

test('Preparar · Avisos: «Sacar» on a track that is not in Rekordbox asks first and cancelling removes nothing', async ({ page }) => {
  const problems = problemsOf(page)
  const removals: string[] = []
  await page.route(/\/(delete-batch|forget-batch)$|\/api\/tracks\/[^/]+\/remove$/, (r) => { removals.push(r.request().url()); return json(r, { ok: false, message: 'no se saca en esta prueba' }, 500) })
  // one track reported as never imported to Rekordbox, the way the backend labels it
  await page.route('**/api/rekordbox-review/review-list', async (route) => {
    const res = await route.fetch()
    const body = (await res.json()) as { tracks: Array<{ status: string; name: string }> }
    for (const t of (body.tracks ?? []).filter((x) => x.status === 'vigente')) t.status = 'no_importado_a_rekordbox' // some of them have questions: those stay questions
    return route.fulfill({ response: res, json: body })
  })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  const pill = page.locator('[data-zone-aviso="sin_importar"]') // the zone card offers each kind of aviso as a button
  await expect(pill).toBeVisible({ timeout: 120_000 })
  await pill.click()
  await openZone(page, 'avisos')
  const sacar = page.locator('[data-track-row] [role="button"]', { hasText: 'Sacar' }).first()
  await expect(sacar, 'a track not imported to Rekordbox can be taken out from the list').toBeVisible({ timeout: 120_000 })
  await sacar.click()
  const dialog = page.getByRole('dialog', { name: /^Sacar/ })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Cancelar' }).click()
  await expect(dialog).toHaveCount(0)
  await sacar.focus(); await page.keyboard.press('Enter') // the keyboard opens it too
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Cancelar' }).click()
  expect(removals, 'cancelling removes nothing').toEqual([])
  expect(problems).toEqual([])
})

test('Preparar · «Ver cambios — por tus respuestas de voz» opens and closes the list of what the voice answers changed', async ({ page }) => {
  const problems = problemsOf(page)
  // as if the plan before the voice answers had no cues: every cue of today's plan appeared with them
  await page.route('**/api/rekordbox-review/preview', async (route) => {
    const res = await route.fetch()
    const body = (await res.json()) as Record<string, unknown>
    if (route.request().method() === 'POST' && Array.isArray(body.after)) body.vocalBefore = []
    return route.fulfill({ response: res, json: body })
  })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await openZone(page, 'escribir')
  await rows(page).first().click()
  const toggle = page.getByRole('button', { name: /^Ver cambios \(\d+\)/ })
  await expect(toggle).toBeVisible({ timeout: 120_000 })
  await toggle.click()
  await expect(page.getByText('apareció').first()).toBeVisible()
  await toggle.click()
  await expect(page.getByText('apareció')).toHaveCount(0)
  expect(problems).toEqual([])
})

test('Preparar · panel «Secciones de energía» with the mouse: Marcar acá, No la tiene, Quitar, marks too close, Guardar y siguiente, Salir', async ({ page }) => {
  const problems = problemsOf(page)
  const saved: Array<{ kind: string; items?: Array<{ tipo: string; answer: string }> }> = []
  await page.route('**/api/rekordbox-review/decision', (r) => {
    const body = r.request().postDataJSON() as (typeof saved)[number]
    if (body.kind !== 'secciones') return r.continue()
    saved.push(body)
    return json(r, { ok: true, message: 'Guardado (simulado en la prueba).' })
  })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await openZone(page, 'revisar')
  await page.waitForFunction(() => ![...document.querySelectorAll('main button')].some((b) => (b as HTMLElement).innerText.includes('Actualizando')), null, { timeout: 300_000 })
  await page.waitForTimeout(1500)
  await page.locator('[data-sections-session]').click()
  const name = page.locator('[data-track-name]').first()
  await expect(name).toBeVisible({ timeout: 60_000 })
  const first = (await name.innerText()).trim()
  if (!(await page.locator('[data-sections-panel]').count())) await page.locator('[data-sections-toggle]').click()
  await expect(page.locator('[data-sections-panel]')).toBeVisible()
  const slot = (tipo: string): Locator => page.locator(`[data-section-slot="${tipo}"]`)
  const value = async (tipo: string): Promise<string> => (await slot(tipo).locator('[data-section-value]').innerText()).trim()
  const T = ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro']
  await expect(slot(T[0]!).getByRole('button', { name: /^Marcar acá/ }), 'the blocks have loaded').toBeEnabled({ timeout: 90_000 })
  await page.waitForFunction(() => { const m = [...document.body.innerText.matchAll(/(\d+:\d{2}) \/ (\d+:\d{2})/g)]; return m.length > 0 && m.every((x) => x[2] !== '0:00') }, null, { timeout: 180_000 })
  const overview = page.locator('[data-rail="overview"]').first()
  const goTo = async (frac: number): Promise<void> => { const b = (await overview.boundingBox())!; await overview.click({ position: { x: b.width * frac, y: b.height / 2 } }); await page.waitForTimeout(500) }
  const markHere = (i: number): Promise<void> => slot(T[i]!).getByRole('button', { name: /^Marcar acá/ }).click()

  await goTo(0.1); await markHere(0)
  expect(await value(T[0]!), '«Marcar acá» marks where the line is').toMatch(/^\d+:\d{2} \(compás \d+\)$/)
  // the same place again for the next transition: too close to the other mark, the screen asks first
  await markHere(1)
  const confirm = page.locator('[data-section-confirm]')
  await expect(confirm).toBeVisible()
  await page.locator('[data-section-confirm-no]').click()
  await expect(confirm).toHaveCount(0)
  expect(await value(T[1]!), '«No» leaves it unmarked').toBe('sin marcar')
  await markHere(1)
  await page.locator('[data-section-confirm-yes]').click()
  await expect(confirm).toHaveCount(0)
  expect(await value(T[1]!), '«Sí, marcar ahí» marks it').toMatch(/^\d+:\d{2}/)
  // «Quitar» takes a mark off; «No la tiene» says the track has no such transition
  await slot(T[1]!).getByRole('button', { name: 'Quitar' }).click()
  expect(await value(T[1]!)).toBe('sin marcar')
  await slot(T[3]!).getByRole('button', { name: /^No la tiene/ }).click()
  expect(await value(T[3]!)).toBe('este track no la tiene')
  await slot(T[3]!).getByRole('button', { name: 'Quitar' }).click()
  expect(await value(T[3]!)).toBe('sin marcar')
  // marks in order, far apart, and the track is ready to save
  await goTo(0.3); await markHere(1)
  await goTo(0.55); await markHere(2)
  await goTo(0.8); await markHere(3)
  for (const t of T) expect(await value(t), `${t} is marked`).toMatch(/^\d+:\d{2}/)
  // save together and go on to the next track
  const next = page.locator('[data-sections-save-next]')
  await expect(next).toBeEnabled()
  await next.click()
  await expect.poll(() => saved.length, 'the four marks were sent together').toBe(1)
  expect(saved[0]!.items!.map((i) => i.tipo)).toEqual(T)
  await expect.poll(async () => (await name.innerText()).trim(), 'it goes on to the next track').not.toBe(first)
  // leaving the marking: the panel closes
  if (!(await page.locator('[data-sections-panel]').count())) await page.locator('[data-sections-toggle]').click()
  await expect(page.locator('[data-sections-panel]')).toBeVisible()
  await page.getByRole('button', { name: 'Salir de Secciones' }).first().click()
  await expect(page.locator('[data-sections-panel]')).toHaveCount(0)
  expect(problems).toEqual([])
})

test('Preparar · playlist buttons of «Filtros» narrow the list to one playlist and «Todas» brings it back', async ({ page }) => {
  const problems = problemsOf(page)
  // the sandbox library has no playlists of its own: the backend's answer is given two, the tracks split between them
  await page.route('**/api/rekordbox-review/review-list', async (route) => {
    const res = await route.fetch()
    const body = (await res.json()) as { tracks?: Array<{ groups?: string[] }>; groups?: unknown[] }
    const tracks = body.tracks ?? []
    tracks.forEach((t, i) => { t.groups = [i % 2 === 0 ? 'fx-uno' : 'fx-dos'] })
    const total = (id: string): number => tracks.filter((t) => t.groups?.[0] === id).length
    body.groups = [
      { id: 'fx-uno', name: 'Uno', kind: 'rekordbox', label: 'Uno', total: total('fx-uno') },
      { id: 'fx-dos', name: 'Dos', kind: 'rekordbox', label: 'Dos', total: total('fx-dos') },
    ]
    return route.fulfill({ response: res, json: body })
  })
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, 'Preparar').click()
  await openZone(page, 'revisar')
  const filters = page.getByRole('button', { name: /^Filtros/ })
  await filters.click()
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 })
  const todas = page.locator('button:not([data-filter-pill])', { hasText: /^Todas$/ })
  const uno = page.getByRole('button', { name: /^Uno \(\d+\)$/ })
  const dos = page.getByRole('button', { name: /^Dos \(\d+\)$/ })
  await expect(uno).toBeVisible()
  const all = await rows(page).count()
  await uno.click()
  const nUno = await rows(page).count()
  await dos.click()
  const nDos = await rows(page).count()
  expect(nUno + nDos, 'each track is in exactly one of the two playlists').toBe(all)
  expect(nUno, 'a playlist narrows the list').toBeLessThan(all)
  await todas.click()
  await expect(rows(page), '«Todas» brings every track back').toHaveCount(all)
  expect(problems).toEqual([])
})
