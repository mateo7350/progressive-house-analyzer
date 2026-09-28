// Where the project lives, independent of where this code runs from: the Vite dev server loads devserver/*.ts from
// frontend/devserver/, PHA's own server runs the compiled copy from frontend/dist-server/devserver/. Both find the
// same folders: FRONTEND_DIR is the nearest ancestor holding app.html + vite.config.ts, REPO_ROOT its parent.
// (If neither is found - e.g. tests compiled to a temp folder - it falls back to the old "two levels up" rule.)
import { existsSync } from 'node:fs'
import { dirname, join } from 'node:path'

function findFrontendDir(start: string): string | null {
  let dir = start
  for (;;) {
    if (existsSync(join(dir, 'app.html')) && existsSync(join(dir, 'vite.config.ts'))) return dir
    const parent = dirname(dir)
    if (parent === dir) return null
    dir = parent
  }
}

const found = findFrontendDir(__dirname)
export const FRONTEND_DIR = found ?? join(__dirname, '..')
export const REPO_ROOT = found ? dirname(found) : join(__dirname, '..', '..')
