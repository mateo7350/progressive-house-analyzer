import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { phaApiPlugin } from './devserver/phaApi'
import { createRequire } from 'node:module'
import { themeBootScript, themeCss } from './src/app/theme'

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
  //
  // PHA_SEND_TO_REKORDBOX_DB_PATH / _REGISTRY_PATH / _CONFIG_PATH (frontend/.env.local, unset by default - real
  // production behavior): see phaApi.ts's own PhaApiOptions docstring (2026-10-14, added after a real incident) -
  // the ONLY sanctioned way to point a live, fully-clickable copy of the app at a synthetic Rekordbox db for
  // testing the "Enviar a Rekordbox" queue/poller, instead of "pause in time" against the real master.db.
  return {
    // PHA's whole local API (devserver/phaApi.ts): the same handlers PHA's own server uses.
    plugins: [
      // sandbox browser runs only: marks every control so the tests can record which ones they touched
      ...(env.PHA_TRACE_CONTROLS ? [createRequire(import.meta.url)(env.PHA_TRACE_CONTROLS)()] : []),
      react(),
      // the two palettes and the saved mode are in the page before anything is painted: no flash of the other mode
      { name: 'pha-theme', transformIndexHtml: () => [
        { tag: 'script', children: themeBootScript, injectTo: 'head-prepend' as const },
        { tag: 'style', children: themeCss(), injectTo: 'head' as const },
      ] },
      phaApiPlugin({
      subsonicCreds: subsonicConfig,
      pythonWorkers: env.PHA_PYTHON_WORKERS,
      sendToRekordboxDbPath: env.PHA_SEND_TO_REKORDBOX_DB_PATH || undefined,
      sendToRekordboxRegistryPath: env.PHA_SEND_TO_REKORDBOX_REGISTRY_PATH || undefined,
    })],
    server: { port: 5173 },
    build: {
      // The app's only page is app.html (there is no index.html). public/ (~777 MB of Rekordbox data and audio) is NOT
      // copied into the package: PHA's own server serves it from frontend/public/ in place.
      rolldownOptions: { input: { app: 'app.html' } },
      copyPublicDir: false,
      // 2026-11-13: a real crash this round (console showed a minified "ir (app-HASH.js:9:70726)" with no
      // way to map it back to a real file/line) took much longer to localize than it should have -
      // sourcemaps cost nothing at runtime (the browser only fetches the .map file when devtools asks for
      // it) and make the NEXT uncaught error immediately traceable to real source.
      sourcemap: true,
    },
  }
})
