// The buttons outside «Para revisar» that save or remove something, clicked for real in the sandbox (:5199).
// «Sacar track» MOVES audio files, and the sandbox's copies of data/ point at the REAL audio: this file only really
// removes files it creates inside the sandbox; for everything else the removing requests are stopped in the browser.
import { type Page } from '@playwright/test'
import { test, expect } from './fixtures'
import { existsSync, readFileSync, rmSync } from 'node:fs'
import { join } from 'node:path'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)
const SANDBOX = process.env.PHA_SANDBOX_DIR ?? 'C:\\phc\\gate'
const LIBRARY = join(SANDBOX, 'lib')
// titles of their own on every run: an earlier run's entries stay in the sandbox registry
const RUN = String(Date.now()).slice(-6)
const UNO = `Pantalla Uno ${RUN}`
const DOS = `Pantalla Dos ${RUN}`
const TRES = `Pantalla Tres ${RUN}`
const CUATRO = `Pantalla Cuatro ${RUN}`

const json = <T>(path: string): T => JSON.parse(readFileSync(path, 'utf8')) as T
const CONFIG = join(SANDBOX, 'frontend', '.local', 'pha-config.json')
const config = (): Record<string, unknown> => (existsSync(CONFIG) ? json(CONFIG) : {}) // written by the first save
type Entry = { path: { current_audio_path: string }; metadata: { title: string | null }; rekordbox: { content_id: string | null }; discover_classification?: { rekordbox_status: string } }
const entry = (title: string): Entry | undefined => Object.values(json<{ tracks: Record<string, Entry> }>(join(SANDBOX, 'data', 'track_registry.json')).tracks).find((t) => t.metadata.title === title)

function wav(): Buffer {
  const data = Buffer.alloc(16000)
  const head = Buffer.alloc(44)
  head.write('RIFF', 0); head.writeUInt32LE(36 + data.length, 4); head.write('WAVEfmt ', 8); head.writeUInt32LE(16, 16)
  head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22); head.writeUInt32LE(8000, 24); head.writeUInt32LE(16000, 28)
  head.writeUInt16LE(2, 32); head.writeUInt16LE(16, 34); head.write('data', 36); head.writeUInt32LE(data.length, 40)
  return Buffer.concat([head, data])
}

const nav = (page: Page, label: string) => page.locator('nav button', { hasText: label }).first()
const open = async (page: Page, label: string): Promise<void> => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await nav(page, label).click()
}
const virtualRow = (page: Page, title: string) => page.locator('tr', { hasText: title }).first()

/** The track must be one this file made: inside the sandbox library. */
const ownFile = (title: string): string => {
  const path = (entry(title) as Entry).path.current_audio_path
  expect(path.toLowerCase().replace(/\//g, '\\').startsWith(LIBRARY.toLowerCase() + '\\'), `${path} is inside the sandbox library`).toBe(true)
  return path
}

test.describe.configure({ mode: 'serial' })
test.beforeAll(() => {
  if (!existsSync(join(SANDBOX, '.gate_sandbox'))) throw new Error('the sandbox marker is missing: this is not the quality-gate sandbox')
  rmSync(LIBRARY, { recursive: true, force: true })
  rmSync(CONFIG, { force: true }) // the sandbox server's own settings, from an earlier run
})

test('Ajustes: the library folder is saved', async ({ page }) => {
  await open(page, 'Ajustes')
  await page.getByPlaceholder('D:\\DJ Library', { exact: true }).fill(LIBRARY)
  await page.getByRole('button', { name: 'Guardar' }).first().click()
  await expect.poll(() => config().newOfficialLibraryPath).toBe(LIBRARY)
})

/** Rekordbox's playlists of the sandbox as the app reads them: path of the warm-up one, and who is in each. */
const playlistView = async (page: Page) => (await (await page.request.get(`${BASE}/api/rekordbox-review/playlist-view`, { timeout: 300_000 })).json()) as {
  tree: Array<{ id: string; name: string; kind: string; contentIds: string[] }>
}

test('Biblioteca: «Agregar archivos» copies the file, registers it and it ends up last in the chosen playlist', async ({ page }) => {
  expect(config().newOfficialLibraryPath).toBe(LIBRARY)
  await open(page, 'Biblioteca')
  await page.locator('input[type="file"]').setInputFiles({ name: 'uno.wav', mimeType: 'audio/wav', buffer: wav() })
  await page.getByPlaceholder('Título', { exact: true }).fill(UNO)
  await page.getByPlaceholder('Artista', { exact: true }).fill('PHA')
  await page.getByRole('button', { name: '★' }).nth(3).click()
  await page.getByTitle('pink', { exact: true }).click()
  const confirm = page.getByRole('button', { name: 'Confirmar', exact: true })
  await expect(confirm, 'no playlist is chosen on its own').toBeDisabled()
  const picker = page.getByRole('combobox', { name: 'Playlist de destino' })
  const warm = picker.locator('option', { hasText: /(^|> )warm$/i }).first()
  await expect(warm).toBeAttached({ timeout: 300_000 })
  const chosen = (await warm.textContent()) as string
  await picker.selectOption({ label: chosen })
  await confirm.click()
  await expect.poll(() => entry(UNO)?.discover_classification?.rekordbox_status, { timeout: 300_000 }).toBe('sent_pending_analysis')
  expect(existsSync(ownFile(UNO))).toBe(true)
  await expect.poll(() => entry(UNO)?.rekordbox.content_id, { message: 'the registry also gets the Rekordbox id (stamped right after the status)', timeout: 60_000 }).toBeTruthy()
  const name = chosen.split(' > ').pop()
  const target = (await playlistView(page)).tree.find((n) => n.kind === 'playlist' && n.name === name)
  expect(target?.contentIds.at(-1), `last track of «${chosen}» in Rekordbox`).toBe(entry(UNO)?.rekordbox.content_id)
  await expect(virtualRow(page, UNO)).toBeVisible({ timeout: 120_000 })
})

test('Biblioteca: «Crear nueva…» creates the playlist in the chosen folder with the track in it', async ({ page }) => {
  const title = `Pantalla Nueva ${RUN}`
  const playlist = `PHA prueba ${RUN}`
  await open(page, 'Biblioteca')
  await page.locator('input[type="file"]').setInputFiles({ name: 'nueva.wav', mimeType: 'audio/wav', buffer: wav() })
  await page.getByPlaceholder('Título', { exact: true }).fill(title)
  await page.getByPlaceholder('Artista', { exact: true }).fill('PHA')
  await page.getByRole('button', { name: '★' }).nth(3).click()
  await page.getByTitle('pink', { exact: true }).click()
  const confirm = page.getByRole('button', { name: 'Confirmar', exact: true })
  await page.getByRole('combobox', { name: 'Playlist de destino' }).selectOption({ label: 'Crear nueva…' })
  await expect(confirm, 'a new playlist needs a name').toBeDisabled()
  await page.getByRole('textbox', { name: 'Nombre de la playlist nueva' }).fill(playlist)
  const folders = page.getByRole('combobox', { name: 'Carpeta de la playlist nueva' })
  await expect(folders.locator('option').nth(1)).toBeAttached({ timeout: 300_000 })
  const folder = (await folders.locator('option').nth(1).textContent()) as string
  await folders.selectOption({ label: folder })
  await confirm.click()
  await expect.poll(() => entry(title)?.discover_classification?.rekordbox_status, { timeout: 300_000 }).toBe('sent_pending_analysis')
  const created = (await playlistView(page)).tree.filter((n) => n.kind === 'playlist' && n.name === playlist)
  expect(created.map((n) => n.contentIds), 'one new playlist, holding the track').toEqual([[entry(title)?.rekordbox.content_id]])
  const listed = (await (await page.request.get(`${BASE}/api/rekordbox-review/playlists`, { timeout: 300_000 })).json()) as { playlists: Array<{ path: string }> }
  expect(listed.playlists.map((p) => p.path)).toContain(`${folder} > ${playlist}`)
})

test('Biblioteca: «Enviar a Rekordbox» shows the preview first and then sends', async ({ page }) => {
  const added = await page.request.post(`${BASE}/api/library/add-local-files`, {
    headers: { 'X-PHA-Filename': 'dos.wav', 'X-PHA-Title': encodeURIComponent(DOS), 'X-PHA-Artist': 'PHA', 'X-PHA-Rating': '3', 'X-PHA-Color': 'blue', 'Content-Type': 'application/octet-stream', 'X-PHA-Destination': 'later' },
    data: wav(),
  })
  expect(added.ok(), await added.text()).toBe(true)
  await open(page, 'Biblioteca')
  await page.getByRole('button', { name: 'Seleccionar tracks' }).click({ timeout: 300_000 })
  await virtualRow(page, DOS).locator('input[type="checkbox"]').check({ timeout: 300_000 })
  await page.getByRole('button', { name: /^Enviar a Rekordbox 1$/ }).click()
  await expect(page.getByText('Vista previa - nada se escribió todavía:')).toBeVisible({ timeout: 120_000 })
  expect(entry(DOS)?.discover_classification?.rekordbox_status, 'the preview sends nothing').toBe('imported')
  await expect(page.getByText(/sin playlist/).first()).toBeVisible()
  await page.getByRole('button', { name: 'Confirmar y aplicar' }).click()
  await expect(page.getByText(/^Enviado\./)).toBeVisible({ timeout: 300_000 })
  expect(entry(DOS)?.discover_classification?.rekordbox_status).toBe('sent_pending_analysis')
  const contentId = entry(DOS)?.rekordbox.content_id as string
  expect(contentId).toBeTruthy()
  expect((await playlistView(page)).tree.filter((n) => n.contentIds.includes(contentId)), '«Decidir después» adds it to no playlist').toEqual([])
  // and it is listed under «Sin playlist»
  await page.reload({ waitUntil: 'domcontentloaded' })
  await nav(page, 'Biblioteca').click()
  await page.locator('[data-playlist-rail] button', { hasText: 'Sin playlist' }).click({ timeout: 300_000 })
  await expect(virtualRow(page, DOS)).toBeVisible({ timeout: 300_000 })
})

const addOwnFile = async (page: Page, name: string, title: string): Promise<void> => {
  const added = await page.request.post(`${BASE}/api/library/add-local-files`, {
    headers: { 'X-PHA-Filename': name, 'X-PHA-Title': encodeURIComponent(title), 'X-PHA-Artist': 'PHA', 'X-PHA-Rating': '3', 'X-PHA-Color': 'blue', 'Content-Type': 'application/octet-stream', 'X-PHA-Destination': 'later' },
    data: wav(),
  })
  expect(added.ok(), await added.text()).toBe(true)
}

const sacarDialog = (page: Page) => page.getByRole('dialog', { name: 'Sacar track' })
const confirmDialog = async (page: Page): Promise<void> => {
  const dialog = sacarDialog(page)
  const button = dialog.getByRole('button', { name: 'Sacar', exact: true })
  await expect(button, 'needs the checkbox').toBeDisabled({ timeout: 300_000 })
  await dialog.getByText('Entiendo lo que va a pasar').click()
  await button.click()
  await expect(dialog).toBeHidden({ timeout: 300_000 })
}

test('Biblioteca: «Sacar track» of a track in Rekordbox leaves its file where Rekordbox has it', async ({ page }) => {
  const file = ownFile(UNO)
  await open(page, 'Biblioteca')
  await virtualRow(page, UNO).getByTitle('Sacar track').click({ timeout: 300_000 })
  await expect(sacarDialog(page).getByText('de Rekordbox borralo a mano')).toBeVisible({ timeout: 300_000 })
  await confirmDialog(page)
  expect(entry(UNO), 'gone from the registry').toBeUndefined()
  expect(existsSync(file), 'the file Rekordbox points at stays').toBe(true)
  await expect(virtualRow(page, UNO)).toHaveCount(0)
})

test('Biblioteca: «Sacar» (selection) of a track that is not in Rekordbox moves its file to Eliminados', async ({ page }) => {
  await addOwnFile(page, 'tres.wav', TRES)
  const file = ownFile(TRES)
  expect(entry(TRES)?.rekordbox.content_id, 'not sent').toBeFalsy()
  await open(page, 'Biblioteca')
  await page.getByRole('button', { name: 'Seleccionar tracks' }).click({ timeout: 300_000 })
  await virtualRow(page, TRES).locator('input[type="checkbox"]').check({ timeout: 300_000 })
  await page.getByRole('button', { name: /^Sacar 1$/ }).click()
  await confirmDialog(page)
  expect(entry(TRES), 'gone from the registry').toBeUndefined()
  expect(existsSync(file), 'gone from the library').toBe(false)
  expect(existsSync(join(LIBRARY, 'Eliminados', file.slice(LIBRARY.length + 1))), 'kept in Eliminados').toBe(true)
})

test('Biblioteca: «Agregar archivos» cancelled, a row of an unanalyzed import selected by click, «Enviar a Rekordbox» cancelled and then closed', async ({ page }) => {
  await addOwnFile(page, 'cuatro.wav', CUATRO)
  await open(page, 'Biblioteca')
  // «Agregar archivos» → the form → «Cancelar» leaves nothing behind
  await page.locator('input[type="file"]').setInputFiles({ name: 'cancelado.wav', mimeType: 'audio/wav', buffer: wav() })
  await expect(page.getByText('Agregar archivo 1 de 1: cancelado.wav')).toBeVisible({ timeout: 120_000 })
  await page.getByRole('button', { name: 'Cancelar', exact: true }).click()
  await expect(page.getByText('Agregar archivo 1 de 1')).toHaveCount(0)

  // the imported track waits unanalyzed: in selection mode a click on its row selects it, the checkbox cell does not select it twice
  await page.getByRole('button', { name: 'Seleccionar tracks' }).click({ timeout: 300_000 })
  const row = virtualRow(page, CUATRO)
  await expect(row).toBeVisible({ timeout: 300_000 })
  await row.locator('td').nth(1).click()
  await expect(page.getByText('1 seleccionados')).toBeVisible()
  await row.locator('td').nth(1).click()
  await expect(page.getByText('0 seleccionados')).toBeVisible()
  await row.locator('td').first().click({ position: { x: 1, y: 1 } }) // beside the box, in its own cell: nothing happens
  await expect(page.getByText('0 seleccionados')).toBeVisible()
  await row.locator('input[type="checkbox"]').check()
  await expect(page.getByText('1 seleccionados')).toBeVisible()

  // the preview, cancelled: nothing was sent
  await page.getByRole('button', { name: /^Enviar a Rekordbox 1$/ }).click()
  await expect(page.getByText('Vista previa - nada se escribió todavía:')).toBeVisible({ timeout: 120_000 })
  await page.getByRole('button', { name: 'Cancelar', exact: true }).click()
  await expect(page.getByText('Vista previa - nada se escribió todavía:')).toHaveCount(0)
  expect(entry(CUATRO)?.discover_classification?.rekordbox_status, 'cancelled: not sent').toBe('imported')

  // and sent, then the report is closed
  await page.getByRole('button', { name: /^Enviar a Rekordbox 1$/ }).click()
  await page.getByRole('button', { name: 'Confirmar y aplicar' }).click({ timeout: 120_000 })
  await expect(page.getByText(/^Enviado\./)).toBeVisible({ timeout: 300_000 })
  await page.getByRole('main').getByRole('button', { name: 'Cerrar', exact: true }).click() // the report's, not the bar's
  await expect(page.getByText(/^Enviado\./)).toHaveCount(0)
  expect(entry(CUATRO)?.discover_classification?.rekordbox_status).toBe('sent_pending_analysis')
})

async function openSelection(page: Page, zone: 'avisos' | 'escribir' | 'revisar'): Promise<void> {
  await open(page, 'Preparar')
  await page.locator(`[data-zone="${zone}"]`).click()
  await expect(page.locator(`[data-review-view="${zone}"]`)).toBeVisible({ timeout: 300_000 })
  await expect(page.locator('[data-track-row]').first()).toBeVisible({ timeout: 300_000 })
}

/** The sandbox's data points at REAL audio: nothing that deletes or moves it may reach the server. */
async function catchRemovals(page: Page): Promise<Array<{ url: string; body: unknown }>> {
  const sent: Array<{ url: string; body: unknown }> = []
  await page.route(/\/(delete-batch|forget-batch)$|\/api\/tracks\/[^/]+\/remove$/, async (route) => {
    const r = route.request()
    sent.push({ url: r.url(), body: r.postDataJSON() as unknown })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, tracks: [] }) })
  })
  return sent
}

test('Avisos: «Sacar» on a track that is not in Rekordbox forgets it and never asks for a Rekordbox delete', async ({ page }) => {
  const sent = await catchRemovals(page)
  await open(page, 'Preparar')
  await expect(page.locator('[data-zone="avisos"] [data-zone-count]')).not.toHaveText('…', { timeout: 300_000 })
  test.skip(Number((await page.locator('[data-zone="avisos"] [data-zone-count]').innerText()).trim()) === 0, 'no aviso in this data')
  await openSelection(page, 'avisos')
  const row = page.locator('[data-track-row]').filter({ has: page.getByRole('button', { name: 'Sacar' }) }).first()
  test.skip((await row.count()) === 0, 'no track without import in this data')
  await row.getByRole('button', { name: 'Sacar' }).click()
  await expect(sacarDialog(page).getByText('No está en Rekordbox')).toBeVisible({ timeout: 300_000 })
  await expect(sacarDialog(page).getByText('¿También sacarlo de Rekordbox?')).toHaveCount(0)
  await confirmDialog(page)
  expect(sent.some((s) => /forget-batch/.test(s.url))).toBe(true)
  expect(sent.some((s) => /delete-batch/.test(s.url))).toBe(false)
  expect((sent[0]!.body as { confirmStillInRekordbox?: boolean }).confirmStillInRekordbox).toBeUndefined()
})

test('«Sacar seleccionados»: by default nothing leaves Rekordbox; deleting two there needs the typed phrase', async ({ page }) => {
  const sent = await catchRemovals(page)
  await openSelection(page, 'escribir')
  const select = async (): Promise<void> => {
    await page.getByRole('button', { name: 'Seleccionar', exact: true }).click()
    await page.locator('[data-track-row]').nth(0).click()
    await page.locator('[data-track-row]').nth(1).click()
    await page.getByRole('button', { name: /^Sacar seleccionados \(2\)$/ }).click()
  }
  const dialog = page.getByRole('dialog', { name: 'Sacar track' })
  const button = dialog.getByRole('button', { name: 'Sacar', exact: true })

  await select()
  await expect(dialog.getByText('¿También sacarlo de Rekordbox?')).toBeVisible({ timeout: 300_000 })
  await expect(dialog.getByRole('radio', { name: 'No, solo de PHA' })).toBeChecked()
  await confirmDialog(page)
  expect(sent).toHaveLength(1)
  expect(sent[0]!.url).toMatch(/forget-batch$/)
  expect(sent[0]!.body).toMatchObject({ confirmStillInRekordbox: true })

  sent.length = 0
  await openSelection(page, 'escribir') // the faked answer dropped nothing from the server's list
  await select()
  await dialog.getByRole('radio', { name: 'Sí, también de Rekordbox' }).check({ timeout: 300_000 })
  await dialog.getByText('Entiendo lo que va a pasar').click()
  await expect(button, 'the checkbox alone is not enough').toBeDisabled()
  await dialog.getByPlaceholder('BORRAR 2').fill('BORRAR 2')
  await button.click()
  await expect.poll(() => sent.length).toBeGreaterThan(0)
  expect(sent[0]!.url).toMatch(/delete-batch$/)
  expect((sent[0]!.body as { keys: string[] }).keys).toHaveLength(2)
})
