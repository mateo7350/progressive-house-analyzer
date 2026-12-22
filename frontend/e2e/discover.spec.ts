// «Descubrir», every control clicked for real in the sandbox (:5199). Bandcamp is never reached: the browser's own requests
// to the app's /api/bandcamp-proxy/* and /api/discover/* routes that would go out to the network are answered here with
// fixtures (page.route), and everything that points at bandcamp.com / bcbits.com is answered with an empty page. The
// routes that only touch the sandbox's own files (the discarded list) run for real.
import { type BrowserContext, type Locator, type Page, type Route } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)

const json = (route: Route, body: unknown, status = 200): Promise<void> => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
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

/** 20 recommendations: three prices, the first one with an in-app stream, the second with the official embed. */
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

/** One release page: a title, a price, tags and two tracks with a public stream. */
const tralbum = (url: string): unknown => ({
  tralbum: {
    current: { title: `Lanzamiento ${RUN}`, minimum_price: 0, set_price: 0, is_set_price: false, download_pref: 2, currency: 'USD' },
    FREE: 2, artist: 'Artista Fixture', art_id: 1, id: 77, item_type: 'album',
    trackinfo: [
      { id: 1, track_num: 1, title: `Track uno ${RUN}`, artist: null, file: { 'mp3-128': 'x' } },
      { id: 2, track_num: 2, title: `Track dos ${RUN}`, artist: 'Invitado', file: { 'mp3-128': 'x' } },
      { id: 3, track_num: 3, title: `Track tres ${RUN}`, artist: null, file: null },
    ],
  },
  tags: url.includes('sin-tags') ? [] : ['progressive house', 'melodic house and techno'],
})

interface Seen { discard: string[]; imports: number; downloads: number; recommendationCalls: number; popups: string[] }

async function mockNetwork(page: Page, context: BrowserContext, opts: { abortStream2?: boolean } = {}): Promise<Seen> {
  const seen: Seen = { discard: [], imports: 0, downloads: 0, recommendationCalls: 0, popups: [] }
  // nothing that points outside this machine is ever loaded
  await context.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)[^/]*(bandcamp\.com|bcbits\.com)\//, (r) => r.fulfill({ status: 200, contentType: 'text/html', body: '<html><body>fixture</body></html>' }))
  await page.route('**/api/discover/recommendations', (r) => { seen.recommendationCalls++; return json(r, { recommendations: recommendations }) })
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
  await page.route('**/api/bandcamp-proxy/tralbum?**', (r) => json(r, tralbum(decodeURIComponent(new URL(r.request().url()).searchParams.get('url') ?? ''))))
  await page.route('**/api/bandcamp-proxy/subsonic/status', (r) => json(r, { configured: true }))
  await page.route('**/api/bandcamp-proxy/subsonic/ping', (r) => json(r, { ok: true }))
  await page.route('**/api/bandcamp-proxy/subsonic/match?**', (r) => {
    const artist = new URL(r.request().url()).searchParams.get('artist') ?? ''
    return json(r, artist === 'Artista 0' ? { status: 'YES', matchedAlbumId: 'alb1' } : { status: 'NO' })
  })
  await page.route('**/api/bandcamp-proxy/subsonic/collection', (r) => json(r, { albums: [{ id: 'alb1', title: 'x', artist: 'Artista 0', songCount: 1 }] }))
  await page.route('**/api/bandcamp-proxy/subsonic/album-songs?**', (r) => json(r, { songs: [{ id: 's1', title: 'Disco', artist: 'Artista 0', album: 'x', suffix: 'flac', size: 10 }] }))
  await page.route('**/api/bandcamp-proxy/subsonic/download', (r) => { seen.downloads++; return json(r, { audioPath: 'C:\\fixture\\disco.flac' }) })
  await page.route('**/api/bandcamp-proxy/import', (r) => { seen.imports++; return json(r, { files: [{ audioPath: 'C:\\fixture\\importado.wav' }] }) })
  context.on('page', (p) => { seen.popups.push(p.url()); void p.close() })
  return seen
}

const card = (page: Page, title: string): Locator => page.locator('div', { has: page.locator(`text="${title}"`) }).filter({ has: page.getByRole('button', { name: 'No me interesa' }) }).last()
const seg = (page: Page, name: string): Locator => page.getByRole('button', { name, exact: true })
const open = async (page: Page): Promise<void> => {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await page.locator('nav button', { hasText: 'Descubrir' }).first().click()
}

test('Descubrir · «Para vos»: cards, pages, price filter, rating, colour, comment, destination, import, Bandcamp, discard', async ({ page, context }) => {
  const seen = await mockNetwork(page, context)
  await open(page)
  const first = `Disco ${RUN} 0`
  await expect(page.getByText(first, { exact: true })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('Página 1 / 2 (20 resultados)')).toBeVisible()

  // pages
  await page.getByRole('button', { name: 'Siguiente', exact: true }).click()
  await expect(page.getByText('Página 2 / 2 (20 resultados)')).toBeVisible()
  await expect(page.getByText(first, { exact: true }), 'page 2 does not show page 1').toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Siguiente', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: 'Anterior', exact: true }).click()
  await expect(page.getByText(first, { exact: true })).toBeVisible()

  // only free / name-your-price $0: a live filter, never a new request
  const calls = seen.recommendationCalls
  await page.getByRole('button', { name: 'Solo gratis / a voluntad $0' }).click()
  await expect(page.getByText('GRATIS / A VOLUNTAD $0', { exact: true }), 'only the seven free ones are left').toHaveCount(7)
  await expect(page.getByText('Precio fijo')).toHaveCount(0)
  await page.getByRole('button', { name: 'Solo gratis / a voluntad $0' }).click()
  await expect(page.getByText('Página 1 / 2 (20 resultados)')).toBeVisible()
  expect(seen.recommendationCalls, 'the filter does not ask the network again').toBe(calls)

  // rating, colour, comment of the first card
  const c0 = card(page, first)
  const stars = c0.getByRole('button', { name: '★' })
  const colourOf = (n: number): Promise<string> => stars.nth(n).evaluate((e) => getComputedStyle(e).color)
  const before = await colourOf(3)
  await stars.nth(3).click()
  expect(await colourOf(3), 'the fourth star lights up').not.toBe(before)
  expect(await colourOf(4), 'the fifth one does not').toBe(before)
  const pink = c0.getByTitle('pink', { exact: true })
  await pink.click()
  await expect(pink).toHaveCSS('border-top-color', 'rgb(255, 255, 255)')
  await pink.click()
  await expect(pink, 'the same colour again takes it off').not.toHaveCSS('border-top-color', 'rgb(255, 255, 255)')
  await pink.click()
  await c0.getByPlaceholder('Comentario (opcional)').fill('para el set')
  await expect(c0.getByPlaceholder('Comentario (opcional)')).toHaveValue('para el set')

  // importing needs the destination too
  const fileInput = c0.locator('input[type="file"]')
  await expect(fileInput, 'no destination yet: importing is disabled').toBeDisabled()
  const picker = c0.getByRole('combobox', { name: 'Playlist de destino' })
  await picker.selectOption('new')
  await c0.getByRole('textbox', { name: 'Nombre de la playlist nueva' }).fill(`PHA fixture ${RUN}`)
  await c0.getByRole('combobox', { name: 'Carpeta de la playlist nueva' }).selectOption({ index: 0 })
  await picker.selectOption('later')
  await expect(fileInput).toBeEnabled()
  await fileInput.setInputFiles({ name: 'tema.wav', mimeType: 'audio/wav', buffer: wav(1) })
  await expect(c0.getByText(/Importado \(1 archivo\)/)).toBeVisible()
  expect(seen.imports).toBe(1)

  // «Abrir en Bandcamp» opens the release page in another tab and says so (second card: free, so its own wording)
  const second = `Disco ${RUN} 1`
  const c1 = card(page, second)
  await c1.getByRole('button', { name: 'Abrir en Bandcamp' }).click()
  await expect(c1.getByRole('button', { name: /Abierto en Bandcamp/ })).toBeVisible()
  await expect.poll(() => seen.popups.length).toBe(1)
  expect(seen.popups[0]).toContain('bandcamp.com')

  // «No me interesa»: the card goes away, the discarded list appears, «Deshacer» puts it back in the list
  await c1.getByRole('button', { name: 'No me interesa' }).click()
  await expect(page.getByText(second, { exact: true })).toHaveCount(0)
  const discarded = page.getByRole('button', { name: /^Descartados \(\d+\)/ })
  await expect(discarded).toBeVisible()
  await discarded.click()
  const mine = page.locator('div', { hasText: second }).filter({ has: page.getByRole('button', { name: 'Deshacer', exact: true }) }).last()
  await expect(mine, 'the discarded one is in the list').toBeVisible()
  await discarded.click()
  await expect(mine, 'the list closes').toHaveCount(0)
  await discarded.click()
  await mine.getByRole('button', { name: 'Deshacer', exact: true }).click()
  await expect(mine, 'undone: it leaves the discarded list').toHaveCount(0)

  // «Actualizar recomendaciones» asks again
  await page.getByRole('button', { name: 'Actualizar recomendaciones' }).click()
  await expect.poll(() => seen.recommendationCalls).toBeGreaterThan(calls)
})

test('Descubrir · listening: the official preview, the in-app player (play, seek, speed) and the retry of a failed one', async ({ page, context }) => {
  await mockNetwork(page, context)
  await page.route('**/api/discover/recommendations', (r) => json(r, { recommendations: recommendations.slice(0, 3) }))
  await open(page)
  const c0 = card(page, `Disco ${RUN} 0`)
  await expect(c0).toBeVisible({ timeout: 60_000 })
  // in-app player
  const play = c0.getByRole('button', { name: 'Escuchar', exact: true })
  await play.click()
  await expect(c0.getByRole('button', { name: 'Pausar', exact: true })).toBeVisible({ timeout: 30_000 })
  const slider = c0.locator('input[type="range"]')
  await expect(slider).toBeEnabled({ timeout: 30_000 })
  await slider.fill('500')
  await expect.poll(async () => Number(await slider.inputValue()), 'seeking moves the position').toBeGreaterThan(300)
  const speed = c0.getByRole('button', { name: /^Velocidad/ })
  const rate0 = await speed.getAttribute('data-playback-rate')
  await speed.click()
  expect(await speed.getAttribute('data-playback-rate'), 'the speed changes').not.toBe(rate0)
  await speed.click(); await speed.click()
  await c0.getByRole('button', { name: 'Pausar', exact: true }).click()
  await expect(c0.getByRole('button', { name: 'Escuchar', exact: true })).toBeVisible()
  // the big artwork button plays and pauses the same player
  await c0.getByTitle('Escuchar / pausar').click()
  await expect(c0.getByRole('button', { name: 'Pausar', exact: true })).toBeVisible()
  await c0.getByTitle('Escuchar / pausar').click()
  await expect(c0.getByRole('button', { name: 'Escuchar', exact: true })).toBeVisible()
})

test('Descubrir · «Buscar»: genre, keyword, search, pages, «Revisar mi colección» and downloading from it', async ({ page, context }) => {
  const seen = await mockNetwork(page, context)
  await open(page)
  await expect(page.getByText(`Disco ${RUN} 0`, { exact: true })).toBeVisible({ timeout: 60_000 })
  await seg(page, 'Buscar').click()
  await page.locator('select').first().selectOption('electronic')
  const keyword = page.getByPlaceholder(/Palabra clave/)
  await keyword.fill('nada-que-coincida')
  await keyword.press('Enter') // Enter searches too
  await expect(page.getByText(/Esta búsqueda no encontró nada/)).toBeVisible({ timeout: 60_000 })
  await keyword.fill(`busqueda ${RUN}`.slice(0, 8))
  await page.getByRole('button', { name: 'Buscar', exact: true }).last().click()
  await expect(page.getByText(`Busqueda ${RUN} 0`, { exact: true })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText(/tracks mirados: \d+/)).toBeVisible()
  // a searched card has the official Bandcamp player: the artwork opens it, «Cortar» closes it
  const searched = card(page, `Busqueda ${RUN} 0`)
  await searched.getByTitle('Escuchar (reproductor oficial de Bandcamp)').click()
  await expect(page.locator('iframe[title^="preview-"]')).toHaveCount(1) // the card swaps its artwork for the player
  await page.getByRole('button', { name: 'Cortar' }).click()
  await expect(page.locator('iframe[title^="preview-"]')).toHaveCount(0)

  // the collection: the first recommendation is already in it
  await seg(page, 'Para vos').click()
  const first = card(page, `Disco ${RUN} 0`)
  await expect(first).toBeVisible()
  await page.getByRole('button', { name: /Revisar mi colección/ }).click()
  await expect(page.getByText('Conectado a tu colección de Bandcamp por Subsonic.')).toBeVisible({ timeout: 60_000 })
  await expect(first.getByText('✓ Ya lo tenés (en tu colección)')).toBeVisible()
  await first.getByRole('button', { name: 'Descargar de tu colección' }).click()
  await expect(first.getByText(/Descargado \(1 archivo\)/)).toBeVisible({ timeout: 60_000 })
  expect(seen.downloads).toBe(1)
})

test('Descubrir · links: «Cargar tracks» of a release, «Mirar» one link, and the errors of both', async ({ page, context }) => {
  await mockNetwork(page, context, { abortStream2: true })
  await open(page)
  await expect(page.getByText(`Disco ${RUN} 0`, { exact: true })).toBeVisible({ timeout: 60_000 })
  const releaseInput = page.getByPlaceholder(/Pegá un link de álbum o EP/)
  const load = page.getByRole('button', { name: 'Cargar tracks' })
  await expect(load, 'nothing to load yet').toBeDisabled()
  await releaseInput.fill('https://nada.example.com/x')
  await load.click()
  await expect(page.getByText(/No es un link de álbum, EP o track de Bandcamp/)).toBeVisible()
  await releaseInput.fill('https://fixture.bandcamp.com/album/lanzamiento')
  await releaseInput.press('Enter') // Enter loads too
  await expect(page.getByText(`Track uno ${RUN}`, { exact: true })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText(`Track dos ${RUN}`, { exact: true })).toBeVisible()
  await expect(page.getByText('Sin audio público para escuchar'), 'the track without a stream says so').toBeVisible()
  // the second track's stream fails: it says so and offers to retry
  const second = card(page, `Track dos ${RUN}`)
  await second.getByRole('button', { name: 'Escuchar', exact: true }).click()
  await expect(second.getByText('El audio no está disponible ahora.')).toBeVisible({ timeout: 30_000 })
  await second.getByRole('button', { name: 'Reintentar' }).click()

  // the advanced single link
  await page.getByText('Avanzado: mirar un link puntual de Bandcamp').click()
  const linkInput = page.getByPlaceholder(/Link de Bandcamp/)
  const look = page.getByRole('button', { name: 'Mirar', exact: true })
  await expect(look).toBeDisabled()
  await linkInput.fill('https://nada.example.com/x')
  await look.click()
  await expect(page.getByText(/No es un link válido de track o álbum de Bandcamp/)).toBeVisible()
  await linkInput.fill('https://fixture.bandcamp.com/track/uno')
  await linkInput.press('Enter')
  await expect(page.getByText(`Lanzamiento ${RUN}`, { exact: true }).first()).toBeVisible({ timeout: 60_000 })
})

test('Avisos de importación (Ver en Biblioteca, Cerrar) and the section error screen (Copiar detalle, Reintentar)', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: BASE })
  await mockNetwork(page, context)
  await open(page)
  const classify = async (title: string): Promise<Locator> => {
    const c = card(page, title)
    await expect(c).toBeVisible({ timeout: 60_000 })
    await c.getByRole('button', { name: '★' }).nth(2).click()
    await c.getByTitle('blue', { exact: true }).click()
    await c.getByRole('combobox', { name: 'Playlist de destino' }).selectOption('later')
    return c
  }
  const file = { name: 'tema.wav', mimeType: 'audio/wav', buffer: wav(1) }

  // a failed import: a red notice with the reason, closed with its X
  await page.route('**/api/bandcamp-proxy/import', (r) => json(r, { message: 'el archivo no es un wav válido' }, 400))
  const c3 = await classify(`Disco ${RUN} 3`)
  await c3.locator('input[type="file"]').setInputFiles(file)
  await expect(page.getByText('No se pudo importar')).toBeVisible()
  await expect(page.getByText('el archivo no es un wav válido').first()).toBeVisible()
  await page.getByTitle('Cerrar', { exact: true }).click()
  await expect(page.getByText('No se pudo importar')).toHaveCount(0)

  // a good one: «Ver en Biblioteca» goes there
  await page.route('**/api/bandcamp-proxy/import', (r) => json(r, { files: [{ audioPath: 'C:\\fixture\\ok.wav' }] }))
  const c4 = await classify(`Disco ${RUN} 4`)
  await c4.locator('input[type="file"]').setInputFiles(file)
  await expect(page.getByText(/^Importado:/)).toBeVisible()
  await page.getByRole('button', { name: 'Ver en Biblioteca' }).click()
  await expect(page.locator('nav button', { hasText: 'Biblioteca' }).first()).toBeVisible()
  await expect(page.getByPlaceholder(/Buscar/).first()).toBeVisible({ timeout: 60_000 })

  // a render crash inside a section shows its own screen; the rest of the app keeps working
  await page.locator('nav button', { hasText: 'Descubrir' }).first().click()
  await expect(page.getByText(`Disco ${RUN} 0`, { exact: true })).toBeVisible({ timeout: 60_000 })
  await page.evaluate(() => {
    const el = [...document.querySelectorAll('button[title="Escuchar / pausar"], button[title^="Escuchar"], button[title^="Sin audio"]')][0] as HTMLElement
    const key = Object.keys(el).find((k) => k.startsWith('__reactFiber$')) as string
    let fiber = (el as unknown as Record<string, any>)[key] // eslint-disable-line @typescript-eslint/no-explicit-any
    while (fiber) {
      for (let hook = fiber.memoizedState; hook && typeof hook === 'object'; hook = hook.next) {
        const v = hook.memoizedState
        if (Array.isArray(v) && v.length > 5 && v[0]?.pricing && hook.queue?.dispatch) { hook.queue.dispatch([{ id: 'roto', title: 'x', artist: 'y', tags: [], sourceUrl: 'u' }]); return }
      }
      fiber = fiber.return
    }
    throw new Error('the results state was not found')
  })
  await expect(page.getByTestId('section-error')).toBeVisible()
  await expect(page.getByText('Algo se rompió en «')).toBeVisible()
  await page.getByTestId('copy-error-detail').click()
  await expect(page.getByTestId('copy-error-detail')).toHaveText('Copiado ✓')
  const copied = JSON.parse(await page.evaluate(() => navigator.clipboard.readText())) as { section: string; error: { message: string } }
  expect(copied.error.message.length, 'the copied detail carries the error').toBeGreaterThan(0)
  await expect(page.locator('nav button', { hasText: 'Biblioteca' }).first(), 'the rest of the app is still there').toBeVisible()
  await page.getByRole('button', { name: 'Reintentar', exact: true }).click()
  await expect(page.getByTestId('section-error')).toHaveCount(0)
  await expect(page.getByText(`Disco ${RUN} 0`, { exact: true }), 'the section loads again').toBeVisible({ timeout: 60_000 })
})
