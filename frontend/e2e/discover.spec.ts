// «Descubrir», every control clicked for real in the sandbox (:5199). Bandcamp is never reached: the browser's own requests
// to the app's /api/bandcamp-proxy/* and /api/discover/* routes that would go out to the network are answered here with
// fixtures (page.route), and everything that points at bandcamp.com / bcbits.com is answered with an empty page. The two
// «Parar» tests use the sandbox server's fake Bandcamp (tools/mock-net.cjs) and count what still reaches it.
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { type BrowserContext, type Locator, type Page, type Route } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)
const SANDBOX = process.env.PHA_SANDBOX_DIR ?? ''

const json = (route: Route, body: unknown, status = 200, headers: Record<string, string> = {}): Promise<void> => route.fulfill({ status, headers, contentType: 'application/json', body: JSON.stringify(body) })
const RUN = String(Date.now()).slice(-6)

function wav(seconds: number): Buffer {
  const rate = 8000
  const data = Buffer.alloc(rate * seconds)
  data.fill(128)
  const head = Buffer.alloc(44)
  head.write('RIFF', 0); head.writeUInt32LE(36 + data.length, 4); head.write('WAVEfmt ', 8); head.writeUInt32LE(16, 16)
  head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22); head.writeUInt32LE(rate, 24); head.writeUInt32LE(rate, 28)
  head.writeUInt16LE(1, 32); head.writeUInt16LE(8, 34); head.write('data', 36); head.writeUInt32LE(data.length, 40)
  return Buffer.concat([head, data])
}

/** 20 recommendations: three prices, the first one with an in-app stream. */
const recommendations = Array.from({ length: 20 }, (_, i) => ({
  id: `https://fixture${i}.bandcamp.com/album/disco-${RUN}-${i}`,
  title: `Disco ${RUN} ${i}`,
  artist: `Artista ${i}`,
  sourceUrl: `https://fixture${i}.bandcamp.com/album/disco-${RUN}-${i}`,
  tags: ['progressive house', 'electronic'],
  pricing: i % 3 === 0 ? { status: 'FREE_NYP', minimumPrice: 0, currency: 'USD' } : i % 3 === 1 ? { status: 'MINIMUM_PRICE', minimumPrice: 5, currency: 'USD' } : { status: 'FIXED_PRICE', minimumPrice: 8, setPrice: 8, currency: 'USD' },
  discoveredBy: ['fixture'],
  ...(i === 0 ? { streamPath: `/api/discover/stream-audio?url=fixture&track=1`, waveformPath: `/api/discover/preview-waveform?url=fixture&track=1` } : {}),
}))

/** One release page: a title, a price, tags and three tracks, two of them with a public stream. */
const tralbum = (url: string): unknown => ({
  tralbum: {
    current: { title: url.includes('busq') ? undefined : `Lanzamiento ${RUN}`, minimum_price: 0, set_price: 0, is_set_price: false, download_pref: 2, currency: 'USD' },
    FREE: 2, artist: 'Artista Fixture', art_id: 1, id: 77, item_type: 'album',
    trackinfo: [
      { id: 1, track_num: 1, title: `Track uno ${RUN}`, artist: null, file: { 'mp3-128': 'x' } },
      { id: 2, track_num: 2, title: `Track dos ${RUN}`, artist: 'Invitado', file: { 'mp3-128': 'x' } },
      { id: 3, track_num: 3, title: `Track tres ${RUN}`, artist: null, file: null },
    ],
  },
  tags: ['progressive house', 'melodic house and techno'],
})

interface Seen { imports: number; downloads: number; recommendationCalls: number; releasePages: number; popups: string[] }

async function mockNetwork(page: Page, context: BrowserContext, opts: { abortStream2?: boolean } = {}): Promise<Seen> {
  const seen: Seen = { imports: 0, downloads: 0, recommendationCalls: 0, releasePages: 0, popups: [] }
  // nothing that points outside this machine is ever loaded
  await context.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)[^/]*(bandcamp\.com|bcbits\.com)\//, (r) => r.fulfill({ status: 200, contentType: 'text/html', body: '<html><body>fixture</body></html>' }))
  await page.route('**/api/discover/recommendations', (r) => { seen.recommendationCalls++; return json(r, { recommendations }) })
  await page.route('**/api/discover/stream-audio**', async (r) => {
    if (opts.abortStream2 && r.request().url().includes('track=2')) return r.abort()
    // like the real proxy: byte ranges, so the player can seek
    const body = wav(20)
    const m = /bytes=(\d+)-(\d*)/.exec(r.request().headers()['range'] ?? '')
    if (!m) return r.fulfill({ status: 200, headers: { 'accept-ranges': 'bytes', 'content-type': 'audio/wav' }, body })
    const from = Number(m[1]); const to = m[2] ? Number(m[2]) : body.length - 1
    return r.fulfill({ status: 206, headers: { 'accept-ranges': 'bytes', 'content-type': 'audio/wav', 'content-range': `bytes ${from}-${to}/${body.length}` }, body: body.subarray(from, to + 1) })
  })
  await page.route('**/api/discover/preview-waveform**', (r) => json(r, { error: 'none' }, 404))
  await page.route('**/api/bandcamp-proxy/discover?**', (r) => json(r, { items: Array.from({ length: 6 }, (_, i) => ({
    id: 100 + i, type: 'a', primary_text: `Busqueda ${RUN} ${i}`, secondary_text: `Artista B${i}`, art_id: 5, genre_text: 'electronic', location_text: 'Buenos Aires',
    url_hints: { subdomain: `busq${i}`, slug: `busqueda-${i}`, item_type: 'a' },
  })) }))
  await page.route('**/api/bandcamp-proxy/discography?**', (r) => json(r, { releaseUrls: [] }))
  await page.route('**/api/bandcamp-proxy/tralbum?**', (r) => { seen.releasePages++; return json(r, tralbum(decodeURIComponent(new URL(r.request().url()).searchParams.get('url') ?? ''))) })
  await page.route('**/api/bandcamp-proxy/subsonic/ping', (r) => json(r, { ok: true }))
  await page.route('**/api/bandcamp-proxy/subsonic/status', (r) => json(r, { configured: true }))
  await page.route('**/api/bandcamp-proxy/subsonic/match?**', (r) => {
    const artist = new URL(r.request().url()).searchParams.get('artist') ?? ''
    return json(r, artist === 'Artista 0' ? { status: 'YES', matchedAlbumId: 'alb1' } : { status: 'NO' })
  })
  await page.route('**/api/bandcamp-proxy/subsonic/album-songs?**', (r) => json(r, { songs: [{ id: 's1', title: 'Disco', artist: 'Artista 0', album: 'x', suffix: 'flac', size: 10 }] }))
  await page.route('**/api/bandcamp-proxy/subsonic/download', (r) => { seen.downloads++; return json(r, { audioPath: 'C:\\fixture\\disco.flac' }) })
  await page.route('**/api/bandcamp-proxy/import', async (r) => {
    seen.imports++
    await new Promise((done) => setTimeout(done, 900)) // long enough to see the stage on the button
    return json(r, { files: [{ audioPath: 'C:\\fixture\\importado.wav' }] })
  })
  context.on('page', (p) => { seen.popups.push(p.url()); void p.close() })
  return seen
}

const row = (page: Page, title: string): Locator => page.locator('[data-release]', { has: page.locator(`[data-title]:text-is("${title}")`) })
const open = async (page: Page): Promise<void> => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await page.locator('nav button', { hasText: 'Descubrir' }).first().click()
}
const field = (page: Page): Locator => page.getByRole('textbox', { name: /Buscá un género/ })
const look = async (page: Page, text: string): Promise<void> => { await field(page).fill(text); await field(page).press('Enter') }
const menu = async (page: Page, item: RegExp): Promise<void> => {
  await page.getByRole('button', { name: 'Más opciones' }).click()
  await page.getByRole('menuitem', { name: item }).click()
}
const want = async (page: Page, title: string): Promise<Locator> => {
  const r = row(page, title)
  await expect(r).toBeVisible({ timeout: 60_000 })
  await r.getByRole('button', { name: 'Lo quiero' }).click()
  return r
}
const classify = async (r: Locator): Promise<void> => {
  await r.getByRole('button', { name: '4 estrellas' }).click()
  await r.getByRole('button', { name: 'Violeta' }).click()
  await r.getByRole('combobox', { name: 'Playlist de destino' }).selectOption('later')
}
const file = { name: 'tema.wav', mimeType: 'audio/wav', buffer: wav(1) }

test('Descubrir · «Para vos»: rows, pages, free filter, «Lo quiero», import, «Marcar secciones», Bandcamp, the cross', async ({ page, context }) => {
  const seen = await mockNetwork(page, context)
  await open(page)
  const first = `Disco ${RUN} 0`
  await expect(row(page, first)).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('[data-heading]')).toHaveText('Para vos')
  await expect(page.getByText(/^De hoy a las \d\d:\d\d$/)).toBeVisible()
  await expect(page.getByText('Página 1 / 2 (20 resultados)')).toBeVisible()
  await expect(row(page, `Disco ${RUN} 2`)).toContainText('USD 8')
  await expect(row(page, `Disco ${RUN} 1`)).toContainText('Desde USD 5')

  await page.getByRole('button', { name: 'Siguiente', exact: true }).click()
  await expect(page.getByText('Página 2 / 2 (20 resultados)')).toBeVisible()
  await expect(row(page, first)).toHaveCount(0)
  await page.getByRole('button', { name: 'Anterior', exact: true }).click()

  const calls = seen.recommendationCalls
  await page.getByRole('checkbox', { name: 'Solo gratis o a voluntad' }).check()
  await expect(page.locator('[data-release]'), 'only the seven free ones are left').toHaveCount(7)
  await page.getByRole('checkbox', { name: 'Solo gratis o a voluntad' }).uncheck()
  expect(seen.recommendationCalls, 'the filter does not ask the network again').toBe(calls)

  // «Lo quiero»: the button is off and says what is missing
  const r0 = await want(page, first)
  const choose = r0.locator('[data-import]')
  await expect(choose).toBeDisabled()
  await expect(r0.locator('[data-missing]')).toHaveText('Falta: estrellas, color, playlist')
  await r0.getByRole('button', { name: '4 estrellas' }).click()
  await expect(r0.locator('[data-missing]')).toHaveText('Falta: color, playlist')
  const violet = r0.getByRole('button', { name: 'Violeta' })
  await violet.click()
  await expect(violet).toHaveAttribute('aria-pressed', 'true')
  await violet.click()
  await expect(violet, 'the same colour again takes it off').toHaveAttribute('aria-pressed', 'false')
  await violet.click()
  await r0.getByPlaceholder('Opcional').fill('para el set')
  const picker = r0.getByRole('combobox', { name: 'Playlist de destino' })
  await picker.selectOption('new')
  await r0.getByRole('textbox', { name: 'Nombre de la playlist nueva' }).fill(`PHA fixture ${RUN}`)
  await picker.selectOption('later')
  await expect(choose).toBeEnabled()
  await r0.locator('input[type="file"]').setInputFiles(file)
  await expect(choose, 'the real stage, on the button').toHaveText(/Copiando el archivo · \d+%|Guardando en la biblioteca/)
  await expect(r0.getByText('Importado', { exact: true })).toBeVisible()
  await expect(page.getByText(/^Importado:/), 'no notice at the top').toHaveCount(0)
  expect(seen.imports).toBe(1)

  // what was done is still there after leaving the screen
  await page.locator('nav button', { hasText: 'Biblioteca' }).first().click()
  await page.locator('nav button', { hasText: 'Descubrir' }).first().click()
  await expect(row(page, first).getByText('Importado', { exact: true })).toBeVisible()

  // «Abrir en Bandcamp» opens the release page in another tab and says so (second row: minimum price)
  const second = `Disco ${RUN} 1`
  const r1 = await want(page, second)
  await r1.getByRole('button', { name: 'Abrir en Bandcamp' }).click()
  await expect(r1.getByRole('button', { name: /Abierto en Bandcamp/ })).toBeVisible()
  await expect.poll(() => seen.popups.length).toBe(1)

  // the cross: the row leaves, «Deshacer» puts it back where it was
  await r1.getByRole('button', { name: 'No me interesa' }).click()
  await expect(row(page, second)).toHaveCount(0)
  await expect(page.locator('[data-undo]')).toContainText(`Sacaste «${second}»`)
  await page.locator('[data-undo]').getByRole('button', { name: 'Deshacer' }).click()
  await expect(row(page, second)).toBeVisible()
  await expect(page.locator('[data-release]').nth(1)).toContainText(second)

  // the discarded ones, from «⋯»
  await row(page, second).getByRole('button', { name: 'No me interesa' }).click()
  await menu(page, /^Descartados \([1-9]\d*\)$/)
  const mine = page.locator('[data-discarded]', { hasText: second })
  await expect(mine).toBeVisible()
  await mine.getByRole('button', { name: 'Deshacer' }).click()
  await expect(mine).toHaveCount(0)
  await page.getByRole('dialog', { name: 'Descartados' }).getByRole('button', { name: 'Cerrar' }).click()
  await expect(row(page, second)).toBeVisible()

  await menu(page, /Actualizar «Para vos»/)
  await expect.poll(() => seen.recommendationCalls).toBeGreaterThan(calls)

  // «Marcar secciones» goes to Preparar
  await row(page, first).getByRole('button', { name: 'Marcar secciones' }).click()
  await expect(page.getByRole('heading', { name: 'Preparar', level: 1 })).toBeVisible({ timeout: 60_000 }) // the fixture file is not listed: Preparar itself
})

test('Descubrir · listening: the in-app player (play, pause, seek, speed)', async ({ page, context }) => {
  await mockNetwork(page, context)
  await page.route('**/api/discover/recommendations', (r) => json(r, { recommendations: recommendations.slice(0, 3) }))
  await open(page)
  const r0 = row(page, `Disco ${RUN} 0`)
  await expect(r0).toBeVisible({ timeout: 60_000 })
  await expect(row(page, `Disco ${RUN} 1`).getByRole('button', { name: 'Sin audio para escuchar' })).toBeDisabled()
  await r0.getByRole('button', { name: `Escuchar Disco ${RUN} 0` }).click()
  await expect(r0.getByRole('button', { name: `Pausar Disco ${RUN} 0` })).toBeVisible({ timeout: 30_000 })
  const slider = r0.locator('input[type="range"]')
  await expect(slider).toBeEnabled({ timeout: 30_000 })
  await slider.fill('500')
  await expect.poll(async () => Number(await slider.inputValue()), 'seeking moves the position').toBeGreaterThan(300)
  const speed = r0.getByRole('button', { name: /^Velocidad/ })
  const rate0 = await speed.getAttribute('data-playback-rate')
  await speed.click()
  expect(await speed.getAttribute('data-playback-rate'), 'the speed changes').not.toBe(rate0)
  await speed.click(); await speed.click()
  await r0.getByRole('button', { name: `Pausar Disco ${RUN} 0` }).click()
  await expect(r0.getByRole('button', { name: `Escuchar Disco ${RUN} 0` })).toBeVisible()
  await expect(slider, 'the bar stays while paused').toBeVisible()
  await r0.getByRole('button', { name: `Escuchar Disco ${RUN} 0` }).click()
  await expect(r0.getByRole('button', { name: `Pausar Disco ${RUN} 0` })).toBeVisible()
  const field = page.getByRole('textbox', { name: /Buscá un género/ })
  await field.fill('rock'); await field.press('Enter')
  await expect(r0).toHaveCount(0)
  await page.getByRole('button', { name: 'Volver a «Para vos»' }).click()
  await expect(r0.getByRole('button', { name: `Escuchar Disco ${RUN} 0` }), 'a row that comes back is not playing').toBeVisible()
  await expect(r0.locator('input[type="range"]')).toBeHidden()
})

test('Descubrir · one field: words, a genre, the official player, the ones already owned and downloading one', async ({ page, context }) => {
  const seen = await mockNetwork(page, context)
  await open(page)
  await expect(row(page, `Disco ${RUN} 0`)).toBeVisible({ timeout: 60_000 })
  await look(page, 'nada-que-coincida')
  await expect(page.getByText('No encontré nada con eso.')).toBeVisible({ timeout: 60_000 })
  await look(page, `busqueda ${RUN}`.slice(0, 8))
  await expect(row(page, `Busqueda ${RUN} 0`)).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('6 encontrados')).toBeVisible()
  await expect(page.locator('[data-progress]')).toHaveCount(0)
  const asked = page.waitForRequest((q) => q.url().includes('/api/bandcamp-proxy/discover?') && q.url().includes('g=rock'))
  await look(page, 'rock')
  await asked

  const searched = row(page, `Busqueda ${RUN} 0`)
  await searched.getByRole('button', { name: `Escuchar Busqueda ${RUN} 0` }).click()
  await expect(page.locator('iframe[title^="Reproductor de Bandcamp"]')).toHaveCount(1)
  await searched.getByRole('button', { name: `Pausar Busqueda ${RUN} 0` }).click()
  await expect(page.locator('iframe[title^="Reproductor de Bandcamp"]')).toHaveCount(0)

  await page.getByRole('button', { name: 'Volver a «Para vos»' }).click()
  await expect(row(page, `Disco ${RUN} 0`)).toBeVisible()
  await menu(page, /Marcar los que ya tengo/)
  await expect(page.locator('[data-collection]')).toHaveText('Marqué los que ya están en tu colección.', { timeout: 60_000 })
  const first = await want(page, `Disco ${RUN} 0`)
  await expect(first).toContainText('Ya lo tenés')
  await first.getByRole('button', { name: 'Descargar de tu colección' }).click()
  await expect(first.getByText('Descargado', { exact: true })).toBeVisible({ timeout: 60_000 })
  expect(seen.downloads).toBe(1)
})

test('Descubrir · links: a release track by track, a link that is no good, and a stream that fails', async ({ page, context }) => {
  await mockNetwork(page, context, { abortStream2: true })
  await open(page)
  await expect(row(page, `Disco ${RUN} 0`)).toBeVisible({ timeout: 60_000 })
  await look(page, 'https://nada.example.com/x')
  await expect(page.locator('[data-link-error]')).toContainText('No es un link de álbum, EP o track de Bandcamp')
  await expect(row(page, `Disco ${RUN} 0`), 'what was there stays').toBeVisible()
  await field(page).fill('fixture.bandcamp.com/album/lanzamiento')
  await expect(page.locator('[data-link-error]'), 'typing clears the warning').toHaveCount(0)
  await field(page).press('Enter')
  await expect(row(page, `Track uno ${RUN}`)).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('[data-heading]')).toHaveText(`Lanzamiento ${RUN} · Artista Fixture`)
  await expect(page.getByText('3 tracks', { exact: true })).toBeVisible()
  await expect(row(page, `Track tres ${RUN}`).getByRole('button', { name: 'Sin audio para escuchar' })).toBeDisabled()
  const second = row(page, `Track dos ${RUN}`)
  await second.getByRole('button', { name: `Escuchar Track dos ${RUN}` }).click()
  await expect(second.getByText('El audio no está disponible ahora.')).toBeVisible({ timeout: 30_000 })
  await second.getByRole('button', { name: 'Reintentar' }).click()
})

test('Descubrir · Bandcamp asks for a pause on the first page and in the middle, and there is no internet', async ({ page, context }) => {
  await mockNetwork(page, context)
  await open(page)
  await expect(row(page, `Disco ${RUN} 0`)).toBeVisible({ timeout: 60_000 })
  const refuse = (r: Route): Promise<void> => json(r, { error: 'bandcamp_rate_limited' }, 429, { 'retry-after': '3' })

  // on the first page: nothing found, a countdown, then «Seguir»
  await page.route('**/api/bandcamp-proxy/discover?**', refuse)
  await look(page, 'primera')
  const pause = page.locator('[data-pause]')
  await expect(pause).toContainText('Bandcamp pidió una pausa', { timeout: 60_000 })
  await expect(pause).toContainText('No llegué a encontrar nada antes.')
  await expect(pause.getByRole('button', { name: /^Seguir en 0:0\d$/ })).toBeDisabled()
  await expect(pause.getByRole('button', { name: 'Seguir', exact: true })).toBeEnabled({ timeout: 10_000 })
  await page.unroute('**/api/bandcamp-proxy/discover?**', refuse)

  // in the middle: what was found stays, and «Seguir» adds the rest
  let refusing = true
  await page.route('**/api/bandcamp-proxy/tralbum?**', (r) => (refusing && /busq[3-5]/.test(decodeURIComponent(r.request().url())) ? refuse(r) : r.fallback()))
  await look(page, 'busqueda')
  await expect(pause).toContainText('Encontré 3 antes.', { timeout: 60_000 })
  await expect(page.locator('[data-release]')).toHaveCount(3)
  refusing = false
  await pause.getByRole('button', { name: 'Seguir', exact: true }).click({ timeout: 10_000 })
  await expect(page.locator('[data-release]')).toHaveCount(6, { timeout: 60_000 })
  await expect(pause).toHaveCount(0)

  // no internet: said in words, the technical detail apart, and it can be tried again
  await page.route('**/api/bandcamp-proxy/**', (r) => r.abort('internetdisconnected'))
  await look(page, 'sin red')
  const error = page.getByRole('alert')
  await expect(error).toContainText('No pude conectar con Bandcamp', { timeout: 60_000 })
  await expect(error.getByRole('button', { name: 'Probar otra vez' })).toBeVisible()
  await expect(error.getByRole('button', { name: 'Copiar detalle' })).toBeVisible()
  await expect(page.locator('[data-release]'), 'what was on screen is not erased').toHaveCount(6)
  await expect(page.getByText(/^0 encontrados$|No encontré nada/)).toHaveCount(0)
})

/** Requests the sandbox server has sent towards Bandcamp (all of them faked). */
const reached = (): number => (existsSync(join(SANDBOX, 'blocked_network.log')) ? readFileSync(join(SANDBOX, 'blocked_network.log'), 'utf8').split('\n').filter((l) => l.includes('bandcamp.com')).length : 0)

test.describe('«Parar» against the slow fake Bandcamp', () => {
  test.beforeAll(() => { expect(SANDBOX, 'PHA_SANDBOX_DIR').not.toBe('') })
  test.afterEach(() => rmSync(join(SANDBOX, 'mock_net.json'), { force: true }))

  for (const where of ['search', 'para'] as const) {
    test(`Descubrir · «Parar» (${where}) stops asking and keeps what there was`, async ({ page, context }) => {
      await context.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (r) => r.abort())
      if (where === 'search') await page.route('**/api/discover/recommendations', (r) => json(r, { recommendations: recommendations.slice(0, 3) }))
      writeFileSync(join(SANDBOX, 'mock_net.json'), JSON.stringify({ delayMs: 700, releases: 24, run: `${where}-${RUN}` }))
      await open(page)
      if (where === 'search') {
        await expect(row(page, `Disco ${RUN} 0`)).toBeVisible({ timeout: 60_000 })
        await look(page, 'rock') // a genre «Para vos» does not ask for: the server has nothing of it kept
      }
      const progress = page.locator('[data-progress]')
      await expect(progress.locator('[data-count]')).toBeVisible({ timeout: 60_000 })
      await expect(progress).toContainText('Mirando cada lanzamiento', { timeout: 90_000 })
      await expect.poll(async () => Number((await progress.locator('[data-count]').innerText()).split(' ')[0]), { timeout: 90_000 }).toBeGreaterThan(3)
      const shownBefore = await page.locator('[data-release]').count()
      await progress.getByRole('button', { name: 'Parar' }).click()
      await expect(progress).toHaveCount(0, { timeout: 30_000 })
      await page.waitForTimeout(2_000) // what had already left gets its answer
      const after = reached()
      await page.waitForTimeout(3_000)
      expect(reached(), 'nothing more goes to Bandcamp').toBe(after)
      if (where === 'search') {
        expect(await page.locator('[data-release]').count(), 'what was found stays').toBeGreaterThanOrEqual(shownBefore)
        await expect(page.locator('[data-stopped]')).toContainText('Paraste la búsqueda')
      }
    })
  }
})

test('Aviso de una importación que falla (en la fila, y arriba si ya estás en otra pantalla) and the section error screen', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: BASE })
  await mockNetwork(page, context)
  await open(page)

  await page.route('**/api/bandcamp-proxy/import', (r) => json(r, { error: 'bad_wav', message: 'el archivo no es un wav válido' }, 400))
  const r3 = await want(page, `Disco ${RUN} 3`)
  await classify(r3)
  await r3.locator('input[type="file"]').setInputFiles(file)
  await expect(r3.getByRole('alert')).toContainText('el archivo no es un wav válido')
  await expect(r3.getByRole('alert')).toContainText('El track sigue acá con lo que elegiste.')
  await expect(page.getByText('No se pudo importar:'), 'on Discover there is no notice at the top').toHaveCount(0)

  // the same failure after leaving: a notice at the top, closed with its X
  await page.route('**/api/bandcamp-proxy/import', async (r) => { await new Promise((d) => setTimeout(d, 1500)); return json(r, { message: 'el archivo no es un wav válido' }, 400) })
  await r3.locator('input[type="file"]').setInputFiles(file)
  await page.locator('nav button', { hasText: 'Biblioteca' }).first().click()
  await expect(page.getByText(/^No se pudo importar:/)).toBeVisible({ timeout: 30_000 })
  await page.getByTitle('Cerrar', { exact: true }).click()
  await expect(page.getByText(/^No se pudo importar:/)).toHaveCount(0)

  // a render crash inside a section shows its own screen; the rest of the app keeps working
  await page.locator('nav button', { hasText: 'Descubrir' }).first().click()
  await expect(row(page, `Disco ${RUN} 0`)).toBeVisible({ timeout: 60_000 })
  await page.evaluate(() => {
    const el = document.querySelector('[data-results]') as HTMLElement
    const key = Object.keys(el).find((k) => k.startsWith('__reactFiber$')) as string
    let fiber = (el as unknown as Record<string, any>)[key] // eslint-disable-line @typescript-eslint/no-explicit-any
    while (fiber) {
      for (let hook = fiber.memoizedState; hook && typeof hook === 'object'; hook = hook.next) {
        const v = hook.memoizedState
        if (v?.results?.[0]?.pricing && hook.queue?.dispatch) { hook.queue.dispatch({ ...v, results: [{ id: 'roto', title: 'x', artist: 'y', tags: [], sourceUrl: 'u' }] }); return }
      }
      fiber = fiber.return
    }
    throw new Error('the results state was not found')
  })
  await expect(page.getByTestId('section-error')).toBeVisible()
  await page.getByTestId('copy-error-detail').click()
  await expect(page.getByTestId('copy-error-detail')).toHaveText('Copiado ✓')
  const copied = JSON.parse(await page.evaluate(() => navigator.clipboard.readText())) as { section: string; error: { message: string } }
  expect(copied.error.message.length, 'the copied detail carries the error').toBeGreaterThan(0)
})
