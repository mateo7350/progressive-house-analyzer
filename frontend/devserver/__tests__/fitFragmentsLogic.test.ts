// The logic of «Encastrar fragmentos» was delivered done and tested: its control says whether the 36 reference rounds and
// the 9 reference waveforms still come out the same. The control and its numbers are copied as they came.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

const control = join(process.cwd(), 'devserver', '__tests__', 'fixtures', 'fit', 'control.mjs')
const logic = join(process.cwd(), 'src', 'mix-trainer', 'games', 'game9', 'encastre.js')

const said = execFileSync(process.execPath, [control, logic], { encoding: 'utf8', env: { ...process.env, NODE_OPTIONS: '' } })
assert.match(said, /^BIEN: 36 rondas y 9 waveforms coinciden/m, said)
console.log('fitFragmentsLogic.test: OK')
