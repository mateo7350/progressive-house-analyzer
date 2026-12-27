// «Biblioteca» (read-only parts): search, filters, check, selection, detail, phases and the «Sacar track» dialog closed
// every way, clicked for real in the sandbox (:5199). Nothing here removes anything: the dialog is only ever cancelled.
import { type Page } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)

const rows = (page: Page) => page.locator('[data-playlist-table] [data-track-row]')
async function openWarm(page: Page): Promise<void> {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await page.locator('nav button', { hasText: 'Biblioteca' }).first().click()
  await page.locator('[data-playlist-rail] button', { hasText: 'Warm' }).click({ timeout: 120_000 })
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 })
}

test('Biblioteca: search and its clear button, the «Secciones» filter, «Actualizar estados»', async ({ page }) => {
  await openWarm(page)
  const all = await rows(page).count()
  expect(all).toBeGreaterThan(1)
  const firstTitle = ((await rows(page).first().innerText()).split('\n')[0] ?? '').trim()
  const search = page.getByPlaceholder('Buscar título o artista')
  await search.fill(firstTitle.slice(0, 6))
  await expect(page.getByText(`Filtro activo: "${firstTitle.slice(0, 6)}"`)).toBeVisible()
  expect(await rows(page).count(), 'the search narrows the list').toBeLessThanOrEqual(all)
  await search.fill('zzzz-no-existe')
  await expect(rows(page)).toHaveCount(0)
  await page.getByText(/^Filtro activo/).locator('button').click()
  await expect(search).toHaveValue('')
  await expect(rows(page), 'clearing brings every track back').toHaveCount(all)

  // «Secciones» filter: choosing a state keeps only those tracks (the count in its own button), choosing it again lifts it
  const buttons = page.locator('[data-sections-filter] button')
  const n = await buttons.count()
  expect(n).toBeGreaterThan(1)
  let tried = 0
  for (let i = 0; i < n; i++) {
    const b = buttons.nth(i)
    const count = Number(((await b.innerText()).match(/\((\d+)\)/) ?? ['', '0'])[1])
    await b.click()
    await expect(rows(page), `«${(await b.innerText()).trim()}» shows exactly its tracks`).toHaveCount(count)
    await b.click()
    await expect(rows(page)).toHaveCount(all)
    tried++
  }
  expect(tried).toBe(n)

  const refresh = page.getByRole('button', { name: 'Actualizar estados' })
  await refresh.click()
  await expect(refresh, 'it is busy while it checks').toBeDisabled()
  await expect(refresh, 'the check finishes').toBeEnabled({ timeout: 300_000 })
})

test('Biblioteca: selection mode (row checkbox, row click, cancel), the detail (cues, rails) and «Sacar track» closed every way', async ({ page }) => {
  await openWarm(page)
  // selection: the checkbox cell does not also open/toggle twice; the row click toggles
  await page.getByRole('button', { name: 'Seleccionar tracks' }).click()
  const box = rows(page).first().locator('input[type="checkbox"]')
  await expect(box, 'the review list has arrived: until then no row can be chosen').toBeEnabled({ timeout: 120_000 })
  await box.check()
  await expect(page.getByText('1 seleccionados')).toBeVisible()
  await box.uncheck()
  await expect(page.getByText('0 seleccionados')).toBeVisible()
  await rows(page).nth(1).locator('td').nth(2).click()
  await expect(page.getByText('1 seleccionados'), 'clicking the row selects it').toBeVisible()
  await rows(page).nth(1).locator('td').first().click({ position: { x: 1, y: 1 } }) // the checkbox's own cell: a click beside the box does nothing
  await expect(page.getByText('1 seleccionados')).toBeVisible()
  await rows(page).nth(1).locator('td').nth(2).click()
  await expect(page.getByText('0 seleccionados')).toBeVisible()
  await rows(page).nth(1).locator('td').nth(2).click()
  await expect(page.locator('[data-track-detail]'), 'in selection mode no detail opens').toHaveCount(0)
  await page.getByRole('button', { name: 'Cancelar selección' }).click()
  await expect(page.getByRole('button', { name: 'Seleccionar tracks' })).toBeVisible()

  // the detail. A track the earlier tests added is a one-second stand-in file: the waveform checks need a real track
  const detail = page.locator('[data-track-detail]')
  const seekBar = detail.locator('input[type="range"]') // the position is the player's seek bar (0..1000 of the track)
  const timeText = detail.getByText(/^\d+:\d{2} \/ \d+:\d{2}$/)
  const lengthOf = async (): Promise<number> => {
    const [m, sec] = ((await timeText.innerText()).match(/\/ (\d+):(\d{2})/) ?? ['', '0', '0']).slice(1).map(Number)
    return m! * 60 + sec!
  }
  let duration = 0
  for (let i = 0; i < Math.min(await rows(page).count(), 8) && duration < 60; i++) {
    await rows(page).nth(i).click()
    await expect(detail).toBeVisible({ timeout: 60_000 })
    await expect(seekBar).toBeEnabled({ timeout: 60_000 })
    await expect.poll(lengthOf, 'the length of the track is known').toBeGreaterThan(0)
    duration = await lengthOf()
  }
  expect(duration, 'a real track to press on').toBeGreaterThanOrEqual(60)
  const rail = detail.locator('[data-rail="detail"]')
  await expect(rail).toBeVisible({ timeout: 60_000 })
  const position = async (): Promise<number> => (Number(await seekBar.inputValue()) / 1000) * duration
  const cue = detail.locator('button', { has: page.locator('span', { hasText: /^\d+:\d{2}$/ }) }).first()
  if (await cue.count()) {
    const [m, sec] = ((await cue.innerText()).match(/(\d+):(\d{2})/) ?? ['', '0', '0']).slice(1).map(Number)
    await cue.click()
    await expect.poll(async () => Math.abs((await position()) - (m! * 60 + sec!)), 'a cue jumps there').toBeLessThan(2)
  }
  // the rail seeks the audio element: until it is ready (the full track is transcoded first) a press cannot move anything
  await expect.poll(() => page.evaluate(() => (document.querySelector('[data-track-detail] audio') as HTMLAudioElement | null)?.readyState ?? 0), { message: 'the audio of the track is ready', timeout: 120_000 }).toBeGreaterThanOrEqual(3)
  // the track's audio is here: moving inside it asks the server for nothing more
  const askedAgain: string[] = []
  page.on('request', (r) => { if (r.url().includes('/cue-audio')) askedAgain.push(r.url()) })
  const before = await position()
  await rail.scrollIntoViewIfNeeded()
  const b = (await rail.boundingBox())!
  await page.mouse.move(b.x + b.width * (before > duration / 2 ? 0.05 : 0.95), b.y + b.height / 2) // pressing far from the playhead jumps there
  await page.mouse.down()
  await page.mouse.up()
  await expect.poll(async () => Math.abs((await position()) - before), 'pressing on the waveform moves the position').toBeGreaterThan(0.5)
  const pressed = await position()
  await page.mouse.move(b.x + b.width * 0.5, b.y + b.height / 2)
  await page.mouse.down()
  await page.mouse.move(b.x + b.width * 0.1, b.y + b.height / 2, { steps: 8 })
  await page.mouse.up()
  await expect.poll(async () => Math.abs((await position()) - pressed), 'dragging it scrubs').toBeGreaterThan(0.5)

  // the player: its own seek bar, play/pause and speed
  await seekBar.fill('800')
  await expect.poll(async () => Math.abs((await position()) - duration * 0.8), 'the seek bar moves the position').toBeLessThan(duration * 0.05)
  await page.waitForTimeout(500)
  expect(askedAgain, 'no audio asked for while moving').toEqual([])
  await expect(detail.locator('[data-audio-loading]')).toHaveCount(0)
  await detail.getByRole('button', { name: 'Pausar' }).click().catch(() => undefined)
  const play = detail.getByRole('button', { name: /^(Reproducir|Pausar)$/ })
  const label0 = await play.getAttribute('aria-label')
  await play.click()
  await expect(play, 'play/pause toggles').not.toHaveAttribute('aria-label', label0 ?? '')
  await play.click()
  const speed = detail.getByRole('button', { name: /^Velocidad de reproducción/ })
  const rate0 = await speed.getAttribute('data-playback-rate')
  await speed.click()
  await expect(speed, 'the speed changes').not.toHaveAttribute('data-playback-rate', rate0 ?? '')
  await speed.click(); await speed.click()

  // «Sacar track»: the dialog closes with Cancelar, with the backdrop, and the choice radios change what it says
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  for (const how of ['Cancelar', 'backdrop'] as const) {
    await detail.getByRole('button', { name: 'Sacar track' }).click()
    await expect(dialog).toBeVisible()
    await expect(dialog.getByRole('button', { name: 'Sacar', exact: true })).toBeDisabled({ timeout: 120_000 })
    const rb = dialog.getByLabel('Sí, también de Rekordbox')
    if (await rb.count()) {
      await rb.check()
      await expect(dialog.getByRole('button', { name: 'Sacar', exact: true }), 'changing the answer asks for the confirmation again').toBeDisabled()
      await dialog.getByLabel('No, solo de PHA').check()
    }
    if (how === 'Cancelar') await dialog.getByRole('button', { name: 'Cancelar' }).click()
    else await page.mouse.click(5, 5)
    await expect(dialog).toBeHidden()
  }
  await detail.getByRole('button', { name: 'Cerrar detalle' }).click()
  await expect(detail).toHaveCount(0)
})

test('Biblioteca · «Fases»: a track in a phase opens its detail', async ({ page }) => {
  await openWarm(page)
  await page.locator('main button', { hasText: /^Fases$/ }).click()
  const phase = page.locator('[data-phase="Warm"] button').first()
  await expect(phase).toBeVisible({ timeout: 120_000 })
  await phase.click()
  await expect(phase).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('[data-track-detail]')).toBeVisible({ timeout: 60_000 })
})

test('Biblioteca · «Cambiar el orden»: up, down, take out, put back, discard; saving sends the final order (the write itself is a stand-in)', async ({ page }) => {
  const sent: Array<Record<string, unknown>> = []
  let answer: 'closed' | 'ok' = 'closed'
  await page.route('**/api/rekordbox-review/playlist-edit', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    sent.push(body)
    if (answer === 'closed') return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar una playlist: no se cambió nada.' }) })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlistId: body.playlistId, order: body.order, removed: [], added: [], backup: 'stand-in' }) })
  })
  await openWarm(page)
  await page.getByRole('button', { name: 'Cambiar el orden' }).click()
  const editor = page.locator('[data-playlist-order-editor]')
  const orderRows = editor.locator('[data-order-row]')
  await expect(orderRows.first()).toBeVisible()
  const ids = await orderRows.evaluateAll((els) => els.map((e) => e.getAttribute('data-order-row') ?? ''))
  expect(ids.length).toBeGreaterThan(2)
  const save = editor.getByRole('button', { name: 'Guardar en Rekordbox' })
  await expect(save, 'nothing changed yet: nothing to save').toBeDisabled()
  await expect(editor.locator('[data-order-summary]')).toHaveText('Todavía no cambiaste nada.')

  // down then up: back to the start, nothing to save
  await orderRows.nth(0).getByRole('button', { name: 'Bajar' }).click()
  await expect(orderRows.nth(0)).toHaveAttribute('data-order-row', ids[1] as string)
  await expect(save).toBeEnabled()
  await orderRows.nth(1).getByRole('button', { name: 'Subir' }).click()
  await expect(orderRows.nth(0)).toHaveAttribute('data-order-row', ids[0] as string)
  await expect(save).toBeDisabled()

  // take one out and put it back where it was
  await orderRows.nth(1).getByRole('button', { name: 'Sacar de la playlist' }).click()
  await expect(orderRows).toHaveCount(ids.length - 1)
  await editor.locator('[data-order-removed]').getByRole('button', { name: 'Volver a poner' }).click()
  await expect(orderRows).toHaveCount(ids.length)
  await expect(orderRows.nth(1)).toHaveAttribute('data-order-row', ids[1] as string)

  // discard: closes without sending anything
  await orderRows.nth(0).getByRole('button', { name: 'Bajar' }).click()
  await editor.getByRole('button', { name: 'Descartar cambios' }).click()
  await expect(editor).toHaveCount(0)
  expect(sent).toHaveLength(0)

  // save: confirm, go back, confirm again, Rekordbox open (refused), then it works
  await page.getByRole('button', { name: 'Cambiar el orden' }).click()
  await orderRows.nth(0).getByRole('button', { name: 'Bajar' }).click()
  await save.click()
  const confirm = editor.locator('[data-order-confirm]')
  await expect(confirm).toBeVisible()
  await confirm.getByRole('button', { name: 'Volver' }).click()
  await expect(confirm).toHaveCount(0)
  expect(sent).toHaveLength(0)
  await save.click()
  await confirm.getByRole('button', { name: 'Sí, guardar' }).click()
  await expect(editor.locator('[data-order-error]')).toContainText('Cerrá Rekordbox')
  expect(sent).toHaveLength(1)
  answer = 'ok'
  await save.click()
  await confirm.getByRole('button', { name: 'Sí, guardar' }).click()
  await expect(editor.locator('[data-order-saved]')).toBeVisible()
  const want = [ids[1], ids[0], ...ids.slice(2)]
  expect(sent[1]).toMatchObject({ order: want, expectedBefore: ids, confirm: true })
  expect(sent[1]?.playlistId).toBeTruthy()
  await editor.getByRole('button', { name: 'Cerrar' }).click()
  await expect(editor).toHaveCount(0)
})

test('Biblioteca · «Nueva playlist»: name rule, folder, picked tracks, confirm; saving sends them (the write itself is a stand-in)', async ({ page }) => {
  const sent: Array<Record<string, unknown>> = []
  let answer: 'closed' | 'ok' = 'closed'
  await page.route('**/api/rekordbox-review/playlist-create', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    sent.push(body)
    if (answer === 'closed') return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar una playlist: no se cambió nada.' }) })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlistId: '999', name: body.name, parentId: body.parentId ?? 'root', order: body.order, backup: 'stand-in' }) })
  })
  await openWarm(page)
  await page.getByRole('button', { name: 'Nueva playlist' }).click()
  const panel = page.locator('[data-new-playlist]')
  const create = panel.getByRole('button', { name: 'Crear en Rekordbox' })
  await expect(create, 'no name yet').toBeDisabled()

  const name = panel.getByPlaceholder('Nombre de la playlist')
  await name.fill('a > b')
  await expect(panel.locator('[data-new-playlist-problem]')).toContainText('no puede llevar el signo >')
  await expect(create).toBeDisabled()
  await name.fill('Nuevos')
  await expect(panel.locator('[data-new-playlist-problem]'), 'a playlist with that name is already at the start').toContainText('Ya hay una playlist')
  await name.fill('Prueba de PHA')
  await expect(panel.locator('[data-new-playlist-problem]')).toHaveCount(0)
  await expect(create).toBeEnabled()

  // folder and tracks: the order is the order they were ticked
  await panel.locator('select').selectOption({ index: 1 })
  const folderId = await panel.locator('select').inputValue()
  expect(folderId).not.toBe('')
  await expect(panel.locator('[data-track-picker-count]')).toContainText('Ninguno elegido')
  const boxes = panel.locator('[data-track-picker-list] input[type=checkbox]')
  await boxes.nth(3).check()
  await boxes.nth(1).check()
  await expect(panel.locator('[data-track-picker-count]')).toContainText('2 tracks elegidos')
  await boxes.nth(3).uncheck()
  await boxes.nth(3).check()
  await panel.getByPlaceholder('Buscar título o artista').fill('zzzz-no-existe')
  await expect(panel.getByText('Ningún track coincide con la búsqueda.')).toBeVisible()
  await panel.getByPlaceholder('Buscar título o artista').fill('')
  await panel.getByRole('button', { name: 'Quitar todos' }).click()
  await expect(panel.locator('[data-track-picker-count]')).toContainText('Ninguno elegido')
  await boxes.nth(2).check()
  const pickedId = await boxes.nth(2).evaluate((el) => el.closest('label')?.querySelector('b')?.textContent ?? '')
  expect(pickedId).not.toBe('')

  // confirm, go back, confirm, refused (Rekordbox open), then it works
  await create.click()
  const confirm = panel.locator('[data-new-playlist-confirm]')
  await expect(confirm).toContainText('«Prueba de PHA»')
  await expect(confirm).toContainText('con 1 track')
  await confirm.getByRole('button', { name: 'Volver' }).click()
  await expect(confirm).toHaveCount(0)
  expect(sent).toHaveLength(0)
  await create.click()
  await confirm.getByRole('button', { name: 'Sí, crear' }).click()
  await expect(panel.locator('[data-new-playlist-error]')).toContainText('Cerrá Rekordbox')
  expect(sent).toHaveLength(1)
  answer = 'ok'
  await create.click()
  await confirm.getByRole('button', { name: 'Sí, crear' }).click()
  await expect(panel.locator('[data-new-playlist-saved]')).toContainText('Prueba de PHA')
  expect(sent[1]).toMatchObject({ name: 'Prueba de PHA', parentId: folderId, confirm: true })
  expect((sent[1]?.order as string[]).length).toBe(1)
  await panel.getByRole('button', { name: 'Cerrar' }).click()
  await expect(panel).toHaveCount(0)
})

test('Biblioteca · «Agregado»: the column sorts newest first and the filter keeps only what joined in that time', async ({ page }) => {
  await openWarm(page)
  const header = page.locator('[data-playlist-table] thead button', { hasText: /^Agregado/ })
  await expect(header).toBeVisible()
  const column = await page.locator('[data-playlist-table] thead th').evaluateAll((ths) => ths.findIndex((th) => /^Agregado/.test(th.textContent ?? '')))
  expect(column).toBeGreaterThan(0)
  const dates = async () => (await rows(page).evaluateAll((els, i) => els.map((e) => (e.querySelectorAll('td')[i]?.textContent ?? '').trim()), column))
  const toIso = (d: string) => (/^\d\d\/\d\d\/\d{4}$/.test(d) ? `${d.slice(6)}-${d.slice(3, 5)}-${d.slice(0, 2)}` : '')
  const all = await rows(page).count()

  await header.click() // first click: the newest first
  await expect(header).toContainText('↓')
  const desc = (await dates()).map(toIso).filter(Boolean)
  expect(desc.length).toBeGreaterThan(1)
  expect([...desc].sort().reverse(), 'newest first').toEqual(desc)
  await header.click() // second: the oldest first
  const asc = (await dates()).map(toIso).filter(Boolean)
  expect([...asc].sort(), 'oldest first').toEqual(asc)
  await header.click() // third: back to the playlist's own order
  await expect(header).not.toContainText('↓')
  await expect(header).not.toContainText('↑')

  // the filter: a narrower window never shows more, and every shown date is inside it
  const filter = page.locator('[data-added-filter]')
  await filter.selectOption('last90')
  const recent = await rows(page).count()
  expect(recent).toBeLessThanOrEqual(all)
  const limit = new Date(Date.now() - 90 * 86_400_000).toISOString().slice(0, 10)
  for (const d of (await dates()).map(toIso)) expect(d >= limit, `${d} is inside the last 90 days`).toBe(true)
  await filter.selectOption('older180')
  const limitOld = new Date(Date.now() - 180 * 86_400_000).toISOString().slice(0, 10)
  for (const d of (await dates()).map(toIso)) expect(d < limitOld, `${d} is older than 6 months`).toBe(true)
  await filter.selectOption('any')
  await expect(rows(page), 'any date brings every track back').toHaveCount(all)
})

test('Biblioteca · «Agregar a una playlist»: destination, tracks already there cannot be ticked, confirm; saving sends only the new ones (the write itself is a stand-in)', async ({ page }) => {
  const sent: Array<Record<string, unknown>> = []
  let answer: 'closed' | 'ok' = 'closed'
  await page.route('**/api/rekordbox-review/playlist-add', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    sent.push(body)
    if (answer === 'closed') return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar una playlist: no se cambió nada.' }) })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlistId: body.playlistId, order: [...(body.expectedBefore as string[]), ...(body.add as string[])], added: body.add, backup: 'stand-in' }) })
  })
  await openWarm(page)
  await page.getByRole('button', { name: 'Agregar a una playlist' }).click()
  const panel = page.locator('[data-add-to-playlist]')
  const add = panel.getByRole('button', { name: 'Agregar a la playlist' })
  await expect(add, 'nothing picked yet').toBeDisabled()
  await expect(panel.locator('[data-add-target] option:checked'), 'it starts on the playlist being looked at').toContainText('Warm')
  await expect(panel.locator('[data-track-picker-count]')).toHaveText('Ninguno elegido.')

  // a track Warm already has cannot be ticked; one it does not have can
  const boxes = panel.locator('[data-track-picker-list] input[type=checkbox]')
  await expect(boxes.first()).toBeVisible()
  const disabled = await boxes.evaluateAll((els) => els.filter((e) => (e as HTMLInputElement).disabled).length)
  expect(disabled, 'the tracks of Warm that are listed are marked as already in').toBeGreaterThan(0)
  await expect(panel.getByText('Ya está en la playlist').first()).toBeVisible()
  const free = panel.locator('[data-track-picker-list] input[type=checkbox]:not([disabled])').first()
  await free.check()
  await expect(panel.locator('[data-track-picker-count]')).toContainText('1 track elegido')
  // changing the destination clears the choice
  await panel.locator('[data-add-target]').selectOption({ index: 1 })
  await expect(panel.locator('[data-track-picker-count]')).toHaveText('Ninguno elegido.')
  await panel.locator('[data-add-target]').selectOption({ label: await panel.locator('[data-add-target] option').filter({ hasText: 'Warm' }).first().innerText() })
  await panel.locator('[data-track-picker-list] input[type=checkbox]:not([disabled])').first().check()

  await add.click()
  const confirm = panel.locator('[data-add-confirm]')
  await expect(confirm).toContainText('Se agrega 1 track al final')
  await confirm.getByRole('button', { name: 'Volver' }).click()
  await expect(confirm).toHaveCount(0)
  expect(sent).toHaveLength(0)
  await add.click()
  await confirm.getByRole('button', { name: 'Sí, agregar' }).click()
  await expect(panel.locator('[data-add-error]')).toContainText('Cerrá Rekordbox')
  expect(sent).toHaveLength(1)
  answer = 'ok'
  await add.click()
  await confirm.getByRole('button', { name: 'Sí, agregar' }).click()
  await expect(panel.locator('[data-add-saved]')).toContainText('1 track agregado')
  expect(sent[1]).toMatchObject({ confirm: true })
  expect((sent[1]?.add as string[]).length).toBe(1)
  expect((sent[1]?.expectedBefore as string[]).length, 'the order the screen saw').toBeGreaterThan(30)
  expect((sent[1]?.expectedBefore as string[]).includes((sent[1]?.add as string[])[0] as string), 'never a track the playlist already has').toBe(false)
  await panel.getByRole('button', { name: 'Cerrar' }).click()
  await expect(panel).toHaveCount(0)
})

test('Biblioteca · «Playlists de loops»: lists, who stays out and why, pin / exclude / take back, the dry run before the write (the Python side is a stand-in)', async ({ page }) => {
  const entry = (contentId: string, pinned = false) => ({ contentId, ownQuadratures: 2, totalQuadratures: 4, pinned, warning: pinned ? { reason: 'afuera', text: 'Tiene Rojo en 3:10.' } : null, composition: {}, held: null })
  const playlists = [0, 1, 2, 3, 4, 5, 'sin_armonia'].map((loop, i) => ({
    loop, name: loop === 'sin_armonia' ? 'Sin armonía' : `Color ${i}`, entries: loop === 0 ? [entry('111'), entry('222', true)] : loop === 1 ? [{ ...entry('555'), held: 'secciones' }] : [],
    excluded: loop === 0 ? [{ contentId: '333', reason: 'afuera', text: 'En 1:23 el color no se define y alguno cae fuera de la familia del loop.' }, { contentId: '444', reason: 'manual', text: 'Lo sacó mate a mano de esta playlist.' }] : [],
    pendingSections: loop === 0 ? 2 : 0, written: false, outdated: loop === 0 ? { added: 2, removed: 0 } : null, willBeCreated: loop !== 'sin_armonia',
  }))
  const decided: Array<Record<string, unknown>> = []
  const written: Array<Record<string, unknown>> = []
  await page.route('**/api/rekordbox-review/loop-playlists-state', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlists, folderWritten: false, writtenAt: null, outdated: true, notJudged: [{ contentId: '9', reason: 'bloqueado' }], buildError: null }) }))
  await page.route('**/api/rekordbox-review/loop-playlists-decide', (route) => { decided.push(route.request().postDataJSON() as Record<string, unknown>); return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, decision: {} }) }) })
  await page.route('**/api/rekordbox-review/loop-playlists-write', (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    written.push(body)
    const dry = body.dryRun === true
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, dryRun: dry, folder: 'create', backup: dry ? null : 'stand-in',
      playlists: [{ loop: 0, name: 'Color 0', status: 'create', added: 2, removed: 0, removedTitles: [], addedTitles: ['Uno que entra', 'Otro que entra'], renamedFrom: null, addedIds: ['111', '222'], removedIds: [] }, { loop: 1, name: 'Color 1', status: 'update', added: 0, removed: 1, removedTitles: ['Un track que sale'], addedTitles: [], renamedFrom: 'Color uno viejo', addedIds: [], removedIds: ['777'] }],
      lists: { '0': ['111', '222'], '1': ['555'], '2': [], '3': [], '4': [], '5': [] }, others: {} }) })
  })
  await openWarm(page)
  await page.getByRole('button', { name: 'Playlists de loops' }).click()
  const panel = page.locator('[data-loop-playlists]')
  await expect(panel.locator('[data-loop-status]')).toContainText('desactualizado')
  await expect(panel).toContainText('1 track no se evalúa: tiene una duda sin contestar.')
  await expect(panel).toContainText('Entran 2 tracks.')
  await expect(panel).toContainText('2 tracks no se evalúan todavía')
  await expect(panel.locator('[data-loop-entry="222"]')).toContainText('Fijado a mano')
  await expect(panel.locator('[data-loop-entry="222"]')).toContainText('No cumple la regla: Tiene Rojo en 3:10.')

  // decisions: take out / let the rule decide / add anyway / back to the rule
  await panel.locator('[data-loop-entry="111"]').getByRole('button', { name: 'Sacar de esta playlist' }).click()
  await panel.locator('[data-loop-entry="222"]').getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await panel.getByRole('button', { name: /Ver quiénes quedan afuera/ }).click()
  await expect(panel.locator('[data-loop-out="333"]')).toContainText('En 1:23')
  await panel.locator('[data-loop-out="333"]').getByRole('button', { name: 'Agregar igual' }).click()
  await panel.locator('[data-loop-out="444"]').getByRole('button', { name: 'Dejar que decida la regla' }).click()
  expect(decided).toEqual([{ loop: 0, contentId: '111', action: 'exclude' }, { loop: 0, contentId: '222', action: 'clear' },
    { loop: 0, contentId: '333', action: 'pin' }, { loop: 0, contentId: '444', action: 'clear' }])

  // a written track PHA cannot judge right now stays in its playlist, and the row says why
  await panel.locator('[data-loop-tab="1"]').click()
  await expect(panel.locator('[data-loop-entry="555"]')).toContainText('Se queda como está: le faltan secciones por marcar')

  // the update: first what WOULD happen (nothing written), then the confirmed write with the lists that were seen
  await panel.getByRole('button', { name: 'Actualizar en Rekordbox' }).click()
  const confirm = panel.locator('[data-loop-confirm]')
  await expect(confirm).toContainText('Se crea la carpeta «Loops».')
  await expect(confirm).toContainText('Color 0: se crea con 2 tracks.')
  await expect(confirm).toContainText('Salen de la playlist: Un track que sale')
  await expect(confirm).toContainText('Se renombra «Color uno viejo» a «Color 1».')
  expect(written).toHaveLength(1)
  expect(written[0]).toMatchObject({ dryRun: true })
  expect(written[0]).not.toHaveProperty('confirm')
  await confirm.getByRole('button', { name: 'Volver' }).click()
  await expect(confirm).toHaveCount(0)
  expect(written).toHaveLength(1)
  await panel.getByRole('button', { name: 'Actualizar en Rekordbox' }).click()
  await confirm.getByRole('button', { name: 'Sí, actualizar' }).click()
  await expect(panel.locator('[data-loop-done]')).toBeVisible()
  expect(written[2]).toMatchObject({ confirm: true, expected: { '0': ['111', '222'], '1': ['555'] } })
  expect(Object.keys((written[2] as { expected: Record<string, unknown> }).expected)).toEqual(['0', '1', '2', '3', '4', '5'])
  await panel.getByRole('button', { name: 'Cerrar' }).click()
  await expect(panel).toHaveCount(0)
})

// The same panel with the REAL Python behind it (no stand-in): the sandbox holds the one track with all its sections
// marked, so it is the one that enters a playlist. The write goes to the sandbox copy of master.db (never the real one),
// and the test leaves the decisions and the playlists as it found them.
test('Biblioteca · «Playlists de loops» with the real Python: pin / exclude / take back and the confirmed write on the sandbox copy', async ({ page }) => {
  await openWarm(page)
  // the copy starts as the person's library is today, which may be behind: bring its playlists up to date first
  type Loops = { outdated: boolean; playlists: Array<{ loop: number | string; willBeCreated: boolean; entries: Array<{ contentId: string }> }> }
  const loops = (await (await page.request.get(`${BASE}/api/rekordbox-review/loop-playlists-state`, { timeout: 300_000 })).json()) as Loops
  if (loops.outdated) {
    const expected = Object.fromEntries(loops.playlists.filter((p) => p.willBeCreated).map((p) => [String(p.loop), p.entries.map((e) => e.contentId)]))
    const res = await page.request.post(`${BASE}/api/rekordbox-review/loop-playlists-write`, { data: { expected, confirm: true }, timeout: 300_000 })
    expect(res.ok(), await res.text()).toBe(true)
  }
  await page.getByRole('button', { name: 'Playlists de loops' }).click()
  const panel = page.locator('[data-loop-playlists]')
  await expect(panel.locator('[data-loop-status]')).toContainText('al día', { timeout: 300_000 })
  const tab = (name: RegExp) => panel.getByRole('tab', { name })

  // who is in Azul, and why almost everybody is not evaluated
  await tab(/^Azul/).click()
  await expect(panel.locator('[data-loop-entry]')).toHaveCount(1)
  await expect(panel.locator('[data-loop-current]')).toContainText('no se evalúan todavía')
  const mine = (await panel.locator('[data-loop-entry]').first().getAttribute('data-loop-entry')) as string
  expect(mine).toMatch(/^\d+$/)

  // «Agregar igual» on a playlist the track is not in, then back to the rule: nothing to write at the end
  await tab(/^Naranja/).click()
  await panel.getByRole('button', { name: /Ver quiénes quedan afuera/ }).click()
  await expect(panel.locator(`[data-loop-out="${mine}"]`)).toBeVisible()
  await panel.locator(`[data-loop-out="${mine}"]`).getByRole('button', { name: 'Agregar igual' }).click()
  await expect(panel.locator(`[data-loop-entry="${mine}"]`)).toContainText('Fijado a mano', { timeout: 120_000 })
  await expect(panel.locator('[data-loop-status]')).toContainText('desactualizado')
  await panel.locator(`[data-loop-entry="${mine}"]`).getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await expect(panel.locator(`[data-loop-entry="${mine}"]`)).toHaveCount(0, { timeout: 120_000 })
  await expect(panel.locator('[data-loop-status]')).toContainText('al día', { timeout: 120_000 })

  // take it out of Azul: the dry run shows what would change and writes nothing, the confirmed write does it
  await tab(/^Azul/).click()
  await panel.locator(`[data-loop-entry="${mine}"]`).getByRole('button', { name: 'Sacar de esta playlist' }).click()
  await expect(panel.locator('[data-loop-status]')).toContainText('desactualizado', { timeout: 120_000 })
  await panel.getByRole('button', { name: 'Actualizar en Rekordbox' }).click()
  const confirm = panel.locator('[data-loop-confirm]')
  await expect(confirm).toContainText('Azul', { timeout: 120_000 })
  await expect(confirm).toContainText('Salen de la playlist')
  await confirm.getByRole('button', { name: 'Volver' }).click()
  await expect(confirm).toHaveCount(0)
  await expect(panel.locator('[data-loop-status]')).toContainText('desactualizado')
  await panel.getByRole('button', { name: 'Actualizar en Rekordbox' }).click()
  await confirm.getByRole('button', { name: 'Sí, actualizar' }).click()
  await expect(panel.locator('[data-loop-done]')).toBeVisible({ timeout: 300_000 })
  await expect(panel.locator('[data-loop-status]')).toContainText('al día', { timeout: 120_000 })

  // and back: the rule decides again, a second confirmed write puts the track back in Azul
  await panel.getByRole('button', { name: /Ver quiénes quedan afuera/ }).click()
  await panel.locator(`[data-loop-out="${mine}"]`).getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await expect(panel.locator('[data-loop-status]')).toContainText('desactualizado', { timeout: 120_000 })
  await panel.getByRole('button', { name: 'Actualizar en Rekordbox' }).click()
  await panel.locator('[data-loop-confirm]').getByRole('button', { name: 'Sí, actualizar' }).click()
  await expect(panel.locator('[data-loop-done]')).toBeVisible({ timeout: 300_000 })
  await expect(panel.locator('[data-loop-status]')).toContainText('al día', { timeout: 120_000 })
  await expect(panel.locator(`[data-loop-entry="${mine}"]`)).toHaveCount(1)
  await panel.getByRole('button', { name: 'Cerrar' }).click()
  await expect(panel).toHaveCount(0)
})
