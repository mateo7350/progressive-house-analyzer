// «Biblioteca»: the top row and reading again, the left column and its menus, search and «Filtrar y ordenar», the chosen
// rows and their bar, the open track, changing the order, new playlist, the colour wheel, loops and the «Sacar track»
// dialog closed every way, clicked for real in the sandbox (:5199). Writes are either stand-ins or go to the sandbox copy.
import { type Locator, type Page } from '@playwright/test'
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

const bar = (page: Page) => page.locator('[data-selection-bar]')
const rail = (page: Page) => page.locator('[data-playlist-rail]')
const dots = (page: Page, name: string) => rail(page).locator(`[data-playlist-row="${name}"] [aria-haspopup=menu], [data-folder="${name}"] [aria-haspopup=menu]`)
const boxes = (page: Page) => page.locator('[data-track-row]').evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); return [Math.round(r.y), Math.round(r.height)] }))
const theme = (page: Page, light: boolean) => page.evaluate((on) => { if (on) document.documentElement.dataset.theme = 'light'; else delete document.documentElement.dataset.theme }, light)

/** The drawing inside a status ring, measured on screen at 100 %: how far its middle is from the middle of the ring. */
async function expectCentred(page: Page, ring: Locator, what: string): Promise<void> {
  const png = (await ring.screenshot({ animations: 'disabled' })).toString('base64')
  const found = await page.evaluate(async (data) => {
    const img = new Image()
    img.src = `data:image/png;base64,${data}`
    await img.decode()
    const canvas = document.createElement('canvas')
    canvas.width = img.width
    canvas.height = img.height
    const g = canvas.getContext('2d')!
    g.drawImage(img, 0, 0)
    const px = g.getImageData(0, 0, img.width, img.height).data
    let left = 99, right = -1, top = 99, bottom = -1
    for (let y = 0; y < img.height; y++) for (let x = 0; x < img.width; x++) {
      if (Math.hypot(x + 0.5 - img.width / 2, y + 0.5 - img.height / 2) > 7.6) continue // the ring itself
      const i = (y * img.width + x) * 4
      if (Math.abs(px[i]! - px[0]!) + Math.abs(px[i + 1]! - px[1]!) + Math.abs(px[i + 2]! - px[2]!) < 90) continue
      left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y)
    }
    return { size: [img.width, img.height], x: (left + right + 1) / 2 - img.width / 2, y: (top + bottom + 1) / 2 - img.height / 2 }
  }, png)
  expect(Math.max(...found.size), `${what}: 20 px`).toBeLessThanOrEqual(21)
  expect(Math.abs(found.x), `${what}: centred across (${JSON.stringify(found)})`).toBeLessThanOrEqual(0.6)
  expect(Math.abs(found.y), `${what}: centred down (${JSON.stringify(found)})`).toBeLessThanOrEqual(0.6)
}
const titles = (page: Page) => page.locator('[data-track-row] .pha-title-button > div:first-child').allInnerTexts()
async function tick(page: Page, n: number): Promise<void> {
  await rows(page).nth(n).hover()
  await rows(page).nth(n).locator('input[type="checkbox"]').check()
}
async function menu(page: Page, button: string, item: string): Promise<void> {
  await page.getByRole('button', { name: button, exact: true }).click()
  await page.getByRole('menuitem', { name: item }).click()
}
const filter = async (page: Page, item: string): Promise<void> => {
  await page.locator('[data-filter]').click()
  await page.getByRole('menuitemradio', { name: item, exact: true }).click()
}
test('Biblioteca: search and «Filtrar y ordenar»', async ({ page }) => {
  await openWarm(page)
  const all = await rows(page).count()
  expect(all).toBeGreaterThan(1)
  const firstTitle = (await titles(page))[0]!
  const search = page.getByRole('searchbox', { name: 'Buscar título o artista' })
  await expect(search).toHaveAttribute('placeholder', 'Buscar en Warm')
  await expect(page.locator('[data-list-count]')).toContainText(new RegExp(`^${all} tracks · \\d+ h \\d+ min$|^${all} tracks · \\d+ min$`))
  await search.fill(firstTitle.slice(0, 6))
  expect(await rows(page).count(), 'the search narrows the list').toBeLessThanOrEqual(all)
  await expect(page.locator('[data-junction]'), 'a narrowed list has no «next track»').toHaveCount(0)
  await search.fill('zzzz-no-existe')
  await expect(rows(page)).toHaveCount(0)
  await expect(page.getByText('Ningún track coincide con este filtro.')).toBeVisible()
  await expect(page.locator('[data-list-count]')).toHaveText(`0 de ${all} tracks`)
  await page.locator('[data-show-all]').click()
  await expect(search).toHaveValue('')
  await expect(rows(page), '«Ver todos» brings every track back').toHaveCount(all)

  // by where they stand: each choice shows only tracks that say so, and together they never show more than all
  let shown = 0
  for (const [item, status] of [['Pendientes', /^(?!Listo|Completo|No está)/], ['Listos para escribir', /^Listo para escribir/], ['Completos', /^Completo/]] as const) {
    await filter(page, item)
    await expect(page.locator('[data-filter]')).toContainText('Filtrar y ordenar · 1')
    const states = await page.locator('[data-track-row] [data-status]').allInnerTexts()
    for (const s of states) expect(s).toMatch(status)
    shown += states.length
  }
  expect(shown).toBeLessThanOrEqual(all)
  await filter(page, 'Todos')
  await expect(rows(page)).toHaveCount(all)
  await page.locator('[data-filter]').click()
  await expect(page.getByRole('menu').getByText('Ordenar solo la vista por')).toBeVisible()
  await page.keyboard.press('Escape')

  // the fixed views: no «Cambiar el orden», no «Agregar tracks»
  await rail(page).locator('button', { hasText: 'Todos' }).click()
  await expect(page.locator('[data-list-title]')).toHaveText('Todos')
  await expect(page.locator('[data-order-start]')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Agregar tracks' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Fases' }), 'there is no phases view').toHaveCount(0)
})

test('Biblioteca: one notice about reading at a time, also on opening; the button says it and keeps its width', async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __reading: number }
    w.__reading = 0
    new MutationObserver(() => {
      w.__reading = Math.max(w.__reading, document.body?.innerText.match(/Actualizando…|Releyendo|Cargando tu biblioteca/g)?.length ?? 0)
    }).observe(document, { subtree: true, childList: true, attributes: true, characterData: true })
  })
  const most = () => page.evaluate(() => (window as unknown as { __reading: number }).__reading)
  await openWarm(page)
  const button = page.locator('[data-reread]')
  const at = page.locator('[data-read-at]')
  await expect(button).toBeEnabled({ timeout: 300_000 })
  await expect(at).toHaveText(/^Leído a las \d{1,2}:\d{2}/)
  expect(await most(), 'on opening').toBe(1)
  const width = (await button.boundingBox())!.width

  await button.click()
  await expect(button).toBeDisabled()
  await expect(button).toContainText('Actualizando…', { useInnerText: true })
  await expect(at, 'no time while it reads').toHaveCount(0)
  expect((await button.boundingBox())!.width).toBe(width)
  await expect(button).toBeEnabled({ timeout: 300_000 })
  await expect(at).toBeVisible()
  expect(await most(), 'reading again').toBe(1)

  // with «reduce motion» nothing turns
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await button.click()
  await expect(button.locator('svg')).toHaveCSS('animation-name', 'none')
  await expect(button).toBeEnabled({ timeout: 300_000 })
})

test('Biblioteca: the column, the three dots on their own row and their menus, with mouse and keyboard, at 1000 px too', async ({ page }) => {
  await openWarm(page)
  const column = rail(page)
  expect((await column.boundingBox())!.width).toBe(256)
  await expect(column).toContainText('Vistas de PHA')
  await expect(column).toContainText('Playlists de Rekordbox')
  await expect(column.locator('[data-loops]')).toContainText('6 playlists')
  await expect(column.locator('[data-loops] [aria-haspopup=menu]')).toHaveCount(0)

  // shown always on folders and on the open playlist, on the others under the pointer or with the keyboard
  const opacity = (name: string) => dots(page, name).evaluate((e) => getComputedStyle(e).opacity)
  await page.mouse.move(700, 20)
  expect(await opacity('Todo')).toBe('1')
  expect(await opacity('Warm')).toBe('1')
  await expect.poll(() => opacity('Peak')).toBe('0')
  await column.locator('[data-playlist-row="Peak"]').hover()
  await expect.poll(() => opacity('Peak')).toBe('1')
  await page.mouse.move(700, 20)
  await dots(page, 'Peak').focus()
  await expect.poll(() => opacity('Peak')).toBe('1')

  // folding the folder of the open playlist: the mark goes to the folder, which says how many it holds
  const folder = column.locator('[data-folder="Todo"]')
  await folder.locator('.pha-rail-folder').click()
  await expect(column.locator('[data-playlist-row="Warm"]')).toHaveCount(0)
  await expect(folder).toHaveAttribute('data-active', 'true')
  await expect(folder).toContainText(/\d+ playlists/)
  await folder.locator('.pha-rail-folder').click()
  await expect(column.locator('[data-playlist-row="Warm"]')).toHaveAttribute('data-active', 'true')

  const menuOf = (name: RegExp) => page.getByRole('menu', { name })
  await dots(page, 'Warm').click()
  const playlist = menuOf(/opciones de la playlist Warm/)
  await expect(playlist).toContainText('Playlist, en Todo')
  await expect(playlist.getByRole('menuitem')).toHaveText(['Cambiar nombre', 'Mover a otra carpeta', 'Borrar playlist…'])
  const row = (await column.locator('[data-playlist-row="Warm"]').boundingBox())!
  expect((await playlist.boundingBox())!.x, 'to the right of its row').toBeGreaterThanOrEqual(row.x + row.width - 1)
  await page.keyboard.press('Escape')
  await dots(page, 'Todo').click()
  await expect(menuOf(/opciones de la carpeta Todo/).getByRole('menuitem')).toHaveText(['Nueva playlist adentro', 'Cambiar nombre', 'Borrar carpeta…'])
  await page.keyboard.press('Escape')

  // the keyboard alone: in, down, the second step and back, out
  await dots(page, 'Warm').focus()
  await page.keyboard.press('Enter')
  await expect(playlist.getByRole('menuitem', { name: 'Cambiar nombre' })).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowRight')
  const places = page.getByRole('menuitem')
  await expect(places.filter({ hasText: 'Sin carpeta' })).toBeEnabled()
  await expect(places.filter({ hasText: 'está acá' })).toBeDisabled()
  await expect(places.filter({ hasText: 'Loops' }), 'nothing is moved into «Loops»').toHaveCount(0)
  await page.keyboard.press('ArrowLeft')
  await expect(playlist.getByRole('menuitem', { name: 'Mover a otra carpeta' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(playlist).toHaveCount(0)
  await expect(dots(page, 'Warm')).toBeFocused()

  // a narrow and low window: the column is 220, nothing sticks out sideways and the menu of a low row goes up, whole
  await page.setViewportSize({ width: 1000, height: 520 })
  expect((await column.boundingBox())!.width).toBe(220)
  expect(await page.locator('[data-library-scroll]').evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0)
  await column.locator('[data-playlist-row="Warm"]').evaluate((e) => e.scrollIntoView({ block: 'end' }))
  await dots(page, 'Warm').click()
  await expect(playlist).toBeInViewport({ ratio: 1 })
  for (const light of [true, false]) {
    await theme(page, light)
    await expect(playlist).toBeVisible()
  }
})

test('Biblioteca: no playlist of «Loops» is offered anywhere, and they cannot be ordered or added to', async ({ page }) => {
  await openWarm(page)
  await tick(page, 0)
  await bar(page).getByRole('button', { name: 'Agregar a una playlist' }).click()
  await expect(page.getByRole('menuitem').first()).toBeVisible()
  await expect(page.getByRole('menuitem').filter({ hasText: /^Loops/ })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await bar(page).getByRole('button', { name: 'Nueva playlist con estos' }).click()
  await expect(page.locator('[data-new-playlist] option').first()).toBeAttached()
  await expect(page.locator('[data-new-playlist] option', { hasText: 'Loops' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await bar(page).getByRole('button', { name: 'Cancelar' }).click()

  const folder = rail(page).locator('[data-folder="Loops"]')
  if (await folder.count() === 0) return
  await expect(folder.locator('[aria-haspopup=menu]')).toHaveCount(0)
  // a playlist inside that folder that PHA did not make (the copy may hold some): as protected as the folder
  const view = (await (await page.request.get(`${BASE}/api/rekordbox-review/playlist-view`, { timeout: 300_000 })).json()) as {
    tree: Array<{ id: string; name: string; kind: string; parentId: string | null }>; loopsFolderId?: string | null; loopPlaylistIds?: string[]
  }
  const loops = view.tree.find((n) => n.kind === 'folder' && (n.id === view.loopsFolderId || (n.name === 'Loops' && !n.parentId)))
  const inside = view.tree.find((n) => n.parentId === loops?.id && n.kind === 'playlist' && !view.loopPlaylistIds?.includes(n.id))
  if (!inside) return
  const protectedRow = rail(page).locator(`[data-playlist-row="${inside.name}"]`)
  await protectedRow.locator('button').first().click()
  await expect(page.locator('[data-list-title]')).toHaveText(inside.name)
  await expect(protectedRow.locator('[aria-haspopup=menu]')).toHaveCount(0)
  await expect(page.locator('[data-order-start]')).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Agregar tracks' })).toHaveCount(0)
})

test('Biblioteca: «Qué significa cada color», the wheel with mouse and keyboard, closed every way, dark, light and narrow', async ({ page }) => {
  await openWarm(page)
  const dialog = page.getByRole('dialog')
  const centre = dialog.locator('[data-wheel-centre]')
  const open = async () => { await page.locator('[data-colours]').click(); await expect(dialog.locator('[data-color-wheel]')).toBeVisible() }
  await open()
  await expect(dialog.locator('[data-arc]')).toHaveCount(6)
  await expect(dialog.locator('[data-pad]')).toHaveCount(5)
  await expect(dialog.locator('[data-plain-colour]')).toHaveCount(2)
  await expect(centre).toContainText('Cada color')
  await expect(dialog, 'no compatibility is said here').not.toContainText('va con')
  for (const light of [false, true]) {
    await theme(page, light)
    await dialog.locator('[data-arc="AQUAMARINE"]').hover()
    await expect(centre).toContainText('Celeste')
    await expect(centre).toContainText('Camelot')
    await expect(dialog.locator('[data-arc][data-dim]')).toHaveCount(5)
    await page.mouse.move(5, 5)
  }
  await theme(page, false)
  expect((await dialog.locator('[data-color-wheel]').boundingBox())!.width).toBeLessThanOrEqual(824)
  await dialog.locator('[data-arc="PURPLE"]').focus()
  await expect(centre).toContainText('Violeta')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await open()
  await page.mouse.click(5, 5)
  await expect(dialog).toHaveCount(0)
  await open()
  await dialog.getByRole('button', { name: 'Cerrar' }).click()
  await expect(dialog).toHaveCount(0)

  await page.setViewportSize({ width: 800, height: 900 })
  await open()
  const wheel = (await dialog.locator('svg').last().boundingBox())!
  const pads = (await dialog.locator('[data-pad]').first().boundingBox())!
  expect(pads.y, 'one column').toBeGreaterThan(wheel.y)
})

test('Biblioteca: choosing rows and their bar, the open track (cues, rails) and «Sacar track» closed every way', async ({ page }) => {
  await openWarm(page)
  await expect(bar(page), 'nothing chosen: no bar').toHaveCount(0)
  await expect(rows(page).first().locator('input[type="checkbox"]'), 'the box is there for the keyboard').toBeEnabled({ timeout: 120_000 })
  await tick(page, 0)
  await expect(bar(page).getByText('1 elegido')).toBeVisible()
  // once something is chosen, a click on a row chooses it too and opens nothing
  await rows(page).nth(1).locator('td').nth(2).click()
  await expect(bar(page).getByText('2 elegidos')).toBeVisible()
  await expect(page.locator('[data-track-detail]')).toHaveCount(0)
  await bar(page).getByRole('button', { name: 'Cancelar' }).click()
  await expect(bar(page)).toHaveCount(0)
  // and with the keyboard alone
  await rows(page).first().locator('input[type="checkbox"]').focus()
  await page.keyboard.press('Space')
  await expect(bar(page).getByText('1 elegido')).toBeVisible()
  await page.keyboard.press('Space')
  await expect(bar(page)).toHaveCount(0)

  // the open track. A track the earlier tests added is a one-second stand-in file: the waveform checks need a real one
  const detail = page.locator('[data-track-detail]')
  const seekBar = detail.locator('input[type="range"]') // the position is the player's seek bar (0..1000 of the track)
  const timeText = detail.locator('[data-audio-time]')
  const lengthOf = async (): Promise<number> => {
    const [m, sec] = ((await timeText.innerText()).match(/de (\d+):(\d{2})/) ?? ['', '0', '0']).slice(1).map(Number)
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
  await expect(rail.locator('canvas').first()).toBeVisible({ timeout: 60_000 })
  const position = async (): Promise<number> => (Number(await seekBar.inputValue()) / 1000) * duration
  const cue = detail.locator('[data-cue]').first()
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

  // «⋯»: it opens inside the panel (not cut off by it), and the file of the track is said when asked
  await detail.getByRole('button', { name: 'Más opciones del track' }).click()
  for (const item of await page.getByRole('menuitem').all()) await expect(item).toBeInViewport({ ratio: 1 })
  await page.keyboard.press('Escape')
  await menu(page, 'Más opciones del track', 'Mostrar el archivo')
  await expect(detail.locator('[data-track-file]')).toContainText(/\.(wav|aiff?|mp3|flac)/i)

  // «Sacar el track»: the dialog closes with Cancelar, with the backdrop, and the choice radios change what it says
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  for (const how of ['Cancelar', 'backdrop'] as const) {
    await menu(page, 'Más opciones del track', 'Sacar el track')
    await expect(dialog).toBeVisible()
    await expect(dialog.getByRole('button', { name: 'Sacar', exact: true })).toBeDisabled({ timeout: 120_000 })
    const rb = dialog.getByLabel('También de Rekordbox')
    if (await rb.count()) {
      await rb.check()
      await expect(dialog.getByRole('button', { name: 'Sacar', exact: true }), 'changing the answer asks for the confirmation again').toBeDisabled()
      await dialog.getByLabel('Solo de PHA').check()
    }
    if (how === 'Cancelar') await dialog.getByRole('button', { name: 'Cancelar' }).click()
    else await page.mouse.click(5, 5)
    await expect(dialog).toBeHidden()
  }
  await detail.getByRole('button', { name: 'Cerrar detalle' }).click()
  await expect(detail).toHaveCount(0)
})

test('Biblioteca · «Cambiar el orden»: the same table, rows that stay put, arrows, dragging, take out, put back, leaving and saving (the write is a stand-in)', async ({ page }) => {
  const sent: Array<Record<string, unknown>> = []
  let answer: 'closed' | 'ok' = 'closed'
  await page.route('**/api/rekordbox-review/playlist-edit', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    sent.push(body)
    if (answer === 'closed') return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar una playlist: no se cambió nada.' }) })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlistId: body.playlistId, order: body.order, removed: [], added: [], backup: 'stand-in' }) })
  })
  await openWarm(page)
  await expect(page.locator('[data-reread]')).toBeEnabled({ timeout: 300_000 })
  const total = await rows(page).count()

  // entering cleans the search, the view's order, what was chosen and the open track
  await page.getByRole('searchbox').fill('a')
  await page.locator('[data-playlist-table] th button', { hasText: 'BPM' }).click()
  await tick(page, 0)
  await page.locator('[data-order-start]').click()
  const orderRows = page.locator('[data-order-row]')
  await expect(orderRows).toHaveCount(total)
  await expect(bar(page)).toHaveCount(0)
  const orderBar = page.locator('[data-order-bar]')
  const summary = orderBar.locator('[data-order-summary]')
  const save = orderBar.getByRole('button', { name: 'Guardar en Rekordbox' })
  await expect(save, 'nothing changed yet: nothing to save').toBeDisabled()
  await expect(summary).toHaveText('Todavía no cambiaste nada')
  await orderBar.getByRole('button', { name: 'Salir' }).click()
  await expect(orderRows).toHaveCount(0)
  await expect(page.getByRole('searchbox')).toHaveValue('')

  // the rows do not move going in or out, in dark and in light
  for (const light of [false, true]) {
    await theme(page, light)
    await page.waitForTimeout(400)
    const before = await boxes(page)
    await page.locator('[data-order-start]').click()
    await expect(orderRows).toHaveCount(total)
    await page.waitForTimeout(400)
    expect(await boxes(page), 'going in').toEqual(before)
    await orderBar.getByRole('button', { name: 'Salir' }).click()
    await page.waitForTimeout(400)
    expect(await boxes(page), 'going out').toEqual(before)
  }
  await theme(page, false)

  await page.locator('[data-order-start]').click()
  const ids = await orderRows.evaluateAll((els) => els.map((e) => e.getAttribute('data-order-row') ?? ''))
  const first = async (n: number, id: string) => expect(orderRows.nth(n)).toHaveAttribute('data-order-row', id)
  const lines = async () => (await page.locator('[data-junction]').allInnerTexts()).slice(0, 3).join('|')
  const lines0 = await lines()

  // down then up: back to the start, nothing to save
  await orderRows.nth(0).getByRole('button', { name: 'Bajar' }).click()
  await first(0, ids[1]!)
  await expect(save).toBeEnabled()
  await expect(summary).toHaveText('Moviste 1 track')
  await expect(orderBar).toContainText(`Warm queda con ${total} tracks`)
  await expect(page.locator('[data-playlist-status=pending]')).toContainText('Cambios sin guardar')
  await expectCentred(page, page.locator('[data-playlist-status=pending] svg'), 'waiting')
  expect(await lines(), 'the line between two tracks follows').not.toBe(lines0)
  await orderRows.nth(1).getByRole('button', { name: 'Subir' }).click()
  await first(0, ids[0]!)
  await expect(save).toBeDisabled()

  // dragging from anywhere in the row, to the third place and back
  await page.waitForTimeout(500)
  const height = (await orderRows.nth(2).boundingBox())!.height
  await orderRows.nth(0).dragTo(orderRows.nth(2), { targetPosition: { x: 200, y: height - 4 } })
  await first(2, ids[0]!)
  await page.waitForTimeout(500)
  await orderRows.nth(2).dragTo(orderRows.nth(0), { targetPosition: { x: 200, y: 4 } })
  await first(0, ids[0]!)
  await expect(save).toBeDisabled()

  // held at the edge, the list scrolls by itself
  const scroller = page.locator('[data-library-scroll]')
  await page.waitForTimeout(500)
  const from = (await orderRows.nth(0).boundingBox())!
  const view = (await scroller.boundingBox())!
  await page.mouse.move(from.x + 200, from.y + 10)
  await page.mouse.down()
  for (const dy of [20, 19, 18]) await page.mouse.move(from.x + 200, view.y + view.height - dy, { steps: 6 })
  await expect.poll(() => scroller.evaluate((e) => e.scrollTop)).toBeGreaterThan(100)
  await page.mouse.up()
  await orderBar.getByRole('button', { name: 'Descartar' }).click()
  await expect(orderRows).toHaveCount(0)
  await scroller.evaluate((e) => { e.scrollTop = 0 })

  // take one out and put it back where it was
  await page.locator('[data-order-start]').click()
  await orderRows.nth(1).getByRole('button', { name: 'Sacar de la playlist' }).click()
  await expect(orderRows).toHaveCount(total - 1)
  await expect(summary).toHaveText('Sacaste 1 track')
  await page.locator('[data-order-removed]').getByRole('button', { name: 'Volver a poner' }).click()
  await expect(orderRows).toHaveCount(total)
  await first(1, ids[1]!)
  await expect(save).toBeDisabled()

  // with changes: another playlist is not opened, another section keeps the draft, reading again does not step on it
  await orderRows.nth(0).getByRole('button', { name: 'Bajar' }).click()
  await rail(page).locator('[data-playlist-row="Peak"] > button').click()
  await expect(orderBar).toHaveAttribute('data-blocked', 'true')
  await expect(summary).toHaveText('Guardá o descartá estos cambios antes de salir')
  await expect(page.locator('[data-list-title]')).toHaveText('Warm')
  await page.locator('nav button', { hasText: 'Preparar' }).first().click()
  await page.locator('nav button', { hasText: 'Biblioteca' }).first().click()
  await first(0, ids[1]!)
  await page.locator('[data-reread]').click()
  await expect(page.locator('[data-reread]')).toBeEnabled({ timeout: 300_000 })
  await first(0, ids[1]!)
  expect(sent).toHaveLength(0)

  // save: Rekordbox open (refused, nothing lost), then «Probar otra vez»
  await save.click()
  await expect(orderBar.locator('[data-order-error]')).toContainText('Cerrá Rekordbox')
  await first(0, ids[1]!)
  expect(sent).toHaveLength(1)
  answer = 'ok'
  await orderBar.locator('[data-order-error]').getByRole('button', { name: 'Probar otra vez' }).click()
  await expect(page.locator('[data-order-saved]')).toContainText(`Warm tiene ${total} tracks`)
  await expect(orderRows).toHaveCount(0)
  await expect(rows(page)).toHaveCount(total)
  expect(sent[1]).toMatchObject({ order: [ids[1], ids[0], ...ids.slice(2)], expectedBefore: ids, confirm: true })
  await page.locator('[data-order-bar]').getByRole('button', { name: 'Cerrar' }).click()
  await expect(page.locator('[data-order-bar]')).toHaveCount(0)
})

test('Biblioteca · «Cambiar el orden»: with the keyboard alone, and with a repeated track it does not start', async ({ page }) => {
  await openWarm(page)
  await page.setViewportSize({ width: 1000, height: 800 })
  await page.locator('[data-order-start]').focus()
  await page.keyboard.press('Enter')
  const orderRows = page.locator('[data-order-row]')
  const moved = (await orderRows.nth(0).getAttribute('data-order-row'))!
  await orderRows.nth(0).getByRole('button', { name: 'Bajar' }).focus()
  await page.keyboard.press('Enter')
  await expect(orderRows.nth(1)).toHaveAttribute('data-order-row', moved)
  await page.keyboard.press('Enter')
  await expect(orderRows.nth(2), 'the focus goes with the track').toHaveAttribute('data-order-row', moved)
  const discard = page.locator('[data-order-bar]').getByRole('button', { name: 'Descartar' })
  await discard.focus()
  await page.keyboard.press('Enter')
  await expect(orderRows).toHaveCount(0)

  await page.route('**/api/rekordbox-review/playlist-view', async (route) => {
    const real = await (await route.fetch()).json() as { tree: Array<{ name: string; contentIds: string[] }> }
    const warm = real.tree.find((n) => n.name === 'Warm')!
    warm.contentIds = [...warm.contentIds, warm.contentIds[0]!]
    await route.fulfill({ json: real })
  })
  await openWarm(page)
  await page.locator('[data-order-start]').click()
  await expect(page.getByRole('alert').filter({ hasText: 'más de una vez' })).toBeVisible()
  await expect(orderRows).toHaveCount(0)
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

test('Biblioteca · «Cambiar el orden» on Groove (the longest one): every move answers at once', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await openWarm(page)
  await rail(page).locator('[data-playlist-row="Groove"] > button').click()
  await expect.poll(() => rows(page).count()).toBeGreaterThan(90)
  const clickAndPaint = (selector: string) => page.evaluate((s) => new Promise<number>((done) => {
    const t0 = performance.now()
    ;(document.querySelector(s) as HTMLElement).click()
    requestAnimationFrame(() => requestAnimationFrame(() => done(performance.now() - t0)))
  }), selector)
  const entering = await clickAndPaint('[data-order-start]')
  const moves: number[] = []
  for (let i = 0; i < 6; i++) moves.push(await clickAndPaint('[data-order-row] .pha-order-btn[aria-label="Bajar"]'))
  console.log(`Groove: entering ${Math.round(entering)} ms, moves ${moves.map(Math.round).join(' ')} ms`)
  expect(entering).toBeLessThan(1500)
  expect(Math.max(...moves)).toBeLessThan(500)
  await page.locator('[data-order-bar] button', { hasText: /Descartar|Salir/ }).click()
  expect(errors).toEqual([])
})

test('Biblioteca · «Nueva playlist»: name rule, folder, empty or with the chosen tracks; saving sends them (the write itself is a stand-in)', async ({ page }) => {
  const sent: Array<Record<string, unknown>> = []
  let answer: 'closed' | 'ok' = 'closed'
  await page.route('**/api/rekordbox-review/playlist-create', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    sent.push(body)
    if (answer === 'closed') return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar una playlist: no se cambió nada.' }) })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlistId: '999', name: body.name, parentId: body.parentId ?? 'root', order: body.order, backup: 'stand-in' }) })
  })
  await openWarm(page)
  const panel = page.locator('[data-new-playlist]')
  const create = panel.getByRole('button', { name: 'Crear en Rekordbox' })

  // one button for both: its menu closes with Escape and with a click outside, and works with the keyboard
  const add = page.locator('[data-playlist-rail] [data-new]')
  const items = page.getByRole('menu', { name: 'Nueva' }).getByRole('menuitem')
  await add.click()
  await expect(items).toHaveText(['Playlist', 'Carpeta'])
  await page.keyboard.press('Escape')
  await expect(items).toHaveCount(0)
  await expect(add).toBeFocused()
  await add.click()
  await page.mouse.click(1, 1)
  await expect(items).toHaveCount(0)
  await add.press('Enter')
  await expect(items.first()).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(panel.getByLabel('Nombre')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await expect(add).toBeFocused()

  await add.click()
  await items.filter({ hasText: 'Playlist' }).click()
  await expect(create, 'no name yet').toBeDisabled()

  const name = panel.getByLabel('Nombre')
  await name.fill('a > b')
  await expect(panel.locator('[data-new-playlist-problem]')).toContainText('no puede llevar el signo >')
  await expect(create).toBeDisabled()
  await name.fill('Nuevos')
  await expect(panel.locator('[data-new-playlist-problem]'), 'a playlist with that name is already at the start').toContainText('Ya hay una playlist')
  await name.fill('Prueba de PHA')
  await expect(panel.locator('[data-new-playlist-problem]')).toHaveCount(0)
  await expect(panel.locator('[data-new-playlist-note]')).toHaveText('Rekordbox tiene que estar cerrado. PHA hace una copia antes.')
  await expect(create).toBeEnabled()
  await panel.locator('select').selectOption({ index: 1 })
  const folderId = await panel.locator('select').inputValue()
  expect(folderId).not.toBe('')

  // refused (Rekordbox open), then «Probar otra vez» works
  await create.click()
  await expect(panel.locator('[data-new-playlist-error]')).toContainText('Cerrá Rekordbox')
  expect(sent).toHaveLength(1)
  answer = 'ok'
  await panel.getByRole('button', { name: 'Probar otra vez' }).click()
  await expect(panel.locator('[data-new-playlist-saved]')).toContainText('Prueba de PHA')
  expect(sent[1]).toMatchObject({ name: 'Prueba de PHA', parentId: folderId, order: [], confirm: true })
  await panel.getByRole('button', { name: 'Cerrar' }).click()
  await expect(panel).toHaveCount(0)

  // with the chosen tracks, in the order they were chosen
  await tick(page, 3)
  await tick(page, 1)
  await bar(page).getByRole('button', { name: 'Nueva playlist con estos' }).click()
  await panel.getByLabel('Nombre').fill('Con dos')
  await expect(panel.locator('[data-new-playlist-note]')).toContainText('Se crea con los 2 tracks que elegiste.')
  await panel.getByRole('button', { name: 'Crear en Rekordbox' }).click()
  await expect(panel.locator('[data-new-playlist-saved]')).toContainText('Con dos')
  expect((sent[2]?.order as string[]).length).toBe(2)
})

test('Biblioteca · «Ordenar por»: the date it was added, newest first, and the filter by that date', async ({ page }) => {
  await openWarm(page)
  type View = { tracks: Record<string, { title: string; addedDate?: string | null }> }
  const view = (await (await page.request.get(`${BASE}/api/rekordbox-review/playlist-view`, { timeout: 300_000 })).json()) as View
  const dates = new Map(Object.values(view.tracks).map((t) => [t.title, t.addedDate ?? '']))
  const shownDates = async () => (await titles(page)).map((t) => dates.get(t) ?? '').filter(Boolean)
  const all = await rows(page).count()
  const own = await titles(page)

  await filter(page, 'Fecha de agregado')
  const sorted = await shownDates()
  expect(sorted.length).toBeGreaterThan(1)
  expect([...sorted].sort().reverse(), 'newest first').toEqual(sorted)
  await filter(page, 'El orden de la playlist')
  expect(await titles(page)).toEqual(own)

  await filter(page, 'Últimos 90 días')
  const limit = new Date(Date.now() - 90 * 86_400_000).toISOString().slice(0, 10)
  expect(await rows(page).count()).toBeLessThanOrEqual(all)
  for (const d of await shownDates()) expect(d >= limit, `${d} is inside the last 90 days`).toBe(true)
  await filter(page, 'Hace más de 6 meses')
  const limitOld = new Date(Date.now() - 180 * 86_400_000).toISOString().slice(0, 10)
  for (const d of await shownDates()) expect(d < limitOld, `${d} is older than 6 months`).toBe(true)
  await filter(page, 'En cualquier fecha')
  await expect(rows(page), 'any date brings every track back').toHaveCount(all)
})

test('Biblioteca · «Agregar a una playlist»: the ones already there are said, one press writes the new ones (the write itself is a stand-in)', async ({ page }) => {
  const sent: Array<Record<string, unknown>> = []
  let answer: 'closed' | 'ok' = 'closed'
  await page.route('**/api/rekordbox-review/playlist-add', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    sent.push(body)
    if (answer === 'closed') return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar una playlist: no se cambió nada.' }) })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, playlistId: body.playlistId, order: [...(body.expectedBefore as string[]), ...(body.add as string[])], added: body.add, backup: 'stand-in' }) })
  })
  await openWarm(page)
  await tick(page, 0)
  await tick(page, 1)
  const add = bar(page).getByRole('button', { name: 'Agregar a una playlist' })

  // the playlist they are already in: nothing to write
  await add.click()
  await page.getByRole('menuitem', { name: /^Todo › Warm/ }).click()
  await expect(bar(page)).toContainText('Los que elegiste ya están en')
  await expect(bar(page).getByRole('button', { name: 'Agregar en Rekordbox' })).toBeDisabled()
  await bar(page).getByRole('button', { name: 'Volver' }).click()
  expect(sent).toHaveLength(0)

  await add.click()
  await page.getByRole('menuitem', { name: /^Nuevos/ }).click()
  await expect(bar(page)).toContainText(/Se agregan? \d tracks? al final de Nuevos/)
  await bar(page).getByRole('button', { name: 'Agregar en Rekordbox' }).click()
  await expect(bar(page).locator('[data-selection-error]')).toContainText('Cerrá Rekordbox')
  await expect(bar(page), 'the choice is still there').toContainText('al final de Nuevos')
  expect(sent).toHaveLength(1)
  answer = 'ok'
  await bar(page).getByRole('button', { name: 'Probar otra vez' }).click()
  await expect(bar(page).locator('[data-add-saved]')).toContainText('Agregado a Nuevos y revisado')
  expect(sent[1]).toMatchObject({ confirm: true })
  const added = sent[1]?.add as string[]
  expect(added.length).toBeGreaterThan(0)
  for (const id of added) expect((sent[1]?.expectedBefore as string[]).includes(id), 'never a track the playlist already has').toBe(false)
  await bar(page).getByRole('button', { name: 'Cerrar' }).click()
  await expect(bar(page)).toHaveCount(0)
})

test('Biblioteca · «Loops por color»: what enters and leaves, who stays out and why, pin / exclude / take back, one press writes what was seen (the Python side is a stand-in)', async ({ page }) => {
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
  await page.locator('[data-playlist-rail] button', { hasText: 'Loops por color' }).click()
  const panel = page.locator('[data-loop-playlists]')
  const loopBar = panel.locator('[data-loop-bar]')
  await expect(panel.locator('[data-loop-status]')).toContainText('desactualizado')
  await expect(panel).toContainText('1 track no se evalúa: tiene una duda sin contestar.')
  await expect(panel).toContainText('2 tracks no se evalúan todavía')
  await expect(loopBar).toContainText('Entran 2 tracks y sale 1')
  await expect(loopBar).toContainText('Se crea la carpeta «Loops».')
  await expect(loopBar).toContainText('Se renombra «Color uno viejo» a «Color 1».')
  await expect(panel.locator('[data-loop-tab="0"]')).toContainText('entran 2')
  await panel.locator('[data-loop-tab="0"]').click()
  await expect(panel.locator('[data-loop-entry="111"]')).toContainText('Entra')
  await expect(panel.locator('[data-loop-entry="222"]')).toContainText('Fijado a mano')
  await expect(panel.locator('[data-loop-entry="222"]')).toContainText('No cumple la regla: Tiene Rojo en 3:10.')

  // decisions: take out / let the rule decide / add anyway / back to the rule
  await panel.locator('[data-loop-entry="111"]').getByRole('button', { name: 'Sacarlo' }).click()
  await panel.locator('[data-loop-entry="222"]').getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await panel.getByRole('button', { name: /Ver quiénes quedan afuera/ }).click()
  await expect(panel.locator('[data-loop-out="333"]')).toContainText('En 1:23')
  await panel.locator('[data-loop-out="333"]').getByRole('button', { name: 'Agregar igual' }).click()
  await panel.locator('[data-loop-out="444"]').getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await expect.poll(() => decided).toEqual([{ loop: 0, contentId: '111', action: 'exclude' }, { loop: 0, contentId: '222', action: 'clear' },
    { loop: 0, contentId: '333', action: 'pin' }, { loop: 0, contentId: '444', action: 'clear' }])

  // a written track PHA cannot judge right now stays in its playlist, and the row says why; one that leaves is listed
  await panel.locator('[data-loop-tab="1"]').click()
  await expect(panel.locator('[data-loop-entry="555"]')).toContainText('Se queda como está: le faltan secciones por marcar')
  await expect(panel.locator('[data-loop-leaves="777"]')).toContainText('Sale')

  // only looks until the press: then the write goes with the lists that were seen
  expect(written.every((w) => w.dryRun === true && w.confirm === undefined)).toBe(true)
  await loopBar.getByRole('button', { name: 'Actualizar en Rekordbox' }).click()
  await expect.poll(() => written.filter((w) => w.confirm === true)).toHaveLength(1)
  const real = written.find((w) => w.confirm === true) as { expected: Record<string, unknown> }
  expect(real).toMatchObject({ expected: { '0': ['111', '222'], '1': ['555'] } })
  expect(Object.keys(real.expected)).toEqual(['0', '1', '2', '3', '4', '5'])
  await panel.getByRole('button', { name: 'Biblioteca' }).click()
  await expect(panel).toHaveCount(0)
})

// The same screen with the REAL Python behind it (no stand-in): the sandbox holds tracks with all their sections marked,
// so they are the ones that enter a playlist. The write goes to the sandbox copy of master.db (never the real one),
// and the test leaves the decisions and the playlists as it found them.
test('Biblioteca · «Loops por color» with the real Python: pin / exclude / take back and the write on the sandbox copy', async ({ page }) => {
  await openWarm(page)
  // the copy starts as the person's library is today, which may be behind: bring its playlists up to date first
  type Loops = { outdated: boolean; playlists: Array<{ loop: number | string; willBeCreated: boolean; entries: Array<{ contentId: string }> }> }
  const loops = (await (await page.request.get(`${BASE}/api/rekordbox-review/loop-playlists-state`, { timeout: 300_000 })).json()) as Loops
  if (loops.outdated) {
    const expected = Object.fromEntries(loops.playlists.filter((p) => p.willBeCreated).map((p) => [String(p.loop), p.entries.map((e) => e.contentId)]))
    const res = await page.request.post(`${BASE}/api/rekordbox-review/loop-playlists-write`, { data: { expected, confirm: true }, timeout: 300_000 })
    expect(res.ok(), await res.text()).toBe(true)
  }
  await page.locator('[data-playlist-rail] button', { hasText: 'Loops por color' }).click()
  const panel = page.locator('[data-loop-playlists]')
  const status = panel.locator('[data-loop-status]')
  const write = panel.locator('[data-loop-bar]').getByRole('button', { name: 'Actualizar en Rekordbox' })
  await expect(status).toContainText('Sincronizada', { timeout: 300_000 })
  // one colour is open at a time: the one that was open has to finish folding away first
  const openLoop = async (name: RegExp): Promise<void> => {
    await panel.locator('[data-loop-tab]', { hasText: name }).click()
    await expect(panel.locator('[data-loop-current]')).toHaveCount(1)
  }

  // who is in Azul, and why almost everybody is not evaluated
  await openLoop(/Azul/)
  await expect(panel.locator('[data-loop-entry]').first()).toBeVisible()
  await expect(panel).toContainText('no se evalúan todavía')
  // any one of them that can be judged today (one that cannot just stays where it is)
  const mine = (await panel.locator('[data-loop-entry]').filter({ hasNot: page.locator('[data-loop-held]') }).first().getAttribute('data-loop-entry')) as string
  expect(mine).toMatch(/^\d+$/)

  // «Agregar igual» on a playlist the track is not in, then back to the rule: nothing to write at the end
  await openLoop(/Naranja/)
  await panel.getByRole('button', { name: /Ver quiénes quedan afuera/ }).click()
  await panel.locator(`[data-loop-out="${mine}"]`).getByRole('button', { name: 'Agregar igual' }).click()
  await expect(panel.locator(`[data-loop-entry="${mine}"]`)).toContainText('Fijado a mano', { timeout: 120_000 })
  await expect(status).toContainText('desactualizado', { timeout: 120_000 })
  await panel.locator(`[data-loop-entry="${mine}"]`).getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await expect(panel.locator(`[data-loop-entry="${mine}"]`)).toHaveCount(0, { timeout: 120_000 })
  await expect(status).toContainText('Sincronizada', { timeout: 120_000 })

  // take it out of Azul: the screen says what would change before the write, and the press does it
  await openLoop(/Azul/)
  await panel.locator(`[data-loop-entry="${mine}"]`).getByRole('button', { name: 'Sacarlo' }).click()
  await expect(status).toContainText('desactualizado', { timeout: 120_000 })
  await expect(panel.locator(`[data-loop-leaves="${mine}"]`)).toBeVisible({ timeout: 120_000 })
  await write.click()
  await expect(panel.locator('[data-loop-done]')).toBeVisible({ timeout: 300_000 })
  await expect(status).toContainText('Sincronizada', { timeout: 120_000 })

  // and back: the rule decides again, a second write puts the track back in Azul
  await panel.getByRole('button', { name: /Ver quiénes quedan afuera/ }).click()
  await panel.locator(`[data-loop-out="${mine}"]`).getByRole('button', { name: 'Dejar que decida la regla' }).click()
  await expect(status).toContainText('desactualizado', { timeout: 120_000 })
  await write.click()
  await expect(panel.locator('[data-loop-done]')).toBeVisible({ timeout: 300_000 })
  await expect(status).toContainText('Sincronizada', { timeout: 120_000 })
  await expect(panel.locator(`[data-loop-entry="${mine}"]`)).toHaveCount(1)
})

test('Biblioteca · carpetas y «Agregar tracks» with the real Python: a new playlist, two tracks, in and out of a new folder, renamed, deleted', async ({ page }) => {
  const stamp = String(Date.now()).slice(-6)
  const [playlist, folder] = [`PHA prueba ${stamp}`, `PHA carpeta ${stamp}`]
  const row = (name: string) => rail(page).locator('button.pha-rail-item', { hasText: name })
  const folderMenu = (name: string) => rail(page).locator(`[data-folder="${name}"] [aria-haspopup=menu]`)
  const dialogSubmit = page.locator('[data-folder-dialog] button[type=submit]')
  await openWarm(page)

  const addNew = async (what: string): Promise<void> => {
    await rail(page).locator('[data-new]').click()
    await page.getByRole('menu', { name: 'Nueva' }).getByRole('menuitem', { name: what }).click()
  }
  await addNew('Playlist')
  await page.locator('[data-new-playlist] input').fill(playlist)
  await page.locator('[data-new-playlist] button[type=submit]').click()
  await expect(page.locator('[data-new-playlist-saved]')).toBeVisible({ timeout: 120_000 })
  await page.locator('[data-new-playlist]').getByRole('button', { name: 'Cerrar' }).click()
  await expect(page.locator('[data-list-title]')).toHaveText(playlist)

  await page.getByRole('button', { name: 'Agregar tracks' }).click()
  const free = page.locator('[data-add-tracks] input[type=checkbox]:not([disabled])')
  await free.first().check()
  await free.nth(1).check()
  await page.locator('[data-add-tracks] button[type=submit]').click()
  await expect(page.locator('[data-add-saved]')).toContainText(`2 tracks agregados a ${playlist}`, { timeout: 120_000 })
  await page.getByRole('dialog').getByRole('button', { name: 'Cerrar' }).click()
  await expect(rows(page)).toHaveCount(2, { timeout: 120_000 })
  await expect(page.locator('[data-playlist-status=ok]')).toContainText('Sincronizada', { timeout: 60_000 })
  await expectCentred(page, page.locator('[data-playlist-status=ok] svg'), 'up to date')

  // the order, saved for real in the copy: swap, then take one out, read back each time
  const orderNow = async () => {
    const view = (await (await page.request.get(`${BASE}/api/rekordbox-review/playlist-view`, { timeout: 300_000 })).json()) as { tree: Array<{ name: string; contentIds: string[] }> }
    return view.tree.find((n) => n.name === playlist)!.contentIds
  }
  const [one, two] = await orderNow()
  const orderBar = page.locator('[data-order-bar]')
  await page.locator('[data-order-start]').click()
  await page.locator('[data-order-row]').first().getByRole('button', { name: 'Bajar' }).click()
  await orderBar.getByRole('button', { name: 'Guardar en Rekordbox' }).click()
  await expect(page.locator('[data-order-saved]')).toBeVisible({ timeout: 300_000 })
  await expect.poll(orderNow, { timeout: 300_000 }).toEqual([two, one])
  await expect(page.locator('[data-reread]')).toBeEnabled({ timeout: 300_000 })
  await page.locator('[data-order-start]').click()
  await page.locator('[data-order-row]').nth(1).getByRole('button', { name: 'Sacar de la playlist' }).click()
  await orderBar.getByRole('button', { name: 'Guardar en Rekordbox' }).click()
  await expect(page.locator('[data-order-saved]')).toContainText(`${playlist} tiene 1 track`, { timeout: 300_000 })
  await expect.poll(orderNow, { timeout: 300_000 }).toEqual([two])
  await orderBar.getByRole('button', { name: 'Cerrar' }).click()
  await expect(rows(page)).toHaveCount(1, { timeout: 120_000 })

  await addNew('Carpeta')
  await page.locator('[data-folder-dialog] input').fill(folder)
  await dialogSubmit.click()
  await expect(folderMenu(folder)).toBeVisible({ timeout: 120_000 })

  // while it is being written there is one line and it does not say «up to date»
  const line = page.locator('[data-playlist-status]')
  const openPlaces = async (): Promise<void> => {
    await dots(page, playlist).click()
    await page.getByRole('menuitem', { name: 'Mover a otra carpeta' }).click()
  }
  const moveTo = async (place: string): Promise<void> => {
    await openPlaces()
    await page.getByRole('menuitem', { name: place, exact: true }).click()
    await expect(line).toHaveCount(1)
    await expect(line).toHaveAttribute('data-playlist-status', 'sync')
    await expectCentred(page, line.locator('svg'), 'being written')
    await expect(line).toHaveAttribute('data-playlist-status', 'ok', { timeout: 120_000 })
    await expect(async () => {
      await openPlaces()
      const here = page.getByRole('menuitem').filter({ hasText: 'está acá' })
      await expect(here).toContainText(place, { timeout: 2_000 })
      await page.keyboard.press('Escape')
    }).toPass({ timeout: 120_000 })
  }
  // the menu just closed is still fading out: the folder's own one is named
  const folderItem = (name: string) => page.getByRole('menu', { name: /opciones de la carpeta/ }).getByRole('menuitem', { name })
  await moveTo(folder)
  await moveTo('Sin carpeta')
  await moveTo(folder)

  await folderMenu(folder).click()
  await folderItem('Cambiar nombre').click()
  await page.locator('[data-folder-dialog] input').fill(`${folder} b`)
  await dialogSubmit.click()
  await expect(folderMenu(`${folder} b`)).toBeVisible({ timeout: 120_000 })

  await folderMenu(`${folder} b`).click()
  await folderItem('Borrar carpeta…').click()
  await expect(page.getByRole('dialog')).toContainText(playlist)
  await dialogSubmit.click()
  await expect(folderMenu(`${folder} b`)).toHaveCount(0, { timeout: 120_000 })
  await expect(row(playlist), 'the playlist is still there, with its tracks').toContainText('1')

  // deleting it: first what it says, with a track still waiting to get into it (made up for this look)
  const openDelete = async (): Promise<void> => {
    await dots(page, playlist).click()
    await page.getByRole('menuitem', { name: 'Borrar playlist…' }).click()
  }
  await page.route('**/api/tracks', async (route) => {
    const real = await (await route.fetch()).json() as { tracks: Array<Record<string, unknown>> }
    const waiting = { ...real.tracks[0], registryTrackId: 'made-up', artist: 'Alguien', title: 'En espera', rekordboxStatus: 'imported', isForgotten: false, playlistName: playlist }
    await route.fulfill({ json: { ...real, tracks: [...real.tracks, waiting] } })
  })
  await openDelete()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('Tiene 1 track. Los tracks no se borran: se borra solo la playlist, en Rekordbox.')
  await expect(dialog.locator('[data-delete-waiting]')).toContainText('va a entrar a Rekordbox igual, pero sin playlist')
  await expect(dialog.locator('[data-delete-waiting] li')).toHaveText(['Alguien — En espera'])
  await dialog.getByRole('button', { name: 'Cancelar' }).click()
  await expect(dialog).toHaveCount(0)
  await page.unroute('**/api/tracks')

  // with Rekordbox open nothing is deleted and the line says so, with «Reintentar»
  await page.route('**/api/rekordbox-review/playlist-folders', (route) => route.fulfill({
    status: 409, json: { ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox (y su Agent) para cambiar carpetas o playlists: no se cambió nada.' },
  }))
  await openDelete()
  await dialogSubmit.click()
  await expect(page.locator('[data-playlist-status=error]')).toContainText(/No se pudo borrar «.*»\. Cerrá Rekordbox/)
  await expectCentred(page, page.locator('[data-playlist-status=error] svg').first(), 'failed')
  await expect(row(playlist)).toHaveCount(1)
  await page.unroute('**/api/rekordbox-review/playlist-folders')

  // «Reintentar», with Rekordbox closed, deletes it: the list goes back to «Todos»
  await page.locator('[data-playlist-status=error]').getByRole('button', { name: 'Reintentar' }).click()
  await expect(row(playlist)).toHaveCount(0, { timeout: 120_000 })
  await expect(page.locator('[data-list-title]')).toHaveText('Todos')
})
