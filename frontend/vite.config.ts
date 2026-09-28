import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { bandcampProxyPlugin } from './devserver/bandcampProxyPlugin'
import { analysisProxyPlugin } from './devserver/analysisProxyPlugin'
import { trackRegistryProxyPlugin } from './devserver/trackRegistryProxyPlugin'
import { discoverRecommendationsPlugin } from './devserver/discoverRecommendationsPlugin'
import { rekordboxReviewPlugin } from './devserver/rekordboxReviewPlugin'
import { libraryBackfillPlugin } from './devserver/libraryBackfillPlugin'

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
    plugins: [react(), bandcampProxyPlugin(subsonicConfig), analysisProxyPlugin(), trackRegistryProxyPlugin(), discoverRecommendationsPlugin(), rekordboxReviewPlugin({ pythonWorkers: env.PHA_PYTHON_WORKERS }), libraryBackfillPlugin()],
    server: { port: 5173 },
  }
})
