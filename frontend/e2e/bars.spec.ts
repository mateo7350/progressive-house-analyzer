// The two bars at the bottom of the app (analysis queue, «Enviar a Rekordbox» queue) with every button clicked for real.
// Their server queues are stateful stand-ins here (page.route): what the bar shows after each click is what the stand-in
// was told, so a button that sends the wrong request or ignores the answer fails. Nothing real is analysed or written.
import { type Page, type Route } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)

const json = (route: Route, body: unknown): Promise<void> => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
interface Item { id: string; label: string; status: string; error?: string; registryUpdateWarning?: string }
interface Queue { paused: boolean; currentStage?: string | null; items: Item[] }

/** A stateful queue behind `base`: GET gives the state, POST <action> changes it the way the real server does. */
async function fakeQueue(page: Page, base: string, queue: Queue, calls: string[], extra: Record<string, (body: { id?: string }) => void> = {}): Promise<void> {
  const re = new RegExp(`${base.replace(/[/-]/g, '\\$&')}(?:/(\\w+))?$`)
  await page.route(re, async (route) => {
    const action = re.exec(route.request().url())?.[1]
    if (route.request().method() === 'GET' || !action) return json(route, queue)
    const body = (route.request().postDataJSON() ?? {}) as { id?: string }
    calls.push(`${action}${body.id ? ` ${body.id}` : ''}`)
    if (action === 'pause') queue.paused = true
    else if (action === 'resume') queue.paused = false
    else if (action === 'retry') { const i = queue.items.find((x) => x.id === body.id); if (i) { i.status = 'queued'; delete i.error } }
    else if (action === 'remove') queue.items = queue.items.filter((x) => x.id !== body.id)
    else if (action === 'stop') { const i = queue.items.find((x) => x.status === 'running'); if (i) i.status = 'queued'; return json(route, { ...queue, ok: true, message: null }) }
    extra[action]?.(body)
    return json(route, queue)
  })
}

test('Barra de análisis: Detener, Pausar/Reanudar, Quitar, Reintentar and Cerrar', async ({ page }) => {
  const calls: string[] = []
  const queue: Queue = {
    paused: false, currentStage: 'harmonic',
    items: [
      { id: 'a', label: `Track corriendo ${Date.now()}`, status: 'running' },
      { id: 'b', label: 'Track en cola B', status: 'queued' },
      { id: 'c', label: 'Track en cola C', status: 'queued' },
      { id: 'd', label: 'Track fallido D', status: 'failed', error: 'se cortó' },
    ],
  }
  await fakeQueue(page, '/api/tracks/send-queue', { paused: false, items: [] }, []) // the other bar stays empty
  await fakeQueue(page, '/api/pha-analysis/queue', queue, calls)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByText('Análisis: 0 de 4')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/armonía/)).toBeVisible()

  await page.getByRole('button', { name: 'Pausar', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Reanudar', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Reanudar', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Pausar', exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'Quitar', exact: true }).first().click()
  await expect(page.getByText('Track en cola B')).toHaveCount(0)
  await expect(page.getByText('Track en cola C')).toBeVisible()

  await page.getByRole('button', { name: 'Reintentar', exact: true }).click()
  await expect(page.getByText('Track fallido D'), 'a retried item goes back to the queue (no longer a failure)').toBeVisible()
  await expect(page.getByRole('button', { name: 'Reintentar', exact: true })).toHaveCount(0)

  await page.getByRole('button', { name: 'Detener', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Detener', exact: true }), 'nothing is running after stopping').toHaveCount(0)

  // everything finishes: «Cerrar» clears the finished ones
  for (const i of queue.items) i.status = 'done'
  await expect(page.getByText(`Análisis completado (${queue.items.length})`)).toBeVisible({ timeout: 15_000 })
  await page.getByRole('button', { name: 'Cerrar', exact: true }).click()
  await expect(page.getByText(/^Análisis completado/)).toHaveCount(0)
  expect(calls).toEqual(expect.arrayContaining(['pause', 'resume', 'remove b', 'retry d', 'stop']))
  expect(queue.items, 'Cerrar removed every finished item').toHaveLength(0)
})

test('Barra de «Enviar a Rekordbox»: Detener, Cancelar (en cola, pendiente, fallido), Reintentar and Cerrar', async ({ page }) => {
  const calls: string[] = []
  const queue: Queue = {
    paused: false,
    items: [
      { id: 'r', label: 'Envío corriendo', status: 'running' },
      { id: 'q', label: 'Envío en cola', status: 'queued' },
      { id: 'k', label: 'Envío pendiente de cerrar', status: 'blocked_rekordbox_open' },
      { id: 'f', label: 'Envío fallido', status: 'failed', error: 'no se pudo' },
      { id: 'g', label: 'Envío fallido para cancelar', status: 'failed', error: 'tampoco' },
    ],
  }
  await fakeQueue(page, '/api/pha-analysis/queue', { paused: false, items: [] }, []) // the other bar stays empty
  await fakeQueue(page, '/api/tracks/send-queue', queue, calls)
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await expect(page.getByText('Enviando a Rekordbox: 0 de 5')).toBeVisible({ timeout: 30_000 })

  await page.getByRole('button', { name: 'Cancelar', exact: true }).first().click() // the queued one
  await expect(page.getByText('Envío en cola')).toHaveCount(0)
  await page.getByRole('button', { name: 'Cancelar', exact: true }).first().click() // the one waiting for Rekordbox to close
  await expect(page.getByText('Envío pendiente de cerrar')).toHaveCount(0)
  await page.locator('div', { hasText: 'Envío fallido para cancelar' }).filter({ has: page.getByRole('button', { name: 'Reintentar' }) }).last()
    .getByRole('button', { name: 'Cancelar', exact: true }).click() // a failed one is cancelled with its own button
  await expect(page.getByText('Envío fallido para cancelar')).toHaveCount(0)
  await page.getByRole('button', { name: 'Reintentar', exact: true }).click()
  await expect(page.getByText('Envío fallido'), 'retried: it is queued again').toBeVisible()
  await expect(page.getByText('no se pudo')).toHaveCount(0)
  await page.getByRole('button', { name: 'Cancelar', exact: true }).first().click()
  await expect(page.getByText('Envío fallido')).toHaveCount(0)

  await page.getByRole('button', { name: 'Detener', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Detener', exact: true })).toHaveCount(0)

  queue.items = [{ id: 'x', label: 'Enviado uno', status: 'done', registryUpdateWarning: 'el registro quedó con aviso' }, { id: 'y', label: 'Enviado dos', status: 'done' }]
  await expect(page.getByText('Enviado a Rekordbox (2)')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(/el registro quedó con aviso/)).toBeVisible()
  await page.getByRole('button', { name: 'Cerrar', exact: true }).click()
  await expect(page.getByText(/^Enviado a Rekordbox/)).toHaveCount(0)
  expect(calls).toEqual(expect.arrayContaining(['remove q', 'remove k', 'remove g', 'retry f', 'remove f', 'stop', 'remove x', 'remove y']))
})
