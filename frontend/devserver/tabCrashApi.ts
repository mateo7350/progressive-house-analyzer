// The record of browser tabs that died (src/app/tabCrashLog.ts), one line each in data/tab_crashes.jsonl. Nothing reads it
// but a person looking for why; it stops growing at 1 MB.
import { appendFileSync, mkdirSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import type { Middleware } from './middleware'
import { REPO_ROOT } from './paths'

const MAX_BODY = 4096
const MAX_FILE = 1_000_000

const text = (v: unknown): string => (typeof v === 'string' ? v.slice(0, 80) : '')

export function createTabCrashApi(file: string = join(REPO_ROOT, 'data', 'tab_crashes.jsonl')): Middleware {
  return async (req, res, next) => {
    const { pathname } = new URL(req.url ?? '', 'http://localhost')
    if (pathname !== '/api/tab-crash' || req.method !== 'POST') return next()
    const answer = (status: number): void => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json; charset=utf-8')
      res.end(JSON.stringify({ ok: status === 200 }))
    }
    try {
      let raw = ''
      for await (const chunk of req) {
        raw += chunk
        if (raw.length > MAX_BODY) return answer(400)
      }
      const b = JSON.parse(raw) as Record<string, unknown>
      const line = { reportedAt: new Date().toISOString(), since: text(b.since), lastSeen: text(b.lastSeen), section: text(b.section),
        track: typeof b.track === 'string' ? text(b.track) : null, playing: b.playing === true, heapMB: typeof b.heapMB === 'number' ? b.heapMB : null }
      mkdirSync(dirname(file), { recursive: true })
      if ((statSync(file, { throwIfNoEntry: false })?.size ?? 0) < MAX_FILE) appendFileSync(file, `${JSON.stringify(line)}\n`, 'utf8')
      answer(200)
    } catch {
      answer(400)
    }
  }
}
