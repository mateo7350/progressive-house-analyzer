// Real-browser quality-gate walk (item 5). It talks ONLY to the sandbox server on :5199 (see
// scripts/dev/make_gate_sandbox_v1.py and .qg/start_sandbox_server.sh): an isolated copy of the code, data/ and
// master.db, with the external network simulated (tools/mock-net.cjs). Edge is the already-installed browser (no
// download), headless, in a throw-away profile (Playwright's default fresh context, never a real user profile).
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  testMatch: /.*\.spec\.ts/,
  timeout: 0,
  workers: 1,
  fullyParallel: false,
  reporter: [['list']],
  use: { channel: 'msedge', headless: true, viewport: { width: 1500, height: 950 }, actionTimeout: 30_000 },
})
