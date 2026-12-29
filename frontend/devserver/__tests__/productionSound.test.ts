// The sound of the two «Producción» games was delivered calibrated: its control says whether the 12 reference loops still
// come out the same (parts, notes, levels and volumes). The control and its numbers are copied as they came.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

const control = join(process.cwd(), 'devserver', '__tests__', 'fixtures', 'sound', 'control.mjs')
const engine = join(process.cwd(), 'src', 'mix-trainer', 'shared', 'sound', 'motorSonido.js')

const said = execFileSync(process.execPath, [control, engine], { encoding: 'utf8', env: { ...process.env, NODE_OPTIONS: '' } })
assert.match(said, /^BIEN: 12 loops coinciden/m, said)
console.log('productionSound.test: OK')
