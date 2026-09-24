// Tests for vocalLogic.ts (the "Vocales" question flow: progress, next-question selection, audio clip URL,
// mini-chart geometry). Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/vocalLogic.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/vocalLogic.test.js
import assert from 'node:assert/strict'
import {
  ANSWER_LABEL, adjacentPendingIndex, adjustGroupPending, answerStatusLabel, applyLocalAnswer, batchButtonLabel, batchConfirmLabel, chartModel, CLIP_CONTEXT_PAD_SECONDS,
  EXTENDED_CLIP_CONTEXT_PAD_SECONDS, absoluteMsInClip, clipDuration, clipDurationForPad, clipUrl, coveragePercentLabel, defaultBatchSelection, findQuestion,
  firstVocalHitOffsetSeconds, isPending, nextPendingIndex, othersToPause, pendingCountByContentId,
  progressOf, progressText, selectedQuadratures, sortSiblings, toggleBatchSelection,
  type VocalProfile, type VocalQuestion, type VocalSibling,
} from '../../src/prepare/vocalLogic'
import type { PlaylistGroup } from '../../src/prepare/reviewLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

function impact(sameAsCurrent = false, text = 'texto') {
  return { cuesBefore: 1, cuesAfter: 1, sameAsCurrent, changes: [], text }
}

function question(over: Partial<VocalQuestion> = {}): VocalQuestion {
  return {
    id: '1:18', contentId: '1', track: 'Thoughts', source: 'old', quadrature: 18, startMs: 269775, endMs: 285643,
    startLabel: 'Compás 137 · pulso 1', endLabel: 'Compás 145 · pulso 1', coverage: 0.0378, meanScore: 0.1, maxScore: 0.99,
    v1: 1, v2: 0, inBand: false, reasons: ['Las dos reglas no coinciden.'], autoBit: 1, answer: null, answerStale: false, answeredAt: null,
    impact: { si: impact(true), no: impact(false, 'se quita el cue violeta de 4:29.') },
    profile: { t0: 266.77, step: 0.25, scores: [0, 0.9, 0.2, 0.05], threshold: 0.5544489026069641, quadStart: 269.77, quadEnd: 285.64 },
    groups: ['none'],
    ...over,
  }
}

test('isPending: unanswered or stale counts as pending; a fresh answer does not', () => {
  assert.equal(isPending(question()), true)
  assert.equal(isPending(question({ answer: 'si' })), false)
  assert.equal(isPending(question({ answer: 'no', answerStale: true })), true)
  assert.equal(isPending(question({ answer: 'no_se' })), false)
})

test('progressOf / progressText: "N de M respondidas"', () => {
  const qs = [question({ id: 'a', answer: 'si' }), question({ id: 'b', answer: null }), question({ id: 'c', answer: 'no', answerStale: true })]
  const p = progressOf(qs)
  assert.deepEqual(p, { answered: 1, total: 3 })
  assert.equal(progressText(p), '1 de 3 respondidas')
  assert.equal(progressText(progressOf([])), '0 de 0 respondidas')
})

test('pendingCountByContentId: only PENDING questions count, grouped per track - the "Para revisar" row chip has no other source for this number', () => {
  const qs = [
    question({ id: 'a', contentId: 'track1', answer: null }),
    question({ id: 'b', contentId: 'track1', answer: 'si' }), // answered - does not count
    question({ id: 'c', contentId: 'track1', answer: 'no', answerStale: true }), // stale counts as pending again
    question({ id: 'd', contentId: 'track2', answer: null }),
  ]
  const counts = pendingCountByContentId(qs)
  assert.equal(counts.get('track1'), 2)
  assert.equal(counts.get('track2'), 1)
  assert.equal(counts.get('track3'), undefined) // no questions at all for a track - not in the map, not zero
})

test('pendingCountByContentId is empty for an all-answered list, not a map of zeros', () => {
  const qs = [question({ id: 'a', contentId: 'track1', answer: 'si' })]
  assert.equal(pendingCountByContentId(qs).size, 0)
})

test('answerStatusLabel in plain Spanish, including stale', () => {
  assert.equal(answerStatusLabel(question()), 'Sin responder')
  assert.equal(answerStatusLabel(question({ answer: 'si' })), 'Sí')
  assert.equal(answerStatusLabel(question({ answer: 'no_se' })), 'No sé')
  assert.match(answerStatusLabel(question({ answer: 'no', answerStale: true })), /No \(vieja/)
  assert.deepEqual(ANSWER_LABEL, { si: 'Sí', no: 'No', no_se: 'No sé' })
})

test('nextPendingIndex: wraps and finds the next unanswered/stale question, or -1 when none is left', () => {
  const qs = [question({ id: 'a', answer: 'si' }), question({ id: 'b', answer: null }), question({ id: 'c', answer: 'si' }), question({ id: 'd', answer: null })]
  assert.equal(nextPendingIndex(qs, 0), 1)
  assert.equal(nextPendingIndex(qs, 1), 3)
  assert.equal(nextPendingIndex(qs, 3), 1) // wraps around
  const allAnswered = qs.map((x) => ({ ...x, answer: 'si' as const }))
  assert.equal(nextPendingIndex(allAnswered, 0), -1)
})

test('clipUrl builds a safe, server-resolved query - never a filesystem path', () => {
  const url = clipUrl({ contentId: '113804395', quadrature: 18 })
  assert.equal(url, '/api/rekordbox-review/vocal-audio?contentId=113804395&quadrature=18&pad=3')
  const withPad = clipUrl({ contentId: '113804395', quadrature: 18 }, 5)
  assert.match(withPad, /pad=5$/)
})

test('clipUrl with full:true asks the server to stream the whole track (point 2\'s "reproducción extendida real")', () => {
  const url = clipUrl({ contentId: '113804395', quadrature: 18 }, 3, true)
  assert.match(url, /full=1$/)
  assert.equal(clipUrl({ contentId: '113804395', quadrature: 18 }, 3, false).includes('full='), false)
})

// Regression: ScrubbablePlayer showed "0:07 / 0:00" and a frozen, non-draggable bar because a piped/streamed
// ffmpeg mp3 has no reliable duration in its container, so <audio>'s loadedmetadata gave 0/NaN/Infinity. The fix:
// the exact clip length is derived from the same numbers the backend used to cut the clip (question.profile),
// never from the browser - see cmd_vocal_audio_info's start/duration formula in vocal_questions.py.
test('clipDuration reproduces the backend clip-cutting formula exactly (quadEnd + pad - t0)', () => {
  const profile = { t0: 266.77, step: 0.25, scores: [], threshold: 0.5, quadStart: 269.77, quadEnd: 285.64 }
  assert.equal(clipDuration(profile), 285.64 + CLIP_CONTEXT_PAD_SECONDS - 266.77)
  assert.ok(Math.abs(clipDuration(profile) - 21.87) < 1e-9)
})

test('clipDuration and clipUrl agree on the default padding used', () => {
  const q = question()
  assert.match(clipUrl(q), new RegExp(`pad=${CLIP_CONTEXT_PAD_SECONDS}$`))
  const withCustomPad = clipDuration(q.profile, 5)
  assert.equal(withCustomPad, q.profile.quadEnd + 5 - q.profile.t0)
  assert.notEqual(withCustomPad, clipDuration(q.profile)) // different pad, genuinely different duration
})

test('clipDuration never goes negative even for a degenerate (empty/backwards) profile', () => {
  assert.equal(clipDuration({ t0: 100, quadEnd: 10 }), 0)
})

test('clipDuration is a real finite positive number - never the 0/NaN/Infinity a streamed clip container gave the browser', () => {
  const d = clipDuration(question().profile)
  assert.ok(Number.isFinite(d) && d > 0, `clipDuration must be a valid seek-bar duration, got ${d}`)
})

test('clipDurationForPad mirrors the backend formula for the default pad (matches clipDuration exactly)', () => {
  const profile = question().profile
  assert.equal(clipDurationForPad(profile, CLIP_CONTEXT_PAD_SECONDS), clipDuration(profile))
})

test('clipDurationForPad gives the real duration for a wider ("escuchar más contexto") pad, unlike clipDuration which is locked to the fetch-time pad', () => {
  const profile = question().profile // quadStart 269.77, quadEnd 285.64 - both pads land before any 0-clamp
  const wide = clipDurationForPad(profile, EXTENDED_CLIP_CONTEXT_PAD_SECONDS)
  assert.ok(Math.abs(wide - (285.64 - 269.77 + 2 * EXTENDED_CLIP_CONTEXT_PAD_SECONDS)) < 1e-9)
  assert.notEqual(wide, clipDuration(profile)) // genuinely wider, not the same number reused
})

test('clipDurationForPad clamps the same way the backend clamps the clip start at 0', () => {
  const profile: Pick<VocalProfile, 'quadStart' | 'quadEnd'> = { quadStart: 2, quadEnd: 10 }
  // pad (5) > quadStart (2): backend start = max(0, 2-5) = 0, duration = 10 + 5 - 0 = 15 (not 10-2+2*5=18)
  assert.equal(clipDurationForPad(profile, 5), 15)
})

test('absoluteMsInClip is the inverse of the backend clip-cutting formula (start = max(0, quadStart - pad))', () => {
  const profile = question().profile // quadStart 269.77
  // 3s into a pad=3 clip whose start = 269.77-3 = 266.77 -> track position 269.77s = quadStart itself
  assert.equal(absoluteMsInClip(profile, CLIP_CONTEXT_PAD_SECONDS, CLIP_CONTEXT_PAD_SECONDS), Math.round(269.77 * 1000))
})

test('absoluteMsInClip clamps the clip start at 0 exactly like the backend, for a quadrature near the very start', () => {
  const profile: Pick<VocalProfile, 'quadStart'> = { quadStart: 2 }
  assert.equal(absoluteMsInClip(profile, 5, 1.5), 1500) // start = max(0, 2-5) = 0, so 1.5s in the clip = 1500ms in the track
})

test('absoluteMsInClip in full (whole-track) mode ignores pad/quadStart entirely - the clip IS the track, so currentTime already is the track position', () => {
  const profile = question().profile // quadStart 269.77 - would matter a lot if this leaked into the full-mode formula
  assert.equal(absoluteMsInClip(profile, CLIP_CONTEXT_PAD_SECONDS, 47.25, true), 47250)
  assert.equal(absoluteMsInClip(profile, EXTENDED_CLIP_CONTEXT_PAD_SECONDS, 0, true), 0)
})

test('coveragePercentLabel rounds to a whole percent', () => {
  assert.equal(coveragePercentLabel(0.0378), '4%')
  assert.equal(coveragePercentLabel(0.4), '40%')
})

test('chartModel: quadrature span and threshold line map into the given pixel box', () => {
  const profile = { t0: 0, step: 1, scores: [0, 1, 0.5, 0], threshold: 0.5, quadStart: 1, quadEnd: 3 }
  const m = chartModel(profile, { width: 100, height: 50 })
  assert.equal(m.points.length, 4)
  assert.equal(m.thresholdY, 25) // 50% up the (inverted) chart
  assert.equal(m.quadStartX, 25) // t=1 of a 4s total window -> 1/4 * 100
  assert.equal(m.quadEndX, 75)
  assert.equal(m.points[1].aboveThreshold, true) // score 1 >= threshold 0.5
  assert.equal(m.points[0].aboveThreshold, false)
  assert.ok(m.points[1].y < m.points[0].y) // a higher score draws higher (smaller y) on screen
})

// ---- batch apply within the same track -----------------------------------------------------------------------
function sibling(over: Partial<VocalSibling> = {}): VocalSibling {
  return { quadrature: 10, startLabel: 'Compás 17 · pulso 1', endLabel: 'Compás 19 · pulso 1', coverage: 0.06, correlation: 0.5, similar: false, ...over }
}

test('sortSiblings: similar ones first, then by correlation, then by quadrature', () => {
  const a = sibling({ quadrature: 8, similar: false, correlation: 0.3 })
  const b = sibling({ quadrature: 20, similar: true, correlation: 0.81 })
  const c = sibling({ quadrature: 14, similar: true, correlation: 0.9 })
  const d = sibling({ quadrature: 5, similar: false, correlation: 0.6 })
  assert.deepEqual(sortSiblings([a, b, c, d]).map((s) => s.quadrature), [14, 20, 5, 8])
})

test('defaultBatchSelection: every sibling starts checked (opt-out, not opt-in)', () => {
  const siblings = [sibling({ quadrature: 8 }), sibling({ quadrature: 10 }), sibling({ quadrature: 14 })]
  const sel = defaultBatchSelection(siblings)
  assert.deepEqual([...sel].sort((a, b) => a - b), [8, 10, 14])
  assert.deepEqual(selectedQuadratures(siblings, sel), [8, 10, 14])
})

test('toggleBatchSelection: unchecking one excludes only that one; toggling again restores it', () => {
  const siblings = [sibling({ quadrature: 8 }), sibling({ quadrature: 10 }), sibling({ quadrature: 14 })]
  let sel = defaultBatchSelection(siblings)
  sel = toggleBatchSelection(sel, 10)
  assert.deepEqual(selectedQuadratures(siblings, sel), [8, 14])
  sel = toggleBatchSelection(sel, 10)
  assert.deepEqual(selectedQuadratures(siblings, sel).sort((a, b) => a - b), [8, 10, 14])
})

test('selectedQuadratures with everything unchecked is empty - nothing to confirm', () => {
  const siblings = [sibling({ quadrature: 8 }), sibling({ quadrature: 10 })]
  let sel = defaultBatchSelection(siblings)
  for (const s of siblings) sel = toggleBatchSelection(sel, s.quadrature)
  assert.deepEqual(selectedQuadratures(siblings, sel), [])
})

test('batchButtonLabel / batchConfirmLabel: plain Spanish, singular/plural, and "nothing selected" wording', () => {
  assert.equal(batchButtonLabel([sibling()]), 'Aplicar esta respuesta a las otras 1 duda de este track')
  assert.equal(batchButtonLabel([sibling(), sibling({ quadrature: 2 })]), 'Aplicar esta respuesta a las otras 2 dudas de este track')
  assert.equal(batchConfirmLabel(0), 'Elegí al menos una cuadratura')
  assert.equal(batchConfirmLabel(1), 'Aplicar a 1 cuadratura')
  assert.equal(batchConfirmLabel(3), 'Aplicar a 3 cuadraturas')
})

// ---- optimistic local updates (bug #3: answering must not re-fetch the whole list) --------------------------
function group(over: Partial<PlaylistGroup> = {}): PlaylistGroup {
  return { id: 'rb:1', name: 'Peak', kind: 'rekordbox', label: 'Peak', active: false, total: 5, questions: 10, pending: 4, ...over }
}

test('applyLocalAnswer sets answer/answerStale/answeredAt on exactly the given track+quadratures, nothing else', () => {
  const qs = [question({ id: 'a', contentId: '1', quadrature: 8 }), question({ id: 'b', contentId: '1', quadrature: 10 }), question({ id: 'c', contentId: '2', quadrature: 8 })]
  const out = applyLocalAnswer(qs, '1', [8], 'no', '2026-01-01T00:00:00Z')
  assert.deepEqual([out[0].answer, out[0].answerStale, out[0].answeredAt], ['no', false, '2026-01-01T00:00:00Z'])
  assert.equal(out[1].answer, null) // quadrature 10 of the same track: untouched
  assert.equal(out[2].answer, null) // same quadrature number, different track: untouched
  assert.notEqual(out[0], qs[0]) // a new object (safe for React state), not a mutation
  assert.equal(qs[0].answer, null) // the original array is never mutated
})

test('applyLocalAnswer also clears a stale flag - answering again always counts as a fresh, current answer', () => {
  const qs = [question({ answer: 'si', answerStale: true })]
  const out = applyLocalAnswer(qs, '1', [18], 'no', 'now')
  assert.deepEqual([out[0].answer, out[0].answerStale], ['no', false])
})

test('applyLocalAnswer(..., null, null) is how undo is represented - back to unanswered', () => {
  const qs = [question({ answer: 'si' })]
  const out = applyLocalAnswer(qs, '1', [18], null, null)
  assert.deepEqual([out[0].answer, out[0].answeredAt], [null, null])
})

test('applyLocalAnswer handles a whole batch of quadratures in one call', () => {
  const qs = [8, 10, 14, 20].map((n) => question({ id: `q${n}`, contentId: '1', quadrature: n }))
  const out = applyLocalAnswer(qs, '1', [8, 14], 'si', 'now')
  assert.deepEqual(out.map((x) => x.answer), ['si', null, 'si', null])
})

test('adjustGroupPending only touches the named groups, clamped at 0, others untouched', () => {
  const groups = [group({ id: 'rb:1', pending: 4 }), group({ id: 'rb:2', pending: 1 }), group({ id: 'none', pending: 0 })]
  const dec = adjustGroupPending(groups, ['rb:1'], -1)
  assert.deepEqual(dec.map((g) => g.pending), [3, 1, 0])
  const clamped = adjustGroupPending(groups, ['rb:2'], -5) // never goes negative
  assert.equal(clamped[1].pending, 0)
  const inc = adjustGroupPending(groups, ['rb:1', 'none'], 1) // undo: a group's count goes back up
  assert.deepEqual(inc.map((g) => g.pending), [5, 1, 1])
})

test('adjustGroupPending is a batch-friendly delta (e.g. -3 for a 3-quadrature batch answer)', () => {
  const groups = [group({ id: 'rb:1', pending: 5 })]
  assert.equal(adjustGroupPending(groups, ['rb:1'], -3)[0].pending, 2)
})

// ---- resolving a batch sibling back to its full question (UX #2: verify before applying) ---------------------
test('findQuestion looks up a sibling by contentId+quadrature, matching the id scheme `${contentId}:${quadrature}`', () => {
  const qs = [question({ id: '1:8', contentId: '1', quadrature: 8 }), question({ id: '1:10', contentId: '1', quadrature: 10 }), question({ id: '2:8', contentId: '2', quadrature: 8 })]
  assert.equal(findQuestion(qs, '1', 10), qs[1])
  assert.equal(findQuestion(qs, '2', 8), qs[2])
})

test('findQuestion never confuses the same quadrature number across different tracks', () => {
  const qs = [question({ id: '1:8', contentId: '1', quadrature: 8 }), question({ id: '2:8', contentId: '2', quadrature: 8 })]
  assert.equal(findQuestion(qs, '2', 8), qs[1])
  assert.notEqual(findQuestion(qs, '2', 8), qs[0])
})

test('findQuestion returns undefined when the sibling is not (yet) in the local list', () => {
  const qs = [question({ id: '1:8', contentId: '1', quadrature: 8 })]
  assert.equal(findQuestion(qs, '1', 999), undefined)
  assert.equal(findQuestion(qs, '9', 8), undefined)
})

// ---- "Ir a donde detectó voz" (bug/UX #2) -----------------------------------------------------------------
function profile(over: Partial<VocalProfile> = {}): VocalProfile {
  return { t0: 0, step: 1, scores: [0.1, 0.1, 0.9, 0.1, 0.9, 0.1], threshold: 0.5, quadStart: 2, quadEnd: 4, ...over }
}

test('firstVocalHitOffsetSeconds finds the first above-threshold sample, as an offset from the clip start (t0)', () => {
  // bin centers at t0 + i*step + step/2 = 0.5,1.5,2.5,3.5,4.5,5.5 - sample index 2 (t=2.5) is the first inside [2,4] that is >= threshold
  const off = firstVocalHitOffsetSeconds(profile())
  assert.equal(off, 2.5) // clip-relative == absolute here because t0 = 0
})

test('firstVocalHitOffsetSeconds is relative to profile.t0, not to the track/absolute time', () => {
  const off = firstVocalHitOffsetSeconds(profile({ t0: 260, quadStart: 262, quadEnd: 264 }))
  // absolute hit time is 260.5 + 2*1 = 262.5; offset into the clip = 262.5 - 260 = 2.5
  assert.equal(off, 2.5)
})

test('firstVocalHitOffsetSeconds ignores hits outside the quadrature (only the padding context)', () => {
  // put the only above-threshold sample in the padding before quadStart
  const p = profile({ scores: [0.9, 0.1, 0.1, 0.1, 0.1, 0.1], quadStart: 2, quadEnd: 4 })
  assert.equal(firstVocalHitOffsetSeconds(p), null)
})

test('firstVocalHitOffsetSeconds is null when nothing in the quadrature crosses the threshold', () => {
  const p = profile({ scores: [0.1, 0.1, 0.1, 0.1, 0.1, 0.1] })
  assert.equal(firstVocalHitOffsetSeconds(p), null)
})

test('firstVocalHitOffsetSeconds never returns a negative offset', () => {
  const off = firstVocalHitOffsetSeconds(profile({ t0: 0, step: 0.1, scores: [0.9], quadStart: 0, quadEnd: 1 }))
  assert.ok(off !== null && off >= 0)
})

// ---- Anterior/Siguiente skip already-answered quadraturas (individually AND via batch apply) -----------------
test('adjacentPendingIndex(+1) finds the next pending question after fromIndex, skipping answered ones, no wrap', () => {
  const qs = [question({ id: 'a', answer: 'si' }), question({ id: 'b', answer: null }), question({ id: 'c', answer: 'no' }), question({ id: 'd', answer: null })]
  assert.equal(adjacentPendingIndex(qs, 0, 1), 1)
  assert.equal(adjacentPendingIndex(qs, 1, 1), 3) // skips the answered 'c'
  assert.equal(adjacentPendingIndex(qs, 3, 1), -1) // nothing pending after the last one - no wrap
})

test('adjacentPendingIndex(-1) finds the previous pending question before fromIndex, skipping answered ones, no wrap', () => {
  const qs = [question({ id: 'a', answer: null }), question({ id: 'b', answer: 'si' }), question({ id: 'c', answer: null }), question({ id: 'd', answer: 'no' })]
  assert.equal(adjacentPendingIndex(qs, 3, -1), 2)
  assert.equal(adjacentPendingIndex(qs, 2, -1), 0) // skips the answered 'b'
  assert.equal(adjacentPendingIndex(qs, 0, -1), -1) // nothing pending before the first one - no wrap
})

test('adjacentPendingIndex treats a batch-answered sibling exactly like an individually answered one - both skipped', () => {
  // simulates applyLocalAnswer having just marked b and c as answered together via a batch apply
  const qs = [question({ id: 'a', answer: null }), question({ id: 'b', answer: 'si' }), question({ id: 'c', answer: 'si' }), question({ id: 'd', answer: null })]
  assert.equal(adjacentPendingIndex(qs, 0, 1), 3)
})

test('adjacentPendingIndex treats a stale answer as pending again (isPending semantics), same as elsewhere', () => {
  const qs = [question({ id: 'a', answer: 'si' }), question({ id: 'b', answer: 'no', answerStale: true })]
  assert.equal(adjacentPendingIndex(qs, 0, 1), 1)
})

// ---- only one "Vocales" audio clip plays at a time -------------------------------------------------------------
test('othersToPause returns every registered player id except the one that just started playing', () => {
  assert.deepEqual(othersToPause(['main:1:8', 'sibling:1:10', 'sibling:1:14'], 'sibling:1:10'), ['main:1:8', 'sibling:1:14'])
})

test('othersToPause is empty when only one player is registered - nothing else to pause', () => {
  assert.deepEqual(othersToPause(['main:1:8'], 'main:1:8'), [])
})

console.log(`\n${passed} tests passed`)
