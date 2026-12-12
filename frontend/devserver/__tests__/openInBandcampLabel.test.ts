// Tests for src/discover/discoverViewLogic.ts's openInBandcampLabel (2026-10-07: "Import Downloaded File" is
// now offered for every pricing status - only this label still varies by it). Same manual runner convention as
// the other devserver tests:
//
//   npx tsc devserver/__tests__/openInBandcampLabel.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/openInBandcampLabel.test.js
import assert from 'node:assert/strict'
import { openInBandcampLabel } from '../../src/discover/discoverViewLogic'

let failures = 0
function test(name: string, fn: () => void) {
  try {
    fn()
    console.log(`ok   ${name}`)
  } catch (err) {
    failures += 1
    console.error(`FAIL ${name}\n     ${(err as Error).stack}`)
  }
}

test('FREE_NYP, not opened yet: the $0 hint', () => {
  assert.equal(openInBandcampLabel('FREE_NYP', false), 'Bajarlo a mano en Bandcamp (poné $0)')
})

test('MINIMUM_PRICE (e.g. "NYP, min USD 1.00"), not opened yet: plain "Abrir en Bandcamp" - never a $0 hint on a release that cannot be set to $0', () => {
  assert.equal(openInBandcampLabel('MINIMUM_PRICE', false), 'Abrir en Bandcamp')
})

test('FIXED_PRICE, not opened yet: plain "Abrir en Bandcamp"', () => {
  assert.equal(openInBandcampLabel('FIXED_PRICE', false), 'Abrir en Bandcamp')
})

test('UNKNOWN pricing, not opened yet: plain "Abrir en Bandcamp"', () => {
  assert.equal(openInBandcampLabel('UNKNOWN', false), 'Abrir en Bandcamp')
})

test('already opened: the "open again" label wins regardless of pricing', () => {
  assert.equal(openInBandcampLabel('FREE_NYP', true), 'Abierto en Bandcamp ↗ (abrir de nuevo)')
  assert.equal(openInBandcampLabel('MINIMUM_PRICE', true), 'Abierto en Bandcamp ↗ (abrir de nuevo)')
})

if (failures > 0) {
  console.error(`\n${failures} test(s) failed`)
  process.exit(1)
}
console.log('\nall openInBandcampLabel tests passed')
