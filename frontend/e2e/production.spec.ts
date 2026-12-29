// «Entrenamiento» · «Producción»: ¿Qué suena? and ¿Qué cambió?, clicked for real in the sandbox (:5199). Above all:
// what sounds is what the answer says, read from the real volume of every track of the player.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { type Page } from '@playwright/test'
import { test, expect } from './fixtures'

const BASE = process.env.PHA_E2E_BASE ?? 'http://localhost:5199'
if (!/:5199$/.test(BASE)) throw new Error(`refusing to run against ${BASE}: only the sandbox server on :5199`)

const SHOTS = process.env.PHA_SHOTS
const ROUND_TIMEOUT = 180_000
const SUENA = '¿Qué suena?'
const CAMBIO = '¿Qué cambió?'

const problemsOf = (page: Page): string[] => {
  const problems: string[] = []
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) problems.push(`console.error: ${m.text().slice(0, 300)}`) })
  page.on('pageerror', (e) => problems.push(`uncaught exception: ${e.message.slice(0, 300)}`))
  return problems
}

/** Every AudioContext the page makes, to see that none is left open. */
async function watchContexts(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const Real = window.AudioContext
    const made: AudioContext[] = []
    Object.assign(window, { __contexts: made })
    window.AudioContext = class extends Real {
      constructor(...args: ConstructorParameters<typeof AudioContext>) {
        super(...args)
        made.push(this)
      }
    }
  })
}
const contexts = (page: Page): Promise<string[]> => page.evaluate(() => (window as unknown as { __contexts: AudioContext[] }).__contexts.map((c) => c.state))

async function openTrainer(page: Page): Promise<void> {
  await page.goto(`${BASE}/app.html`, { waitUntil: 'domcontentloaded' })
  await page.locator('nav button', { hasText: 'Entrenamiento' }).first().click()
  await expect(page.locator('button.pha-game-tile', { hasText: SUENA })).toBeVisible({ timeout: 60_000 })
}
const openGame = (page: Page, title: string): Promise<void> => page.locator('button.pha-game-tile', { hasText: title }).click()
const leave = (page: Page): Promise<void> => page.locator('.pha-game-head button', { hasText: 'Entrenamiento' }).click()

/** Keeps the player of the game at hand, to read the real volume of its tracks. */
async function watchPlayer(page: Page): Promise<void> {
  await page.evaluate(async () => {
    const path = '/src/mix-trainer/shared/sound/rondas.js'
    const module = await import(/* @vite-ignore */ path) as { Equipo: { prototype: { pone: (...a: unknown[]) => void; watched?: boolean } } }
    const proto = module.Equipo.prototype
    if (proto.watched) return
    const pone = proto.pone
    proto.pone = function (this: unknown, ...args: unknown[]) {
      Object.assign(window, { __player: this })
      pone.apply(this, args)
    }
    proto.watched = true
  })
}
type Gains = Record<string, number>
/** The volume of every track right now (a change of mix takes a few milliseconds). */
async function gains(page: Page): Promise<Gains> {
  await page.waitForTimeout(150)
  return page.evaluate(() => {
    const q = (window as unknown as { __player: { c: AudioContext; v: Record<string, [AudioBufferSourceNode, GainNode]> } }).__player
    if (q.c.state !== 'running') throw new Error(`the player is ${q.c.state}`)
    return Object.fromEntries(Object.entries(q.v).map(([k, [, node]]) => [k, node.gain.value]))
  })
}
const sounding = (g: Gains): string[] => Object.keys(g).filter((k) => g[k]! > 0.001).sort()
const sameMix = (a: Gains, b: Gains, what: string): void => {
  expect(Object.keys(a).sort(), what).toEqual(Object.keys(b).sort())
  for (const k of Object.keys(a)) expect(Math.abs(a[k]! - b[k]!), `${what}: ${k}`).toBeLessThan(0.001)
}

const ready = (page: Page): Promise<void> => expect(page.locator('[data-round][data-ready]')).toBeVisible({ timeout: ROUND_TIMEOUT })
const roundNumber = (page: Page): Promise<string> => page.locator('.pha-game-count strong[data-number]').innerText()
const points = async (page: Page): Promise<number> => Number(await page.locator('.pha-game-count strong[data-points]').innerText())
const options = (page: Page, state: string): Promise<string[]> =>
  page.locator(state).evaluateAll((nodes) => nodes.map((n) => n.getAttribute('data-option')!).sort())
const chip = (page: Page, name: RegExp) => page.locator('.pha-prod-result button', { hasText: name })

async function start(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Empezar', exact: true }).click()
  await ready(page)
}

test('the sound arrives in the browser as delivered: length and loudness of every reference part', async ({ page }) => {
  const control = JSON.parse(readFileSync(join(process.cwd(), 'devserver', '__tests__', 'fixtures', 'sound', 'control.json'), 'utf8')) as {
    sonidos: { sem: number; parte: string; largo: number; lufs: number }[]
  }
  await openTrainer(page)
  const measured = await page.evaluate(async (list) => {
    const path = '/src/mix-trainer/shared/sound/motorSonido.js'
    const m = await import(/* @vite-ignore */ path) as { tema: (sem: number) => unknown; arma: (t: unknown, p: string) => Promise<AudioBuffer>; fuerza: (b: AudioBuffer) => [number, number] }
    const out: { largo: number; lufs: number }[] = []
    for (const { sem, parte } of list) {
      const b = await m.arma(m.tema(sem), parte)
      out.push({ largo: b.length, lufs: m.fuerza(b)[1] })
    }
    return out
  }, control.sonidos)
  expect(control.sonidos.length).toBeGreaterThan(0)
  const off = control.sonidos.flatMap((s, i) => {
    const got = measured[i]!
    return got.largo === s.largo && Math.abs(got.lufs - s.lufs) <= 0.3 ? [] : [`${s.sem} ${s.parte}: ${got.largo} ${got.lufs} / ${s.largo} ${s.lufs}`]
  })
  console.log(`  ${control.sonidos.length} sounds, largest difference ${Math.max(...control.sonidos.map((s, i) => Math.abs(measured[i]!.lufs - s.lufs))).toFixed(3)} LUFS`)
  expect(off).toEqual([])
})

for (const [level, min, max] of [['De 2 a 4', 2, 4], ['De 4 a 6', 4, 6], ['De 5 a 8', 5, 8]] as const) {
  test(`${SUENA} ${level}: in 30 rounds what sounds is what the answer says`, async ({ page }) => {
    const problems = problemsOf(page)
    await openTrainer(page)
    await openGame(page, SUENA)
    await watchPlayer(page)
    await page.getByRole('group', { name: 'Cuántas partes suenan' }).getByRole('button', { name: level }).click()
    await start(page)
    for (let game = 0; game < 3; game++) {
      for (let round = 1; round <= 10; round++) {
        await ready(page)
        expect(await roundNumber(page)).toBe(String(round))
        const mix = await gains(page)
        const on = sounding(mix)
        expect(on.length, `round ${round}: ${on.join()}`).toBeGreaterThanOrEqual(min)
        expect(on.length, `round ${round}: ${on.join()}`).toBeLessThanOrEqual(max)
        await page.keyboard.press(String(1 + (round % 8)))
        await page.keyboard.press('Enter')
        expect(await options(page, '[data-option][data-state="right"], [data-option][data-state="missed"]'), `round ${round}`).toEqual(on)
        if (round === 1) {
          // a part left alone, one that was there and (if any) one that was not; then the mix again
          const absent = Object.keys(mix).find((k) => !on.includes(k))
          for (const part of [on[0]!, ...(absent ? [absent] : [])]) {
            await page.locator(`[data-option="${part}"]`).click()
            expect(sounding(await gains(page)), `alone: ${part}`).toEqual([part])
            await page.locator(`[data-option="${part}"]`).click()
            sameMix(await gains(page), mix, `back to the mix after ${part}`)
          }
        }
        await page.keyboard.press('Enter')
      }
      await expect(page.locator('[data-gameover]')).toBeVisible()
      if (game < 2) await page.getByRole('button', { name: 'Otras 10' }).click()
    }
    expect(problems).toEqual([])
  })
}

test(`${CAMBIO} las partes: in 30 rounds what differs between A and B is what the answer says`, async ({ page }) => {
  const problems = problemsOf(page)
  await openTrainer(page)
  await openGame(page, CAMBIO)
  await watchPlayer(page)
  await page.getByRole('group', { name: 'Qué entrenar' }).getByRole('button', { name: 'Las partes' }).click()
  await start(page)
  for (let game = 0; game < 3; game++) {
    for (let round = 1; round <= 10; round++) {
      await ready(page)
      expect(await roundNumber(page)).toBe(String(round))
      await page.keyboard.press('a')
      const a = await gains(page)
      await page.keyboard.press('b')
      const b = await gains(page)
      const differ = Object.keys(a).filter((k) => Math.abs(a[k]! - b[k]!) > 0.001)
      const before = await points(page)
      await page.keyboard.press(String(1 + (round % 8)))
      const [truth] = await options(page, '[data-option][data-state="right"]')
      expect(differ, `round ${round}: only that part differs`).toEqual([truth])
      const said = await page.locator('[data-said]').innerText()
      if (said.startsWith('Entró')) {
        expect(a[truth!]).toBeLessThan(0.001)
        expect(b[truth!]).toBeGreaterThan(0.001)
      } else {
        expect(said).toMatch(/^Se fue /)
        expect(a[truth!]).toBeGreaterThan(0.001)
        expect(b[truth!]).toBeLessThan(0.001)
      }
      expect(await points(page)).toBeGreaterThanOrEqual(before)
      if (round === 1) {
        const only = chip(page, /^Solo /).first()
        await only.click()
        expect(sounding(await gains(page))).toEqual([truth])
        await only.click()
        sameMix(await gains(page), b, 'releasing restores the side that was playing')
      }
      await page.keyboard.press('Enter')
    }
    await expect(page.locator('[data-gameover]')).toBeVisible()
    if (game < 2) await page.getByRole('button', { name: 'Otras 10' }).click()
  }
  expect(problems).toEqual([])
})

for (const count of ['Las 4 básicas', 'Las 8'] as const) {
  test(`${CAMBIO} las perillas, ${count}: in 30 rounds A and B are the two ends and the wrong knob only replaces B`, async ({ page }) => {
    const problems = problemsOf(page)
    await openTrainer(page)
    await openGame(page, CAMBIO)
    await watchPlayer(page)
    await page.getByRole('group', { name: 'Qué entrenar' }).getByRole('button', { name: 'Las perillas' }).click()
    await page.getByRole('group', { name: 'Cuántas perillas' }).getByRole('button', { name: count }).click()
    const offered = count === 'Las 8' ? 8 : 4
    await start(page)
    let compared = 0
    for (let game = 0; game < 3; game++) {
      for (let round = 1; round <= 10; round++) {
        await ready(page)
        expect(await roundNumber(page)).toBe(String(round))
        await expect(page.locator('[data-option]')).toHaveCount(offered)
        await page.keyboard.press('a')
        expect(sounding(await gains(page)), 'A').toEqual(['a'])
        await page.keyboard.press('b')
        expect(sounding(await gains(page)), 'B').toEqual(['b'])
        await page.keyboard.press(String(1 + (round % offered)))
        const right = await options(page, '[data-option][data-state="right"]')
        expect(right).toHaveLength(1)
        // the knob turns with the side that sounds, the way the words say
        const said = await page.locator('[data-said]').innerText()
        const knob = page.locator('.pha-prod-result [data-knob]')
        await page.keyboard.press('a')
        const onA = Number(await knob.getAttribute('data-knob'))
        await page.keyboard.press('b')
        const onB = Number(await knob.getAttribute('data-knob'))
        expect(said).toMatch(/ (subió|bajó): en B /)
        expect(onB > onA, said).toBe(/ subió: en B /.test(said))
        if ((await page.locator('[data-option][data-state="wrong"]').count()) === 1) {
          const would = chip(page, /^Lo que haría /)
          await expect(would).toBeEnabled({ timeout: ROUND_TIMEOUT })
          await would.click()
          await page.keyboard.press('b')
          expect(sounding(await gains(page))).not.toEqual(['b'])
          // pressing B stays on B with what was being compared
          await chip(page, /^Lo que haría /).click()
          await page.keyboard.press('b')
          await chip(page, /^Lo que haría /).click()
          await page.locator('button.pha-prod-side', { hasText: 'B' }).click()
          expect(sounding(await gains(page)), 'B plays the wrong knob').toEqual(['c'])
          await chip(page, /^Lo que hizo /).click()
          await page.locator('button.pha-prod-side', { hasText: 'B' }).click()
          expect(sounding(await gains(page)), 'B plays the real change again').toEqual(['b'])
          compared++
        }
        await page.keyboard.press('Enter')
      }
      await expect(page.locator('[data-gameover]')).toBeVisible()
      if (game < 2) await page.getByRole('button', { name: 'Otras 10' }).click()
    }
    expect(compared, 'some answers were wrong, so the comparison was heard').toBeGreaterThan(5)
    expect(problems).toEqual([])
  })
}

test('leaving in the middle of a round, while it is being made or while hearing a part closes the sound, 20 times', async ({ page }) => {
  const problems = problemsOf(page)
  await watchContexts(page)
  await openTrainer(page)
  for (let i = 0; i < 20; i++) {
    const title = i % 2 ? CAMBIO : SUENA
    await openGame(page, title)
    const how = i % 5
    if (how === 4) {
      // hearing something alone on the first screen
      await page.locator('button.pha-prod-row').first().click()
      await page.waitForTimeout(i % 4 ? 900 : 30)
    } else {
      await page.getByRole('button', { name: 'Empezar', exact: true }).click()
      if (how === 0 || how === 1) await ready(page)
      if (how === 3) await page.waitForTimeout(250)
    }
    await leave(page)
    await expect.poll(async () => (await contexts(page)).filter((s) => s !== 'closed'), { message: `cycle ${i}` }).toEqual([])
  }
  await page.waitForTimeout(6000) // whatever was being made arrives late: it must not start anything
  const states = await contexts(page)
  expect(states.length).toBeGreaterThanOrEqual(16)
  expect(states.length, 'at most one player per visit').toBeLessThanOrEqual(20)
  expect(states.filter((s) => s !== 'closed')).toEqual([])
  expect(problems).toEqual([])
})

test('a hidden tab pauses, also while the sound is being made', async ({ page }) => {
  await openTrainer(page)
  await openGame(page, SUENA)
  await watchPlayer(page)
  const hide = (hidden: boolean): Promise<void> => page.evaluate((value) => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => value })
    document.dispatchEvent(new Event('visibilitychange'))
  }, hidden)
  await page.getByRole('button', { name: 'Empezar', exact: true }).click()
  await expect(page.getByText('Armando el sonido…')).toBeVisible()
  await hide(true)
  await ready(page)
  await expect(page.getByRole('button', { name: 'Seguir' })).toBeVisible()
  await hide(false)
  await page.getByRole('button', { name: 'Seguir' }).click()
  await expect(page.getByRole('button', { name: 'Pausa' })).toBeVisible()
  await hide(true)
  await expect(page.getByRole('button', { name: 'Seguir' })).toBeVisible()
  await expect.poll(() => page.evaluate(() => (window as unknown as { __player: { c: AudioContext } }).__player.c.state)).toBe('suspended')
})

/** Tabs until the focused element has that text. */
async function tabTo(page: Page, name: RegExp): Promise<void> {
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press('Tab')
    const text = await page.evaluate(() => (document.activeElement?.textContent ?? '').trim())
    if (name.test(text)) return
  }
  throw new Error(`no control ${name.source} within 40 tabs`)
}

test('a whole game with the keyboard only', async ({ page }) => {
  const problems = problemsOf(page)
  await openTrainer(page)
  await openGame(page, SUENA)
  await tabTo(page, /^Empezar$/)
  await page.keyboard.press('Enter')
  for (let round = 1; round <= 10; round++) {
    await ready(page)
    expect(await roundNumber(page)).toBe(String(round))
    await page.keyboard.press('1')
    await expect(page.locator('[data-option="kick"]')).toHaveAttribute('aria-pressed', 'true')
    if (round === 1) {
      await tabTo(page, /Clap$/)
      await page.keyboard.press('Space') // space marks the focused one
      await expect(page.locator('[data-option="clap"]')).toHaveAttribute('aria-pressed', 'true')
      await tabTo(page, /^Contestar$/)
      await page.keyboard.press('Enter')
    } else await page.keyboard.press('Enter')
    await expect(page.getByRole('button', { name: round === 10 ? 'Ver resultado' : 'Siguiente' })).toBeVisible()
    if (round === 1) {
      await tabTo(page, /^Siguiente$/)
      await page.keyboard.press('Enter')
    } else await page.keyboard.press('Enter')
  }
  await expect(page.locator('[data-gameover]')).toContainText('s por respuesta')
  await tabTo(page, /^Cambiar opciones$/)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Empezar', exact: true })).toBeVisible()
  expect(problems).toEqual([])
})

test('a whole game mixing the mouse and Enter: Enter always answers or goes on', async ({ page }) => {
  const problems = problemsOf(page)
  await openTrainer(page)
  await openGame(page, CAMBIO)
  await start(page)
  for (let round = 1; round <= 10; round++) {
    await ready(page)
    expect(await roundNumber(page)).toBe(String(round))
    await page.locator('button.pha-prod-side', { hasText: 'B' }).click()
    await page.getByRole('button', { name: 'Pausa' }).click()
    await page.getByRole('button', { name: 'Seguir' }).click()
    await page.getByRole('button', { name: 'Alternar A y B' }).click()
    await page.locator('[data-option]').nth(round % 8).click()
    await expect(page.locator('[data-option][data-state="right"]')).toHaveCount(1)
    await page.keyboard.press('Enter') // after a mouse click: goes on, does not press what was clicked
  }
  await expect(page.locator('[data-gameover]')).toContainText('de 10')
  expect(problems).toEqual([])
})

test('records, options and memory survive a reload; «Empezar de cero» forgets the memory and keeps the records', async ({ page }) => {
  let asked = 0
  // never the real one: this only answers as the server would
  await page.route('**/api/rekordbox-review/start-over', (route) => { asked++; return route.fulfill({ json: { copy: 'C:/copia-de-prueba' } }) })
  const stored = (): Promise<Record<string, string>> => page.evaluate(() => Object.fromEntries(Object.entries(localStorage).filter(([k]) => /^mixtrainer\.(production|whatSounds|whatChanged)\./.test(k))))
  await openTrainer(page)
  await openGame(page, CAMBIO)
  await page.getByRole('group', { name: 'Qué entrenar' }).getByRole('button', { name: 'Las perillas' }).click()
  await page.getByRole('group', { name: 'Cuántas perillas' }).getByRole('button', { name: 'Las 8' }).click()
  await leave(page)
  await openGame(page, SUENA)
  await page.getByRole('group', { name: 'Cuántas partes suenan' }).getByRole('button', { name: 'De 4 a 6' }).click()
  await start(page)
  // a game left in the middle gives no record
  await leave(page)
  expect((await stored())['mixtrainer.whatSounds.highscore.4-6']).toBeUndefined()
  await page.evaluate(() => {
    localStorage.setItem('mixtrainer.whatSounds.highscore.2-4', '7')
    localStorage.setItem('mixtrainer.whatSounds.highscore.5-8', '7')
    localStorage.setItem('mixtrainer.whatChanged.highscore.parts', '9')
  })
  await page.reload()
  await page.locator('nav button', { hasText: 'Entrenamiento' }).first().click()
  await expect(page.locator('button.pha-game-tile', { hasText: SUENA }), 'a tie goes to the harder option').toContainText('Récord 7 · De 5 a 8')
  await expect(page.locator('button.pha-game-tile', { hasText: CAMBIO })).toContainText('Récord 9 · Las partes')
  await openGame(page, SUENA)
  await expect(page.getByRole('group', { name: 'Cuántas partes suenan' }).getByRole('button', { name: 'De 4 a 6' })).toHaveAttribute('aria-pressed', 'true')
  await leave(page)
  await openGame(page, CAMBIO)
  await expect(page.getByRole('group', { name: 'Cuántas perillas' }).getByRole('button', { name: 'Las 8' })).toHaveAttribute('aria-pressed', 'true')
  expect((await stored())['mixtrainer.production.memory']).toContain('"vistos"')

  await page.locator('.pha-game-head button', { hasText: 'Entrenamiento' }).click()
  await page.locator('nav button', { hasText: 'Ajustes' }).first().click()
  await page.getByRole('button', { name: 'Empezar de cero…' }).click()
  const dialog = page.locator('[data-start-over-dialog]')
  await dialog.locator('input').fill('EMPEZAR')
  await dialog.getByRole('button', { name: 'Vaciar PHA' }).click()
  await expect(page.locator('[data-start-over-done]')).toBeVisible()
  expect(asked).toBe(1)
  const after = await stored()
  expect(after['mixtrainer.production.memory']).toBeUndefined()
  expect(after['mixtrainer.whatSounds.highscore.2-4']).toBe('7')
  expect(after['mixtrainer.whatChanged.highscore.parts']).toBe('9')
  await page.evaluate(() => { for (const k of Object.keys(localStorage)) if (/^mixtrainer\.(production|whatSounds|whatChanged)\./.test(k)) localStorage.removeItem(k) })
})

test('with the network cut both games work, and nothing is asked outside this computer', async ({ page, context }) => {
  const outside: string[] = []
  page.on('request', (r) => { if (!/^(https?:\/\/localhost[:/]|data:|blob:)/.test(r.url())) outside.push(r.url().slice(0, 120)) })
  await openTrainer(page)
  await context.setOffline(true)
  for (const title of [SUENA, CAMBIO]) {
    await openGame(page, title)
    await start(page)
    await page.keyboard.press('1')
    if (title === SUENA) await page.keyboard.press('Enter')
    await page.keyboard.press('Enter')
    await ready(page)
    expect(await roundNumber(page)).toBe('2')
    await leave(page)
  }
  expect(outside).toEqual([])
  await context.setOffline(false)
})

test('the screen keeps drawing while the next round is being made', async ({ page }) => {
  await openTrainer(page)
  await openGame(page, SUENA)
  await page.getByRole('group', { name: 'Cuántas partes suenan' }).getByRole('button', { name: 'De 5 a 8' }).click()
  const worst: number[] = []
  await start(page)
  for (let round = 0; round < 4; round++) {
    await ready(page)
    worst.push(await page.evaluate(() => new Promise<number>((done) => {
      let last = performance.now()
      const from = last
      let gap = 0
      const tick = (now: number): void => {
        gap = Math.max(gap, now - last)
        last = now
        if (now - from < 6000) requestAnimationFrame(tick)
        else done(Math.round(gap))
      }
      requestAnimationFrame(tick)
    })))
    await page.keyboard.press('1')
    await page.keyboard.press('Enter')
    await page.keyboard.press('Enter')
  }
  console.log(`  longest gap between two frames while the next round was made: ${worst.join(', ')} ms`)
  expect(Math.max(...worst)).toBeLessThan(250)
})

test('the card keeps its height when answering, also with the longest knob names', async ({ page }) => {
  for (const width of [1180, 1000]) {
    await page.setViewportSize({ width, height: 900 })
    await openTrainer(page)
    await openGame(page, CAMBIO)
    await page.getByRole('group', { name: 'Qué entrenar' }).getByRole('button', { name: 'Las perillas' }).click()
    await page.getByRole('group', { name: 'Cuántas perillas' }).getByRole('button', { name: 'Las 8' }).click()
    await start(page)
    const card = page.locator('[data-round]')
    const height = async (): Promise<number> => {
      await page.waitForTimeout(350)
      return (await card.boundingBox())!.height
    }
    for (let round = 1; round <= 10; round++) {
      await ready(page)
      const before = await height()
      await page.keyboard.press(round % 2 ? '6' : '5') // «Envolvente del filtro»
      expect(await height(), `${width}, round ${round}`).toBe(before)
      await page.keyboard.press('Enter')
    }
  }
})

test('both games in dark and light, at 1180 and 1000 wide, and with less movement', async ({ page }) => {
  test.skip(!SHOTS, 'only when asked for the pictures (PHA_SHOTS)')
  const shot = async (name: string): Promise<void> => {
    await page.mouse.move(0, 0)
    await page.waitForTimeout(350)
    for (const width of [1180, 1000]) {
      await page.setViewportSize({ width, height: 900 })
      for (const theme of ['dark', 'light']) {
        await page.evaluate((t) => { document.documentElement.dataset.theme = t }, theme)
        await page.waitForTimeout(250)
        const spill = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
        expect(spill, `${name} ${width}: nothing spills sideways`).toBeLessThanOrEqual(0)
        if (width === 1180) await page.screenshot({ path: join(SHOTS!, `${name}-${theme === 'dark' ? 'oscuro' : 'claro'}.png`), fullPage: true })
        else await page.screenshot({ path: join(SHOTS!, `angosta-${name}-${theme === 'dark' ? 'oscuro' : 'claro'}.png`), fullPage: true })
      }
    }
    await page.setViewportSize({ width: 1180, height: 900 })
    await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  }
  await page.setViewportSize({ width: 1180, height: 900 })
  await openTrainer(page)
  await page.evaluate(() => {
    localStorage.setItem('mixtrainer.whatSounds.highscore.2-4', '7')
    localStorage.setItem('mixtrainer.whatChanged.highscore.parts', '8')
    for (const k of ['mixtrainer.whatChanged.mode', 'mixtrainer.whatChanged.knobs', 'mixtrainer.whatSounds.level']) localStorage.removeItem(k)
  })
  await leaveAndBack(page)
  await page.locator('button.pha-game-tile', { hasText: CAMBIO }).scrollIntoViewIfNeeded()
  await shot('0-menu')

  await openGame(page, SUENA)
  await shot('1-suena-inicio')
  await page.getByRole('button', { name: 'Empezar', exact: true }).click()
  await shot('2-suena-armando')
  await ready(page)
  await page.keyboard.press('1')
  await page.keyboard.press('6')
  await shot('3-suena-marcando')
  await page.keyboard.press('Enter')
  await page.locator('[data-option="kick"]').click()
  await shot('4-suena-respuesta')
  await page.keyboard.press('Enter')
  for (let round = 2; round <= 10; round++) {
    await ready(page)
    await page.keyboard.press('1')
    await page.keyboard.press('Enter')
    await page.keyboard.press('Enter')
  }
  await shot('5-suena-final')
  await leave(page)

  await openGame(page, CAMBIO)
  await shot('6-cambio-inicio')
  await start(page)
  await shot('7-cambio-ronda')
  await page.keyboard.press('1')
  await shot('8-cambio-respuesta')
  await leave(page)
  await openGame(page, CAMBIO)
  await page.getByRole('group', { name: 'Qué entrenar' }).getByRole('button', { name: 'Las perillas' }).click()
  await page.getByRole('group', { name: 'Cuántas perillas' }).getByRole('button', { name: 'Las 8' }).click()
  await shot('9-perillas-inicio')
  await start(page)
  await shot('10-perillas-ronda')
  for (let round = 1; round <= 10; round++) {
    await ready(page)
    await page.keyboard.press('1')
    if (round === 1) {
      const wrong = (await page.locator('[data-option][data-state="wrong"]').count()) === 1
      if (wrong) await expect(chip(page, /^Lo que haría /)).toBeEnabled({ timeout: ROUND_TIMEOUT })
      await shot('11-perillas-respuesta')
    }
    await page.keyboard.press('Enter')
  }
  await shot('12-cambio-final')

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.getByRole('button', { name: 'Otras 10' }).click()
  await ready(page)
  await page.keyboard.press('2')
  const moving = await page.evaluate(() => {
    const knob = document.querySelector('.pha-prod-result .pha-prod-knob g')
    return knob ? getComputedStyle(knob).transitionDuration : 'no knob'
  })
  expect(Number.parseFloat(moving), 'with less movement the knob jumps').toBeLessThan(0.001)
  const before = await page.locator('.pha-prod-side[data-sounding] i').evaluate((n) => (n as HTMLElement).style.transform)
  await page.waitForTimeout(400)
  expect(await page.locator('.pha-prod-side[data-sounding] i').evaluate((n) => (n as HTMLElement).style.transform), 'the bar keeps showing where the loop is').not.toBe(before)
  await page.evaluate(() => { for (const k of Object.keys(localStorage)) if (/^mixtrainer\.(production|whatSounds|whatChanged)\./.test(k)) localStorage.removeItem(k) })
})

/** The menu reads the records when it is drawn. */
async function leaveAndBack(page: Page): Promise<void> {
  await page.locator('nav button', { hasText: 'Ajustes' }).first().click()
  await page.locator('nav button', { hasText: 'Entrenamiento' }).first().click()
}
