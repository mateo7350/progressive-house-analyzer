// The buttons outside «Para revisar» that save or remove something, clicked for real in the sandbox (:5199).
// «Quitar de PHA» and «Eliminar» MOVE audio files, and the sandbox's copies of data/ point at the REAL audio: this file
// only removes the two files it creates inside the sandbox, and the Rekordbox delete is stopped in the browser.
import { test, expect, type Page } from '@playwright/test'
import { existsSync, readFileSync, rmSync } from 'node:fs'
import { join } from 'node:path'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)
const SANDBOX = 'C:\\phc\\gate'
const LIBRARY = join(SANDBOX, 'lib')
// titles of their own on every run: an earlier run's entries stay in the sandbox registry
const RUN = String(Date.now()).slice(-6)
const UNO = `Pantalla Uno ${RUN}`
const DOS = `Pantalla Dos ${RUN}`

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

test('Ajustes: the library folder and the Rekordbox playlist are saved', async ({ page }) => {
  await open(page, 'Ajustes')
  await page.getByPlaceholder('D:\\DJ Library', { exact: true }).fill(LIBRARY)
  await page.getByRole('button', { name: 'Guardar' }).first().click()
  await expect.poll(() => config().newOfficialLibraryPath).toBe(LIBRARY)
  const playlist = page.getByPlaceholder('p. ej. PHA Nuevos')
  await expect(playlist).toBeVisible({ timeout: 120_000 })
  await playlist.fill('PHA Prueba Pantalla')
  await page.getByRole('button', { name: 'Guardar' }).nth(1).click()
  await expect.poll(() => config().rekordboxTargetPlaylistName).toBe('PHA Prueba Pantalla')
})

test('Biblioteca: «Agregar archivos» copies the file, registers it and it reaches Rekordbox by the queue', async ({ page }) => {
  expect(config().newOfficialLibraryPath).toBe(LIBRARY)
  await open(page, 'Biblioteca')
  await page.locator('input[type="file"]').setInputFiles({ name: 'uno.wav', mimeType: 'audio/wav', buffer: wav() })
  await page.getByPlaceholder('Título', { exact: true }).fill(UNO)
  await page.getByPlaceholder('Artista', { exact: true }).fill('PHA')
  await page.getByRole('button', { name: '★' }).nth(3).click()
  await page.getByTitle('pink', { exact: true }).click()
  await page.getByRole('button', { name: 'Confirmar', exact: true }).click()
  await expect.poll(() => entry(UNO)?.discover_classification?.rekordbox_status, { timeout: 300_000 }).toBe('sent_pending_analysis')
  expect(existsSync(ownFile(UNO))).toBe(true)
  expect(entry(UNO)?.rekordbox.content_id).toBeTruthy()
  await expect(virtualRow(page, UNO)).toBeVisible({ timeout: 120_000 })
})

test('Biblioteca: «Enviar a Rekordbox» shows the preview first and then sends', async ({ page }) => {
  const added = await page.request.post(`${BASE}/api/library/add-local-files`, {
    headers: { 'X-PHA-Filename': 'dos.wav', 'X-PHA-Title': encodeURIComponent(DOS), 'X-PHA-Artist': 'PHA', 'X-PHA-Rating': '3', 'X-PHA-Color': 'blue', 'Content-Type': 'application/octet-stream' },
    data: wav(),
  })
  expect(added.ok(), await added.text()).toBe(true)
  await open(page, 'Biblioteca')
  await page.getByRole('button', { name: 'Seleccionar temas' }).click({ timeout: 300_000 })
  await virtualRow(page, DOS).locator('input[type="checkbox"]').check({ timeout: 300_000 })
  await page.getByRole('button', { name: /^Enviar a Rekordbox 1$/ }).click()
  await expect(page.getByText('Vista previa - nada se escribió todavía:')).toBeVisible({ timeout: 120_000 })
  expect(entry(DOS)?.discover_classification?.rekordbox_status, 'the preview sends nothing').toBe('imported')
  await page.getByRole('button', { name: 'Confirmar y aplicar' }).click()
  await expect(page.getByText(/^Enviado\./)).toBeVisible({ timeout: 300_000 })
  expect(entry(DOS)?.discover_classification?.rekordbox_status).toBe('sent_pending_analysis')
})

test('Biblioteca: «Quitar de PHA» (row and selection) asks first, then moves the file and forgets the track', async ({ page }) => {
  const paths: Record<string, string> = { [UNO]: ownFile(UNO), [DOS]: ownFile(DOS) }
  await open(page, 'Biblioteca')
  const confirm = async (title: string): Promise<void> => {
    await expect(page.getByText('Esto NO es reversible desde la app.')).toBeVisible({ timeout: 120_000 })
    const button = page.getByRole('button', { name: /^Quitar 1 de PHA$/ })
    await expect(button, 'needs the checkbox').toBeDisabled()
    await page.getByText('Entiendo que esto borra archivos').click()
    await button.click()
    await expect(page.getByText('quitado de PHA')).toBeVisible({ timeout: 300_000 })
    expect(entry(title), 'gone from the registry').toBeUndefined()
    expect(existsSync(paths[title]!), 'gone from the library').toBe(false)
    expect(existsSync(join(LIBRARY, 'Eliminados', paths[title]!.slice(LIBRARY.length + 1))), 'kept in Eliminados').toBe(true)
    await page.getByRole('main').getByRole('button', { name: 'Cerrar', exact: true }).click()
  }
  await virtualRow(page, UNO).getByTitle('Quitar de PHA').click({ timeout: 300_000 })
  await confirm(UNO)
  await page.getByRole('button', { name: 'Seleccionar temas' }).click()
  await virtualRow(page, DOS).locator('input[type="checkbox"]').check()
  await page.getByRole('button', { name: /^Quitar de PHA 1$/ }).click()
  await confirm(DOS)
})

async function openSelection(page: Page, zone: 'avisos' | 'escribir' | 'revisar'): Promise<void> {
  await open(page, 'Preparar')
  await page.locator(`[data-zone="${zone}"]`).click()
  await expect(page.locator(`[data-review-view="${zone}"]`)).toBeVisible({ timeout: 300_000 })
  await expect(page.locator('[data-track-row]').first()).toBeVisible({ timeout: 300_000 })
}

test('Avisos: «Olvidar» takes a track that is not in Rekordbox out of the list, for good', async ({ page }) => {
  await page.route('**/delete-batch', (route) => route.abort()) // forgetting never deletes
  await openSelection(page, 'avisos')
  const row = page.locator('[data-track-row]').filter({ has: page.getByRole('button', { name: 'Olvidar' }) }).first()
  test.skip((await row.count()) === 0, 'no track without import in this data')
  const name = (await row.innerText()).split('\n')[0]!.trim()
  await row.getByRole('button', { name: 'Olvidar' }).click()
  await page.getByText('Entiendo: esto solo saca').click({ timeout: 120_000 })
  const done = page.waitForResponse((r) => r.request().method() === 'POST' && /forget/.test(r.url()), { timeout: 300_000 })
  await page.getByRole('button', { name: 'Confirmar', exact: true }).click()
  expect((await done).ok()).toBe(true)
  await expect(page.locator('[data-track-row]', { hasText: name })).toHaveCount(0)
  await openSelection(page, 'avisos')
  await expect(page.locator('[data-track-row]', { hasText: name }), 'still gone after reloading').toHaveCount(0)
})

test('«Eliminar/olvidar seleccionados»: a track in Rekordbox needs the typed phrase, and the delete is asked for exactly it', async ({ page }) => {
  await openSelection(page, 'escribir')
  // nothing but previews may reach the server from here on: deleting would move a REAL audio file
  const sent: Array<{ url: string; body: unknown }> = []
  await page.route('**/*', async (route) => {
    const r = route.request()
    if (r.method() === 'GET' || /preview|question-list|review-list/.test(r.url())) return route.continue()
    sent.push({ url: r.url(), body: r.postDataJSON() as unknown })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, tracks: [] }) })
  })
  await page.getByRole('button', { name: 'Seleccionar', exact: true }).click()
  await page.locator('[data-track-row]').first().click()
  await page.getByRole('button', { name: /^Eliminar\/olvidar seleccionados \(1\)$/ }).click()
  const confirm = page.getByRole('button', { name: 'Confirmar', exact: true })
  await page.getByText('Entiendo que esto borra 1 track de Rekordbox').click({ timeout: 300_000 })
  await expect(confirm, 'the checkbox alone is not enough').toBeDisabled()
  const phrase = await page.locator('b', { hasText: /1/ }).last().innerText()
  await page.getByPlaceholder(phrase).fill(phrase)
  await confirm.click()
  await expect.poll(() => sent.length).toBeGreaterThan(0)
  expect(sent[0]!.url).toMatch(/delete/)
  expect((sent[0]!.body as { keys: string[] }).keys).toHaveLength(1)
})
