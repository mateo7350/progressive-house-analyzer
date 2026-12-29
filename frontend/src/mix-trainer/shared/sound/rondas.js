// RONDAS de los juegos «¿Que cambio?» y «¿Que suena?»: que suena en cada una, y el equipo que lo hace sonar.
// No toca la pantalla, el teclado ni el disco. La memoria (H) la guarda quien lo usa.
import { PARTES, TIPOS, NIVEL, PUNTAS, tema, arma, parche, puntas, fuerza, nivela, cambio, enZona, suma } from './motorSonido.js'
// ============ RONDAS: que suena en cada ronda de los dos juegos. No toca la pantalla ni el teclado. ============
const TOTAL = 10 // rondas por partida
const NOTA = 2.4 // cuanto tiene que cambiar lo que se oye para que una ronda valga
const EN = 0.75 // que parte de la energia tiene que caer en la zona del elemento
const PESO = { kick: 0.35, bajo: 0.5, clap: 0.8 } // los mas faciles salen menos como respuesta
const SONIDOS = ['pluck', 'bajo', 'pad']
const PERILLAS_4 = ['det', 'cut', 'va', 'vr'],
  PERILLAS_8 = ['det', 'la', 'cut', 'res', 'fa', 'fd', 'va', 'vr']
const unoDe = (l) => l[Math.floor(Math.random() * l.length)],
  mezclar = (l) =>
    l
      .map((x) => [Math.random(), x])
      .sort((a, b) => a[0] - b[0])
      .map((x) => x[1])

// las cuentas van en pedacitos: entre una y otra la pantalla puede moverse y responder
const aire = () => new Promise((r) => setTimeout(r))

// Lo que los juegos recuerdan entre rondas (y entre dias): que tipos ya sonaron, como fue el ultimo loop y que se fallo.
const memoriaNueva = () => ({ vistos: {}, ultimo: null, cuenta: 0, volvio: false, vuelve: { partes: [], perillas: [] } })

// Un loop nuevo: ningun tipo de sonido vuelve hasta que haya pasado la mitad de los demas, y dos seguidos no comparten tempo ni ritmos.
function nuevoLoop(H) {
  const evita = {}
  for (const p of PARTES) evita[p] = (H.vistos[p] || []).slice(-Math.floor(TIPOS[p].length / 2))
  let M
  do M = tema(1 + Math.floor(Math.random() * 2e9), evita)
  while (H.ultimo && (M.rit === H.ultimo.rit || M.rp === H.ultimo.rp || M.bpm === H.ultimo.bpm))
  for (const p of PARTES) H.vistos[p] = (H.vistos[p] || []).concat(M.tip[p]).slice(-40)
  H.ultimo = { rit: M.rit, rp: M.rp, bpm: M.bpm }
  return M
}

// Las ocho partes de un loop, cada una por separado. g: su volumen en la mezcla. solo: su volumen cuando suena sola. zona: cuanta energia cae en su zona.
async function partesDe(M) {
  const bufs = {},
    g = {},
    solo = {},
    zona = {}
  const hace = async (p) => {
      const b = await arma(M, p)
      await aire()
      bufs[p] = b
      zona[p] = enZona(p, b)
      await aire()
      g[p] = nivela(b, NIVEL[p], 0.8)
      await aire()
      solo[p] = nivela(b, -19, 0.85)
    },
    van = []
  for (const p of PARTES) {
    await aire()
    van.push(hace(p))
  } // se largan de a una, pero se cocinan todas a la vez
  await Promise.all(van)
  return { bufs, g, solo, zona, lt: M.lt }
}
// cuanto hay que bajar todo para que la mezcla no sature
function resguardo(x, partes) {
  let pico = 0
  for (const c of [0, 1]) {
    const L = partes.map((p) => [x.bufs[p].getChannelData(c), x.g[p]]),
      n = L[0][0].length
    for (let i = 0; i < n; i++) {
      let y = 0
      for (const [b, g] of L) y += b[i] * g
      if (Math.abs(y) > pico) pico = Math.abs(y)
    }
  }
  return Math.min(1, 0.95 / pico)
}
const volumenes = (x, partes, e) => Object.fromEntries(PARTES.map((p) => [p, partes.includes(p) ? x.g[p] * e : 0]))

// Que se pregunta. Lo fallado vuelve unas rondas despues, pero nunca dos veces seguidas ni en orden fijo: si no, se adivina sin escuchar.
function elige(H, modo, ops) {
  const v = H.vuelve[modo],
    i = v.findIndex((x) => x.en <= H.cuenta && ops.includes(x.k))
  if (i >= 0 && !H.volvio && Math.random() < 0.6) {
    H.volvio = true
    return v.splice(i, 1)[0].k
  }
  H.volvio = false
  let t = 0
  const w = ops.map((k) => (t += PESO[k] || 1)),
    r = Math.random() * t
  return ops[w.findIndex((x) => r < x)]
}
function anotaFallo(H, modo, k) {
  if (!H.vuelve[modo].some((x) => x.k === k)) H.vuelve[modo].push({ k, en: H.cuenta + 2 })
}

// «¿Que cambio?», las partes: A y B son la misma mezcla, y a una de las dos le falta la parte k.
async function rondaPartes(H) {
  H.cuenta++
  const k = elige(H, 'partes', PARTES)
  for (let v = 0; ; v++) {
    const M = nuevoLoop(H),
      otras = PARTES.filter((p) => p !== k),
      fuera = mezclar(otras.filter((p) => p !== 'kick' && p !== 'bajo')).slice(0, Math.floor(Math.random() * 3)),
      base = otras.filter((p) => !fuera.includes(p)),
      enB = Math.random() < 0.5
    const x = await partesDe(M),
      sin = suma(base.map((p) => [x.bufs[p], x.g[p]])),
      una = suma([[x.bufs[k], 1]])
    let d = 0
    for (let i = 0; i < 5; i++) {
      await aire()
      if (i) x.g[k] *= 1.19
      d = cambio(
        sin,
        sin.map((y, n) => y + una[n] * x.g[k]),
      )
      if (d >= NOTA) break
    }
    if ((d < NOTA || base.concat(k).some((p) => x.zona[p] < EN)) && v < 5) continue
    await aire()
    const e = resguardo(x, base.concat(k)),
      con = volumenes(x, base.concat(k), e),
      falta = volumenes(x, base, e)
    return { ...x, k, enB, d, ab: enB ? [falta, con] : [con, falta] }
  }
}

// «¿Que cambio?», las perillas: el mismo sonido con una sola perilla en dos posiciones.
const suenaPerillas = (M, son, P, o) => arma(M, '', { son, P, o })
function volumenPar(a, b) {
  const f = [a, b].map(fuerza)
  return Math.min(0.62 / Math.max(f[0][0], f[1][0]), Math.pow(10, (-17 - Math.max(f[0][1], f[1][1])) / 20))
}
async function rondaPerillas(H, ops) {
  H.cuenta++
  const k = elige(H, 'perillas', ops)
  let mejor = null
  for (let v = 0; v < 5; v++) {
    const M = nuevoLoop(H),
      son = unoDe(k === 'res' ? ['pluck', 'bajo'] : SONIDOS),
      { o, P } = parche(son, Math.random),
      [lo, hi] = puntas(k, Math.random),
      sube = Math.random() < 0.5,
      va = sube ? lo : hi,
      vb = sube ? hi : lo,
      PA = { ...P, [k]: va }
    await aire()
    const pa = suenaPerillas(M, son, PA, o)
    await aire()
    const [a, b] = await Promise.all([pa, suenaPerillas(M, son, { ...PA, [k]: vb }, o)])
    await aire()
    const g = volumenPar(a, b)
    await aire()
    const d = cambio(suma([[a, g]]), suma([[b, g]])),
      z = Math.min(enZona(son, a), enZona(son, b)),
      nota = (z >= EN ? 9 : 0) + d
    if (!mejor || nota > mejor.nota)
      mejor = { nota, k, son, M, PA, o, sube, va, vb, g, d, z, lt: M.lt, bufs: { a, b }, ab: [{ a: g }, { b: g }] }
    if (d >= NOTA && z >= EN) break
  }
  return mejor
}
// lo que habria hecho la perilla que se eligio mal, partiendo del mismo sonido A
async function habriaHecho(r, k) {
  const [lo, hi] = PUNTAS[k],
    de = r.PA[k],
    a = hi - de > de - lo ? hi : lo
  return { de, a, buf: await suenaPerillas(r.M, r.son, { ...r.PA, [k]: a }, r.o) }
}

// «¿Que suena?»: una mezcla con entre min y max partes. Cada parte que suena tiene que notarse: si al sacarla no cambia nada, se la sube o se arma otra.
async function rondaElementos(H, [min, max]) {
  H.cuenta++
  for (let v = 0; ; v++) {
    const n = min + Math.floor(Math.random() * (max - min + 1)),
      suenan = mezclar(PARTES).slice(0, n),
      M = nuevoLoop(H),
      x = await partesDe(M),
      una = {},
      nota = {}
    for (const p of suenan) {
      await aire()
      una[p] = suma([[x.bufs[p], 1]])
    }
    let mal = true
    for (let i = 0; i < 4 && mal; i++) {
      await aire()
      const todo = suma(suenan.map((p) => [x.bufs[p], x.g[p]]))
      mal = false
      for (const p of suenan) {
        await aire()
        const g = x.g[p],
          u = una[p]
        nota[p] = cambio(
          todo,
          todo.map((y, j) => y - u[j] * g),
        )
        if (nota[p] < NOTA) {
          mal = true
          if (i < 3) x.g[p] *= 1.25
        }
      }
    }
    if ((mal || suenan.some((p) => x.zona[p] < EN)) && v < 5) continue
    await aire()
    return { ...x, suenan: PARTES.filter((p) => suenan.includes(p)), nota, vol: volumenes(x, suenan, resguardo(x, suenan)) }
  }
}

// ============ EQUIPO: hace sonar una ronda. Todas las pistas arrancan juntas y quedan sonando; pasar de una mezcla a otra es subir y bajar volumenes, en el acto y sin cortes. ============
class Equipo {
  constructor() {
    this.c = new AudioContext()
    this.v = {}
    this.t0 = 0
    this.lt = 4
  }
  pone(bufs, vol, lt) {
    this.calla()
    this.lt = lt
    this.t0 = this.c.currentTime + 0.05
    this.v = {}
    for (const k in bufs) this.suma(k, bufs[k], vol[k] || 0)
  }
  suma(k, b, g) {
    const s = this.c.createBufferSource(),
      n = this.c.createGain()
    s.buffer = b
    s.loop = true
    n.gain.value = g
    s.connect(n)
    n.connect(this.c.destination)
    const ya = this.c.currentTime + 0.01
    if (ya > this.t0) s.start(ya, (ya - this.t0) % this.lt)
    else s.start(this.t0)
    this.v[k] = [s, n]
  }
  // sin t: ya. Con t: justo antes de ese momento, para que el primer golpe del loop siguiente ya sea de la otra mezcla
  mezcla(vol, t) {
    const ya = this.c.currentTime
    for (const k in this.v) {
      const g = this.v[k][1].gain
      if (!t) g.cancelScheduledValues(0)
      g.setTargetAtTime(vol[k] || 0, t ? Math.max(ya, t - 0.012) : ya, 0.003)
    }
  }
  calla() {
    const t = this.c.currentTime
    for (const k in this.v) {
      const [s, n] = this.v[k]
      n.gain.cancelScheduledValues(0)
      n.gain.setTargetAtTime(0, t, 0.008)
      s.stop(t + 0.06)
    }
    this.v = {}
  }
  get pos() {
    return Math.max(0, this.c.currentTime - this.t0)
  }
}

export {
  TOTAL,
  NOTA,
  EN,
  PERILLAS_4,
  PERILLAS_8,
  memoriaNueva,
  nuevoLoop,
  partesDe,
  elige,
  anotaFallo,
  rondaPartes,
  rondaPerillas,
  habriaHecho,
  rondaElementos,
  suenaPerillas,
  volumenPar,
  Equipo,
}
