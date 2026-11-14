// PHA's own reader for frontend/.env files - the same result as Vite's loadEnv(mode, dir, '') (what vite.config.ts
// uses), without loading Vite: the same files in the same order (.env, .env.local, .env.<mode>, .env.<mode>.local,
// later wins), the same parser (Node's util.parseEnv), the same ${VAR}/$VAR expansion (dotenv-expand, which Vite
// bundles; ported below), and variables already set in the process environment win. Never logs any value.
import { readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { parseEnv } from 'node:util'

function readIfFile(path: string): string | null {
  try {
    return statSync(path).isFile() ? readFileSync(path, 'utf-8') : null
  } catch {
    return null
  }
}

// dotenv-expand's expandValue(), as bundled in Vite 8 (MIT): ${KEY}, ${KEY:-default}, ${KEY-default},
// ${KEY:+alt}, ${KEY+alt}, $KEY; \$ escapes a dollar sign.
function expandValue(value: string, processEnv: Record<string, string | undefined>, runningParsed: Record<string, string>): string {
  const env: Record<string, string | undefined> = { ...runningParsed, ...processEnv }
  const regex = /(?<!\\)\${([^{}]+)}|(?<!\\)\$([A-Za-z_][A-Za-z0-9_]*)/g
  let result = value
  let match: RegExpExecArray | null
  const seen = new Set<string>()
  while ((match = regex.exec(result)) !== null) {
    seen.add(result)
    const [template, bracedExpression, unbracedExpression] = match
    const expression = bracedExpression || unbracedExpression || ''
    const opMatch = expression.match(/(:\+|\+|:-|-)/)
    const splitter = opMatch ? opMatch[0] : null
    const r = splitter ? expression.split(splitter) : [expression]
    let defaultValue: string
    let resolved: string | undefined | null
    const key = r.shift() as string
    if (splitter === ':+' || splitter === '+') {
      defaultValue = env[key] ? r.join(splitter) : ''
      resolved = null
    } else {
      defaultValue = r.join(splitter ?? '')
      resolved = env[key]
    }
    if (resolved) result = result.replace(template, seen.has(resolved) ? defaultValue : resolved)
    else result = result.replace(template, defaultValue)
    if (result === runningParsed[key]) break
    regex.lastIndex = 0
  }
  return result
}

/** Everything Vite's loadEnv(mode, envDir, '') returns: the .env files' variables (expanded) plus the whole process
 * environment, where a variable already set in the environment wins. */
export function loadEnvLikeVite(mode: string, envDir: string, processEnv: NodeJS.ProcessEnv = process.env): Record<string, string> {
  if (mode === 'local') throw new Error('"local" cannot be used as a mode name')
  const parsed: Record<string, string> = {}
  for (const file of ['.env', '.env.local', `.env.${mode}`, `.env.${mode}.local`]) {
    const text = readIfFile(join(envDir, file))
    if (text !== null) Object.assign(parsed, parseEnv(text))
  }
  const env: Record<string, string | undefined> = { ...processEnv }
  for (const key of Object.keys(parsed)) {
    let value = parsed[key] ?? ''
    if (env[key] && env[key] !== value) value = env[key] as string
    else value = expandValue(value, env, parsed)
    parsed[key] = value.replace(/\\\$/g, '$')
  }
  for (const key of Object.keys(parsed)) env[key] = parsed[key]
  const out: Record<string, string> = { ...parsed }
  for (const [key, value] of Object.entries(processEnv)) if (value !== undefined) out[key] = value
  return out
}
