// The Bandcamp account typed in Ajustes, saved where it has always lived: frontend/.env.local (gitignored, this
// computer only). Every other line of that file is kept. No value is ever logged, returned or put in an error.
import { readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { loadEnvLikeVite } from '../server/envFile'

const USER_KEY = 'BANDCAMP_SUBSONIC_USERNAME'
const PASSWORD_KEY = 'BANDCAMP_SUBSONIC_PASSWORD'
const ENV_FILE = '.env.local'

export type SaveAccountResult = 'ok' | 'invalid_value' | 'write_failed'

/** `KEY='value'`, or null when the value cannot be written so that it reads back as it is. */
function line(key: string, value: string): string | null {
  if (!value || value.length > 200 || /[\r\n\0]/.test(value)) return null
  const quote = ["'", '`', '"'].find((q) => !value.includes(q))
  // the reader expands $NAME inside every value: \$ is how a real dollar sign is written
  return quote ? `${key}=${quote}${value.replace(/\$/g, '\\$')}${quote}` : null
}

export function saveSubsonicAccount(envDir: string, username: string, password: string): SaveAccountResult {
  const user = line(USER_KEY, username)
  const pass = line(PASSWORD_KEY, password)
  if (!user || !pass) return 'invalid_value'
  const path = join(envDir, ENV_FILE)
  const temp = `${path}.tmp`
  try {
    let before: string | null = null
    try {
      before = readFileSync(path, 'utf-8')
    } catch (err) {
      // only a missing file may be started from nothing: anything else would drop the other settings
      if ((err as NodeJS.ErrnoException).code !== 'ENOENT') return 'write_failed'
    }
    const eol = before?.includes('\r\n') ? '\r\n' : '\n'
    const others = (before ?? '').split(/\r?\n/).filter((l) => !new RegExp(`^\\s*(export\\s+)?(${USER_KEY}|${PASSWORD_KEY})\\s*=`).test(l))
    while (others.length && others[others.length - 1] === '') others.pop()
    writeFileSync(temp, [...others, user, pass, ''].join(eol), 'utf-8')
    renameSync(temp, path)
    // read it back as the next start will: if it would not be the same account, put the file back
    const read = loadEnvLikeVite('production', envDir, {})
    if (read[USER_KEY] === username && read[PASSWORD_KEY] === password) return 'ok'
    if (before === null) rmSync(path, { force: true })
    else writeFileSync(path, before, 'utf-8')
    return 'invalid_value'
  } catch {
    rmSync(temp, { force: true })
    return 'write_failed'
  }
}
