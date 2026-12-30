// «Encastrar fragmentos»: what is marked on screen is what gets judged. The 36 reference rounds of the delivered logic
// are played again through the screen's own state (touch, drag, confirm, loops, matches, evaluate) and must give the
// numbers the control file says. And the screen's own pure parts: the tracks, the mixes, the sound.
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import './support/fitLogic' // first: the game's modules below import the delivered logic
import { parseSegment, SEGMENT_RATE, segmentArgs, trackAudioPath } from '../fitAudio'
import { trackForGame, type MarkedTrack } from '../fitTracks'
import * as Align from '../../src/mix-trainer/games/game9/fitAlign'
import * as E from '../../src/mix-trainer/games/game9/encastre'
import * as Lib from '../../src/mix-trainer/games/game9/fitLibrary'
import * as P from '../../src/mix-trainer/games/game9/fitPlay'
import * as Rounds from '../../src/mix-trainer/games/game9/fitRounds'
import * as Sound from '../../src/mix-trainer/games/game9/fitSound'
import * as Tell from '../../src/mix-trainer/games/game9/fitTell'
import * as Time from '../../src/mix-trainer/games/game9/fitTime'
import type { Color, Energia, Bandas, Ronda } from '../../src/mix-trainer/games/game9/encastre'

interface Case {
  que: Energia
  A: { sec: number[]; col: (Color | null)[]; b: Bandas[] }
  B: { sec: number[]; col: (Color | null)[]; b: Bandas[] }
  f: { pa: number; pb: number; p: number; c: number }
  marcas: { A: { de: number; a: number }[]; B: { de: number; a: number }[] }
  loops: Record<string, number>
  une: { a: string; b: string }[]
  espera: {
    cuenta: number[]
    nota: ({ total: number } & Record<string, number>) | null
    matches: [string[], string[], boolean, boolean][]
  }
}
const control = JSON.parse(readFileSync(join(process.cwd(), 'devserver', '__tests__', 'fixtures', 'fit', 'control.json'), 'utf8')) as { rondas: Case[] }
const rounds: Ronda[] = control.rondas.map((c) => E.armaRonda(E.track(c.A.sec, c.A.col, c.A.b), E.track(c.B.sec, c.B.col, c.B.b), c.que)!)

type Play = ReturnType<typeof P.newPlay>
/** A press, a drag from a little off and the release, as the mouse does it. */
const mark = (r: Ronda, f: Play, esA: boolean, h: number): Play => {
  let next = P.touch(r, f, esA, h + 1.2, 'down')
  next = P.touch(r, next, esA, h - 0.3, 'move')
  next = P.touch(r, next, esA, h + 0.2, 'move')
  return P.touch(r, next, esA, h, 'up')
}
const fragments = (r: Ronda, f: Play, esA: boolean, list: { de: number; a: number }[]): Play => {
  let next = f
  for (const m of list) {
    next = P.touch(r, next, esA, m.de, 'down')
    next = P.touch(r, next, esA, m.de, 'up')
    next = P.touch(r, next, esA, m.a, 'down')
    next = P.touch(r, next, esA, m.a, 'up')
  }
  return next
}
/** The four marks of a reference round, each step confirmed. */
const upToFragments = (r: Ronda, c: Case): Play => {
  let f = mark(r, mark(r, P.newPlay(), true, c.f.pa), false, c.f.pb)
  f = P.confirm(r, P.confirm(r, f))
  f = P.confirm(r, P.confirm(r, mark(r, f, true, c.f.p)))
  return P.confirm(r, P.confirm(r, mark(r, f, false, c.f.c)))
}

// ---- the 36 reference rounds, through the screen's state
control.rondas.forEach((c, n) => {
  const r = rounds[n]!
  const where = `round ${n + 1}`
  let f = upToFragments(r, c)
  assert.equal(f.step, 'frag', where)
  assert.deepEqual([f.pa, f.pb], [E.vaPivot(r, true), E.vaPivot(r, false)], where)
  f = P.confirm(r, fragments(r, fragments(r, f, true, c.marcas.A), false, c.marcas.B))
  assert.deepEqual(P.fragmentCount(f), c.espera.cuenta, `${where}: fragments`)
  const fixes = Tell.corrections(r, f)
  assert.ok(fixes.every((x) => x.title && x.text && (x.ok ? x.n === 0 : x.n > 0)), `${where}: every correction is told and numbered ${JSON.stringify(fixes.filter((x) => !(x.title && x.text && (x.ok ? x.n === 0 : x.n > 0))))}`)
  f = P.confirm(r, f)
  assert.equal(f.step, 'mezcla', where)
  f = { ...f, loops: c.loops, une: c.une }
  const result = P.evaluate(r, f, false)
  if (!c.espera.nota) return
  assert.ok(result.mine, `${where}: scored`)
  assert.deepEqual({ total: result.mine.e.total, ...result.mine.e.pt }, c.espera.nota, `${where}: score`)
  assert.deepEqual(result.matches.map((g) => [g.a.map((b) => b.id), g.b.map((b) => b.id), g.ok, g.toca]), c.espera.matches, `${where}: matches`)
  const why = Tell.reasons(result.round, result.mine.m, result.mine.e, false)
  assert.ok(Object.values(why).every((list: Tell.Reason[]) => list.length > 0 && list.every((x) => x.text)), `${where}: every criterion says why`)
  if (result.change) assert.match(Tell.theChange(result.round, result.change), /^[A-ZÁÉÍÓÚ].*\.$/, where)
})

// ---- marking the best mix step by step gives its score
rounds.forEach((r, n) => {
  const best = r.top
  const [pa, pb] = [E.vaPivot(r, true), E.vaPivot(r, false)]
  let c = 0
  for (const y of best.e.tb) for (let x = y.de + 1; x <= y.a; x++) if ((x === y.a ? y.t + y.n + y.x : y.t + x - y.de) <= best.e.largo) c = Math.max(c, x)
  let f = mark(r, mark(r, P.newPlay(), true, pa), false, pb)
  f = P.confirm(r, P.confirm(r, f))
  f = mark(r, f, true, best.m.p)
  f = P.confirm(r, P.confirm(r, f))
  assert.equal(f.p, best.m.p, `best ${n + 1}: its play is right`)
  f = P.confirm(r, mark(r, f, false, c))
  assert.equal(f.c, c, `best ${n + 1}: its close is right`)
  const loops: Record<string, number> = {}
  for (const [esA, map] of [[true, best.m.la], [false, best.m.lb]] as const) {
    for (const [i, l] of Object.entries(map as Record<string, number>)) {
      const block = P.allBlocks(r, f).find((b) => b.esA === esA && b.i === Number(i))
      if (block && l) loops[block.id] = l * 16
    }
  }
  const e = P.evaluate(r, { ...f, loops }, false).mine!.e
  assert.equal(e.total, best.e.total, `best ${n + 1}: ${e.total} instead of ${best.e.total}`)
})

// ---- a loop on a Main scores no loops and never beats the best mix
let mains = 0
rounds.forEach((r, n) => {
  const c = control.rondas[n]!
  const f = upToFragments(r, c)
  for (const block of P.allBlocks(r, f).filter((b) => b.s === 2)) {
    const result = P.evaluate(r, { ...f, loops: { [block.id]: 64 } }, false)
    if (!result.mine || !(block.esA ? result.mine.e.ta : result.mine.e.tb).some((p) => p.i === block.i && p.t < result.mine!.e.largo)) continue
    mains++
    assert.equal(result.mine.e.pt.loops, 0, `round ${n + 1}: loop on a Main`)
    assert.ok(result.mine.e.total <= r.top.e.total, `round ${n + 1}: it does not beat the best`)
  }
})
assert.ok(mains > 20, `Main loops tried: ${mains}`)

// ---- a wrong mark at each step: the mix goes on with the right one, and the correction sits where it goes
{
  const r = rounds[0]!
  let f = mark(r, mark(r, P.newPlay(), true, 1), false, 1)
  f = P.confirm(r, f)
  assert.deepEqual([f.pa, f.pb, f.piv!.ok], [E.vaPivot(r, true), E.vaPivot(r, false), 0])
  let fixes = Tell.corrections(r, f)
  assert.deepEqual(fixes.map((x) => [x.n, x.en, x.desde]), [[1, f.pa, [1]], [2, f.pb, [1]]])
  f = mark(r, P.confirm(r, f), true, 0)
  f = P.confirm(r, f)
  fixes = Tell.corrections(r, f)
  assert.equal(fixes[0]!.en, f.p)
  assert.equal(fixes[0]!.ok, f.played!.ok)
  f = mark(r, P.confirm(r, f), false, f.pb! + 1)
  f = P.confirm(r, f)
  assert.equal(Tell.corrections(r, f)[0]!.en, f.c)
  assert.equal(f.c, f.closed!.va)
}

// ---- the time runs out on each step, also with the mouse still down
{
  const r = rounds[0]!
  const c = control.rondas[0]!
  assert.equal(P.evaluate(r, P.newPlay(), true).missing, 'pivot')
  let f = P.touch(r, P.newPlay(), true, c.f.pa, 'down')
  assert.equal(P.evaluate(r, f, true).missing, 'pivot')
  f = P.confirm(r, mark(r, mark(r, f, true, c.f.pa), false, c.f.pb))
  assert.equal(P.evaluate(r, P.confirm(r, f), true).missing, 'play')
  f = P.confirm(r, mark(r, P.confirm(r, f), true, c.f.p))
  assert.equal(P.evaluate(r, P.confirm(r, f), true).missing, 'close')
  f = P.touch(r, P.confirm(r, f), false, c.f.c, 'down')
  const late = P.evaluate(r, f, true)
  assert.equal(late.missing, null)
  assert.ok(late.mine && late.late)
  assert.equal(P.again({ ...f, hand: { k: 'ma', id: 1, end: 'de' } }).hand, null, 'going back lets go of the mouse')
}

// ---- marking: a fragment whose end is before its start turns round; the arrows move the last mark; a start alone stays
{
  const r = rounds[0]!
  let f = upToFragments(r, control.rondas[0]!)
  f = fragments(r, f, true, [{ de: 8, a: 4 }])
  assert.deepEqual(f.ma.map((y) => [y.de, y.a]), [[4, 8]])
  f = P.nudge(r, f, 1)
  assert.equal(f.ma[0]!.de, 5)
  f = P.touch(r, f, true, 12, 'down')
  f = P.touch(r, f, true, 12, 'up')
  assert.equal(P.ready(f), false, 'a fragment without its end stops «Revisar»')
  assert.equal(P.confirm(r, f), f)
  f = P.removeFrag(f, 'ma', f.ma[1]!.id)
  assert.equal(P.ready(f), true)
  f = P.chooseEnd(f, 'ma', f.ma[0]!.id, 'a')
  f = mark(r, f, true, 10)
  assert.deepEqual(f.ma.map((y) => [y.de, y.a]), [[5, 10]])
}

// ---- loops and matches: A opens its menu, B matches it and opens its own; shared fragments share a number
{
  const r = rounds[0]!
  let f: Play = { ...upToFragments(r, control.rondas[0]!), step: 'mezcla' }
  const [a1, a2] = E.bloques(r, P.marks(f), true)
  const [b1, b2] = E.bloques(r, P.marks(f), false)
  f = P.pick(r, f, a1!.id)
  assert.deepEqual([f.sel, f.menu, P.turn(f)], [a1!.id, a1!.id, true])
  f = P.closeMenu(f, 8)
  assert.deepEqual([f.loops[a1!.id], f.menu, P.turn(f)], [8, '', false])
  f = P.pick(r, f, b1!.id)
  assert.deepEqual([f.une, f.menu], [[{ a: a1!.id, b: b1!.id }], b1!.id])
  f = P.closeMenu(f)
  assert.equal(f.sel, '')
  f = P.pick(r, P.closeMenu(P.pick(r, f, a2!.id)), b1!.id)
  const number = P.matchNumbers(f.une)
  assert.deepEqual([number(a1!.id), number(a2!.id), number(b1!.id), number(b2!.id)], [1, 1, 1, 0])
  f = P.removeMatch(f, f.une[0]!)
  assert.equal(f.une.length, 1)
}

// ---- the sound plays every half quadrature of the mix once, loops included
rounds.forEach((r, n) => {
  const arr = E.arreglo(r, r.top.m)
  const all = Sound.chunks(arr)
  for (const [deck, pieces, shift] of [[0, arr.tw, 0], [1, arr.tb, arr.off]] as const) {
    const own = all.filter((c) => c.deck === deck).sort((a, b) => a.at - b.at)
    let at = shift + pieces[0]!.t
    for (const c of own) {
      assert.equal(c.at, at, `round ${n + 1} deck ${deck}: no gap, no overlap`)
      for (let k = 0; k < c.len; k++) assert.equal(E.lugar(pieces, c.at - shift + k), c.from + k, `round ${n + 1}: the same place of the track`)
      at += c.len
    }
    assert.equal(at, shift + pieces.dura, `round ${n + 1} deck ${deck}: to the end`)
  }
})

// ---- the tracks: sections and colours in half quadratures
{
  const half = Array.from({ length: 41 }, (_, i) => 1 + i * 8)
  assert.deepEqual(Lib.sectionStarts([33, 97, 193, 257], half, 120), [0, 4, 12, 24, 32])
  assert.deepEqual(Lib.sectionStarts([34.9, 97, 193, 257], half, 120), [0, 4, 12, 24, 32], '4 beats off still counts')
  assert.equal(Lib.sectionStarts([36, 97, 193, 257], half, 120), null, 'further off, the track stays out')
  assert.equal(Lib.sectionStarts([33, 34, 193, 257], half, 120), null, 'two sections on one half quadrature')
  const colors = Lib.halfColors([{ time: 0, name: 'RED' }, { time: 14, name: 'PINK' }, { time: 20, name: 'GREEN' }], [1, 9, 17, 25])
  assert.deepEqual(colors, ['rojo', 'rojo', 'neutro'])
  assert.deepEqual(Lib.halfColors([{ time: 20, name: 'BLUE' }], [1, 9, 17]), [null, null], 'before the first cue nothing is known')
  assert.equal(Time.timeAt(half, 2.5), 21)
  assert.equal(Time.quadAt(half, 21), 2.5)
  assert.equal(Time.quadAt(half, -4), 0)
  assert.equal(Time.quadAt(half, 9999), 40)
}

// ---- the server's stretch of sound
{
  const q = (s: string) => parseSegment(new URLSearchParams(s))
  assert.deepEqual(q('trackId=ab-1&from=2&length=10&tempo=1.01'), { trackId: 'ab-1', from: 2, length: 10, tempo: 1.01 })
  assert.equal(q('trackId=ab&from=0&length=10')!.tempo, 1)
  for (const bad of ['trackId=../x&from=0&length=1', 'trackId=a&from=-1&length=1', 'trackId=a&from=0&length=0', 'trackId=a&from=0&length=1&tempo=1.2', 'trackId=a&from=0', 'trackId=a&from=0&length=99999']) {
    assert.equal(q(bad), null, bad)
  }
  const args = segmentArgs('C:/x y.mp3', { trackId: 'a', from: 1, length: 2, tempo: 1.02 })
  assert.deepEqual(args.slice(args.indexOf('-ss'), args.indexOf('-i') + 2), ['-ss', '1.0000', '-t', '2.0000', '-i', 'C:/x y.mp3'])
  assert.ok(args.includes('atempo=1.020000') && args.includes(String(SEGMENT_RATE)) && args.at(-1) === 'pipe:1', 'nothing is written to disk')
  assert.ok(!segmentArgs('a.wav', { trackId: 'a', from: 0, length: 1, tempo: 1 }).includes('-af'))

  const dir = mkdtempSync(join(tmpdir(), 'pha-fit-'))
  try {
    const audio = join(dir, 'one.wav')
    writeFileSync(audio, '')
    const marked = (contentId: string, path = audio): MarkedTrack => ({ contentId, path, marks: [1, 2, 3, 4], title: contentId, artist: 'A', key: 'Am', bpm: 120 })
    const list = [marked('1'), marked('2', join(dir, 'gone.wav')), marked('3', join(dir, 'data.json'))]
    assert.equal(trackAudioPath(list, '1'), audio)
    for (const id of ['2', '3', '9']) assert.equal(trackAudioPath(list, id), null, id)

    // a marked track is there as soon as it has PHA's grid and plan: nothing is imported or exported for it
    assert.equal(trackForGame(dir, marked('1')), null, 'no grid, no plan')
    mkdirSync(join(dir, 'harm_grid_cache'))
    mkdirSync(join(dir, 'harm_plans'))
    writeFileSync(join(dir, 'harm_grid_cache', '1.json'), JSON.stringify({ grid: [{ time_ms: 25 }, { time_ms: 525 }] }))
    assert.equal(trackForGame(dir, marked('1')), null, 'no plan yet')
    writeFileSync(join(dir, 'harm_plans', '1.json'), JSON.stringify({ plan: { projected_cues: [{ start_seconds: 0.025, color: 'RED', quadrature: 1, state_bits: '100' }] } }))
    const sent = trackForGame(dir, marked('1'))!
    assert.deepEqual(sent.beats, [0.025, 0.525])
    assert.deepEqual(sent.cues, [{ start_seconds: 0.025, color: 'RED' }])
    assert.ok(!('path' in sent), 'the file path stays in the server')
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }

  // every 16th beat, in whole quadratures: 1033 beats have 32 of them
  const beats = Array.from({ length: 1033 }, (_, i) => i / 2)
  assert.equal(Lib.halfGrid(beats).length, 65)
  assert.deepEqual(Lib.halfGrid(beats).slice(0, 3), [0, 8, 16])
  assert.equal(Lib.halfGrid(beats.slice(0, 64)).length, 4, 'the last whole quadrature ends where the next beat would be')
  assert.equal(Lib.halfGrid(beats.slice(0, 65)).length, 5)
}

// ---- the decoded sound against Rekordbox's waveform: a sound that comes early or late is measured
{
  const rate = 8000
  const seconds = 20
  // a low burst every half second, of uneven loudness so it cannot be matched a beat off
  const burst = (t: number) => {
    const beat = Math.floor(t * 2)
    const into = t - beat / 2
    return into >= 0 && into < 0.08 ? Math.sin(2 * Math.PI * 60 * into) * (0.3 + ((beat * 7) % 5) / 8) : 0
  }
  const low = Float32Array.from({ length: seconds * Align.DETAIL_HZ }, (_, i) => {
    let sum = 0
    for (let k = 0; k < 20; k++) sum += burst((i - 0.5 + k / 20) / Align.DETAIL_HZ) ** 2
    return 200 * Math.sqrt(sum / 20)
  })
  for (const shift of [-0.025, 0, 0.018]) {
    const sound = Float32Array.from({ length: seconds * rate }, (_, i) => burst(i / rate - shift))
    const decoded = { sound, rate, from: 0, tempo: 1 }
    const lag = Align.lagAt(decoded, low, 10)
    assert.ok(lag !== null && Math.abs(lag - shift) <= 0.004, `shift ${shift}: read ${lag}`)
    const whole = Align.align(decoded, low, [6, 10, 14], 0.5)
    assert.ok(Math.abs(whole.lag - shift) <= 0.004 && whole.spread <= 0.005)
  }
  assert.equal(Align.align({ sound: new Float32Array(seconds * rate), rate, from: 0, tempo: 1 }, low, [10], -0.025).lag, -0.025, 'silence: the known delay')
}

// ---- the mixes of a game
void (async () => {
  const tracks = control.rondas.slice(0, 6).map((c, i) => ({ id: `t${i}`, bpm: 120 + i, game: E.track(c.A.sec, c.A.col, c.A.b) })) as unknown as Lib.FitTrack[]
  assert.equal(Rounds.candidates([{ bpm: 120 }, { bpm: 124 }, { bpm: 140 }]).length, 6, 'BPM within 6 % only')
  const seeded = (seed: number) => () => (seed = (seed * 48271) % 2147483647) / 2147483647
  const mixes = await Rounds.buildRounds(tracks, seeded(7), () => Promise.resolve())
  assert.ok(mixes.length > 0 && mixes.length <= Rounds.MIXES)
  assert.ok(mixes.every((m) => m.a !== m.b && m.ronda.top.e.total >= Rounds.MIN_BEST), 'two different tracks, best 75 or more')
  assert.equal(new Set(mixes.map((m) => `${m.a.id} ${m.b.id} ${m.ronda.que}`)).size, mixes.length, 'no mix twice')
  assert.deepEqual(await Rounds.buildRounds([tracks[0]!], seeded(1), () => Promise.resolve()), [])
  assert.deepEqual(await Rounds.buildRounds([], seeded(1), () => Promise.resolve()), [])
  console.log(`fitFragmentsScreen.test: OK (${rounds.length} rounds, ${mixes.length} mixes, ${mains} Main loops)`)
})().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})
