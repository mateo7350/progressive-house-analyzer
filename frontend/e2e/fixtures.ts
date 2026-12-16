// The `test` of the browser specs: it also records which controls (data-ctl, tools/control-trace.cjs) received a real
// event, so the run can tell which controls no test ever touched (tools/control-coverage.cjs).
import { test as base, expect } from '@playwright/test'
import { appendFileSync } from 'node:fs'
import { join } from 'node:path'

const CONTROLS_FILE = join(process.cwd(), 'e2e', 'controls-exercised.txt')

export const test = base.extend({
  context: async ({ context }, use) => {
    const seen = new Set<string>()
    await context.exposeFunction('__phaControl', (id: string) => {
      if (!seen.has(id)) appendFileSync(CONTROLS_FILE, `${id}\n`)
      seen.add(id)
    })
    await context.addInitScript(() => {
      for (const type of ['click', 'change', 'input', 'keydown', 'pointerdown', 'drop', 'wheel']) {
        window.addEventListener(type, (e) => {
          const id = (e.target instanceof Element ? e.target.closest('[data-ctl]') : null)?.getAttribute('data-ctl')
          if (id) (window as unknown as { __phaControl: (i: string) => void }).__phaControl(id)
        }, true)
      }
    })
    await use(context)
  },
})
export { expect }
