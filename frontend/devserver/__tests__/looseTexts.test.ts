// A screen never carries its own words (2026-12-21): every text a person reads lives in the catalog (src/texts/).
// The detector is tools/text-scan.cjs - the same one the tool that moves texts uses.
import assert from 'node:assert/strict'
import { join } from 'node:path'

/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/no-unsafe-assignment, @typescript-eslint/no-unsafe-member-access, @typescript-eslint/no-unsafe-call, @typescript-eslint/no-explicit-any */
const scan = require(join(process.cwd(), 'tools', 'text-scan.cjs')) as { scanAll: () => Array<{ file: string; line: number; kind: string; value: string }>; sourceFiles: () => string[] }

assert.ok(scan.sourceFiles().length > 60, 'the scan reads the sources')
const loose = scan.scanAll().map((f) => `${f.file}:${f.line}  [${f.kind}] ${JSON.stringify(f.value.replace(/\0/g, '${…}')).slice(0, 110)}`)
assert.deepEqual(loose, [], 'texts outside the catalog (move them with: node tools/texts-codemod.cjs --file=<file> --apply)')
console.log('looseTexts.test: OK')
