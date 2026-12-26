// Tests for src/prepare/steps.ts: where a track stands - the one answer Preparar's list, counts, track screen and Biblioteca share.
import assert from 'node:assert/strict'
import test from 'node:test'
import { actionText, missingText, questionsByTrack, trackProgress, withDeparted, type ProgressEntry } from '../../src/prepare/steps'
import type { DudaQuestion, ReviewFlag } from '../../src/prepare/reviewLogic'

const flag = (code: string, severity: 'blocker' | 'review' = 'review'): ReviewFlag => ({ code, severity, reason_es: code, data: {} })
const q = (kind: DudaQuestion['kind']) => ({ kind })
/** An up-to-date plan with the sections marked and nothing asked, already in Rekordbox. */
const done: ProgressEntry = { status: 'vigente', flags: [], hasGrid: true, eligible: true, wouldWrite: false, manualEdit: false, audioMissing: false, planMissing: false, sectionsState: 'completas' }

void test('a finished track is Completo, with the four steps done', () => {
  const p = trackProgress(done, [])
  assert.deepEqual([p.group, p.step], ['completos', 'completo'])
  assert.deepEqual(p.done, { analizado: true, secciones: true, dudas: true, escrito: true })
  assert.equal(missingText(p), '')
})

void test('pending things are done in one order: grid, compás, sections, phrase, voice, too many cues, write', () => {
  const all = [q('voz'), q('frase'), q('compas'), q('grilla')]
  const e: ProgressEntry = { ...done, sectionsState: 'sin_marcar', wouldWrite: true, flags: [flag('OVER_LIMIT')] }
  assert.equal(trackProgress(e, all).step, 'grilla')
  assert.equal(trackProgress(e, all.slice(0, 3)).step, 'compas')
  assert.equal(trackProgress(e, all.slice(0, 2)).step, 'secciones')
  const marked: ProgressEntry = { ...e, sectionsState: 'completas' }
  assert.equal(trackProgress(marked, all.slice(0, 2)).step, 'frase')
  assert.equal(trackProgress(marked, all.slice(0, 1)).step, 'voz')
  assert.equal(trackProgress(marked, []).step, 'cues')
  assert.equal(trackProgress({ ...marked, flags: [] }, []).step, 'escribir')
})

void test('sections are compulsory before writing', () => {
  const p = trackProgress({ ...done, wouldWrite: true, sectionsState: 'parciales' }, [])
  assert.deepEqual([p.group, p.step], ['falta', 'secciones'])
  assert.equal(trackProgress({ ...done, wouldWrite: true }, []).group, 'listos')
})

void test('what is missing and the one button say the same thing', () => {
  const p = trackProgress({ ...done, wouldWrite: true, sectionsState: 'sin_marcar' }, [q('voz')])
  assert.equal(missingText(p), 'Falta: secciones, 1 duda y escribir')
  assert.equal(actionText(p), 'Marcar secciones')
  const asked = trackProgress({ ...done, wouldWrite: true }, [q('voz'), q('voz')])
  assert.equal(missingText(asked), 'Falta: 2 dudas y escribir')
  assert.equal(actionText(asked), 'Contestar 2 dudas')
})

void test('adjacent voice stretches count as the one question the screen shows', () => {
  const voz = (start: number) => ({ kind: 'voz' as const, id: `v${start}`, seconds: start, endSeconds: start + 16, currentVocal: 0 })
  assert.equal(trackProgress({ ...done, wouldWrite: true }, [voz(0), voz(16), voz(32)]).questions, 1)
})

void test('a track with its sections still to mark has writing still ahead, even when what is written matches', () => {
  const p = trackProgress({ ...done, status: 'desactualizado', wouldWrite: null, writtenMatches: true, sectionsState: 'sin_marcar' }, [])
  assert.equal(missingText(p), 'Falta: secciones y escribir')
})

void test('an out-of-date plan asks and counts nothing', () => {
  const stale: ProgressEntry = { ...done, status: 'desactualizado', wouldWrite: null }
  const kept = trackProgress({ ...stale, writtenMatches: true }, [q('voz')])
  assert.deepEqual([kept.group, kept.questions], ['completos', 0])
  assert.equal(trackProgress({ ...stale, writtenMatches: false, autoRecalc: true }, [q('voz')]).group, 'preparando')
  assert.equal(trackProgress({ ...stale, writtenMatches: false }, []).step, 'abrir')
  assert.equal(trackProgress({ ...stale, sectionsState: 'sin_marcar' }, []).step, 'secciones')
  assert.equal(trackProgress({ ...stale, sectionsState: 'sin_marcar', autoRecalc: true }, []).step, 'secciones')
  assert.equal(trackProgress({ ...stale, manualEdit: true }, []).step, 'manual')
})

void test('a new track waiting for its plan opens on Secciones, is being prepared once marked, and is never a system error', () => {
  const p = trackProgress({ ...done, status: 'pendiente_de_reanalisis', planMissing: true, sectionsState: 'sin_marcar' }, [])
  assert.deepEqual([p.group, p.step, p.done.analizado], ['falta', 'secciones', false])
  assert.equal(missingText(p), 'Falta: secciones y escribir')
  const marked = trackProgress({ ...done, status: 'pendiente_de_reanalisis', planMissing: true, sectionsState: 'completas' }, [])
  assert.deepEqual([marked.group, marked.step], ['preparando', 'preparando'])
  assert.equal(trackProgress({ ...done, status: 'fallo' }, []).group, 'error')
  assert.equal(trackProgress({ ...done, audioMissing: true }, []).group, 'error')
})

void test('questionsByTrack groups by track', () => {
  const by = questionsByTrack([{ contentId: '1', id: 'a' }, { contentId: '2', id: 'b' }, { contentId: '1', id: 'c' }])
  assert.deepEqual(Object.keys(by).sort(), ['1', '2'])
  assert.equal(by['1']!.length, 2)
})

void test('a finished track is shown leaving from where it was; one that is gone for another reason is not', () => {
  const same = (k: string) => k
  assert.deepEqual(withDeparted(['a', 'b', 'c', 'd'], ['a', 'd'], same, new Set(['b', 'c'])), ['a', 'b', 'c', 'd'])
  assert.deepEqual(withDeparted(['a', 'b', 'c'], ['a'], same, new Set(['c'])), ['a', 'c'])
  assert.deepEqual(withDeparted(['a', 'b'], ['b'], same, new Set()), ['b'])
  assert.deepEqual(withDeparted(['a'], ['a'], same, new Set(['a'])), ['a'])
})
