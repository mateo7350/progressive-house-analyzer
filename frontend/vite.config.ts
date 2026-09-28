import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { phaApiPlugin } from './devserver/phaApi'

export default defineConfig(({ mode }) => {
  // Server-side only - loaded from frontend/.env.local (gitignored, see
  // .env.local.example), never exposed to the client bundle. Empty strings
  // if unset; the proxy itself reports "not configured" rather than
  // silently failing (see bandcampProxyPlugin.ts's subsonic/status route).
  const env = loadEnv(mode, process.cwd(), '')
  const subsonicConfig = {
    username: env.BANDCAMP_SUBSONIC_USERNAME || '',
    password: env.BANDCAMP_SUBSONIC_PASSWORD || '',
  }

  // PHA_PYTHON_WORKERS (frontend/.env.local): "on" = one long-lived Python process for Review's read-only
  // queries (see devserver/pythonWorker.ts); anything else or missing = one Python process per request.
  return {
    // PHA's whole local API (devserver/phaApi.ts): the same handlers PHA's own server uses.
    plugins: [react(), phaApiPlugin({ subsonicCreds: subsonicConfig, pythonWorkers: env.PHA_PYTHON_WORKERS })],
    server: { port: 5173 },
    build: {
      // The app's only page is app.html (there is no index.html). public/ (~777 MB of Rekordbox data and audio) is NOT
      // copied into the package: PHA's own server serves it from frontend/public/ in place.
      rolldownOptions: { input: { app: 'app.html' } },
      copyPublicDir: false,
    },
  }
})
