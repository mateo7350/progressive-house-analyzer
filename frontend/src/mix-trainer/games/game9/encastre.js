// LOGICA del juego «Encastrar fragmentos»: donde hay fragmentos, que marcas estan bien, cuanto vale una mezcla y cual es la mejor.
// No toca la pantalla, el sonido, la red ni el disco. Mismos datos, mismo resultado. Se copia tal cual: control.mjs prueba que llego sana.
//
// Todo va en medias cuadraturas: 1 = 16 pulsos.
const SECC = ['Intro', 'Build Up', 'Main', 'Build Down', 'Outro']
const RUEDA = ['rojo', 'naranja', 'amarillo', 'celeste', 'azul', 'violeta'] // vecinos = compatibles, como en «Colores compatibles»
const UNION = { bajar: [4, 1], mantener: [3, 1], subir: [3, 2] } // en la union: que seccion arranca en A, cual en B
const PESOS = { intencion: 40, encastre: 30, colores: 20, loops: 10 }
const MINIMO = 8,
  MAXIMO = 32 // la mezcla dura de 4 a 16 cuadraturas

// t: { sec: [donde empieza cada seccion], fin, cortes: [donde el waveform cambia claro], col: [color] }
// Un fragmento empieza donde sube o baja lo que se ve en el waveform, o donde cambia la seccion.
function piezas(t) {
  const c = [...new Set([0, ...t.sec, ...t.cortes].filter((x) => x < t.fin))].sort((a, b) => a - b)
  return c.map((de, i) => {
    const a = c[i + 1] || t.fin
    let s = 0
    t.sec.forEach((x, j) => {
      if (x <= de) s = j
    })
    return { de, a, n: a - de, s }
  })
}
const pasos = (x, y) => {
  const d = Math.abs(RUEDA.indexOf(x) - RUEDA.indexOf(y))
  return Math.min(d, 6 - d)
}
// dos colores a la vez: 1 van bien, .8 riesgo bajo, 0 chocan, null no se sabe
function juntos(a, b) {
  if (!a || !b) return null
  if (a === 'voz' && b === 'voz') return 0
  if (a === 'voz' || b === 'voz' || a === 'neutro' || b === 'neutro') return 0.8
  return pasos(a, b) <= 1 ? 1 : 0
}

// Los loops: por fragmento ({ 2: 4 } = al terminar el fragmento 2, una vuelta de 4) o por lugar ([{ q, l }] = al llegar a q, una vuelta de l).
// un track desde un punto, estirado con sus loops: que tramo suena en cada momento de la mezcla
function estira(pz, desde, loops) {
  const o = [],
    L = Array.isArray(loops) ? loops.filter((x) => x.l >= 1) : null
  let t = 0
  pz.forEach((p, i) => {
    if (p.a <= desde) return
    let de = Math.max(p.de, desde),
      corte = de === p.de
    const mete = (a, l, pide) => {
      const n = a - de
      o.push({ i, de, a, n, pide, x: l, l: l || 1, q: a, t, corte, s: p.s })
      t += n + l
      de = a
      corte = false
    }
    if (L) {
      for (const y of L.filter((y) => y.q > de && y.q <= p.a && y.q - y.l >= desde).sort((a, b) => a.q - b.q))
        mete(y.q, y.l, y.pide)
      if (de < p.a) mete(p.a, 0)
    } else mete(p.a, loops[i] || 0)
  })
  o.dura = t
  return o
}
const cuando = (tr, x) => {
  for (const p of tr) if (p.de === x && p.corte) return p.t
  return null
}
// que media cuadratura del track suena en el momento h
const lugar = (tr, h) => {
  for (const p of tr)
    if (h >= p.t && h < p.t + p.n + p.x) {
      const k = p.de + h - p.t
      return k < p.q || !p.x ? k : k < p.q + p.x ? p.q - p.l + ((k - p.q) % p.l) : k - p.x
    }
  return -1
}
// en que momento cae un punto del track
const enFila = (tr, x) => {
  for (const p of tr) if (x >= p.de && x < p.de + p.n) return p.t + x - p.de + (p.x && x >= p.q ? p.x : 0)
  return tr.dura
}

// m: { d: desde donde arranca B, p: en que punto de A se le da play, k: a cuantos pulsos de ese punto, la y lb: loops, s: donde sale A, c: o hasta que punto de B suena A }
function evalua(A, B, pa, pb, que, m, minimo = MINIMO) {
  const ta = estira(pa, m.p, m.la),
    tb = estira(pb, m.d, m.lb),
    sale = m.c !== undefined ? Math.min(enFila(tb, m.c), ta.dura) : m.s >= A.fin ? ta.dura : cuando(ta, m.s)
  if (sale === null) return null
  const largo = sale
  if (largo < minimo || largo > MAXIMO || largo > tb.dura) return null
  const union = (q) => {
      const [sa, sb] = UNION[q],
        a = cuando(ta, A.sec[sa]),
        b = cuando(tb, B.sec[sb])
      return { a, b, d: a === null || b === null || a > largo ? null : b - a }
    },
    u = union(que)
  const sola = que === 'mantener' && u.d === 0 && largo - u.a < 2 // se unen bien, pero A sale antes de que suenen juntas
  const intencion = u.d === 0 ? (sola ? 0.5 : 1) : u.d !== null && Math.abs(u.d) <= 2 ? 0.5 : 0
  const ca = new Set(ta.filter((p) => p.corte).map((p) => p.t)),
    cb = new Set(tb.filter((p) => p.corte).map((p) => p.t))
  ca.add(largo)
  const mom = [...new Set([0, largo, ...ca, ...cb].filter((x) => x <= largo))].sort((a, b) => a - b),
    ev = mom.map((h) => ({ h, a: ca.has(h), b: cb.has(h), v: ca.has(h) && cb.has(h) ? 1 : h % 2 ? 0 : 1 / 3 }))
  const encastre = ev.reduce((x, e) => x + e.v, 0) / ev.length
  let sum = 0,
    n = 0
  const col = []
  for (let h = 0; h < largo; h++) {
    const v = juntos(A.col[lugar(ta, h)], B.col[lugar(tb, h)])
    col.push(v)
    if (v !== null) {
      sum += v
      n++
    }
  }
  const colores = n ? sum / n : 0.5,
    corte = u.a === null ? largo : u.a,
    fallas = []
  for (const [tr, t, quien] of [
    [ta, A, 'A'],
    [tb, B, 'B'],
  ])
    for (const p of tr)
      if (p.x && p.t < largo) {
        if (p.s === 2) {
          fallas.push({ quien, i: p.i, por: 'main' })
          continue
        }
        if (quien === 'A' ? p.t < corte : p.t >= corte) fallas.push({ quien, i: p.i, por: 'manda' })
        if (p.pide) fallas.push({ quien, i: p.i, por: 'largo', pide: p.pide })
        if (t.col.slice(p.q - p.l, p.q).includes('voz')) fallas.push({ quien, i: p.i, por: 'voz' })
      }
  // los de 4 u 8 pulsos no estiran una media cuadratura, pero en un Main tampoco van
  for (const x of m.ch || [])
    if ((x.A ? ta : tb).some((p) => p.i === x.i && p.t < largo)) fallas.push({ quien: x.A ? 'A' : 'B', i: x.i, por: 'main' })
  const enMain = fallas.some((x) => x.por === 'main')
  const pt = {
    intencion: intencion * PESOS.intencion,
    encastre: encastre * PESOS.encastre,
    colores: colores * PESOS.colores,
    loops: Math.max(0, 1 - fallas.length / 2) * PESOS.loops,
  }
  if (enMain) {
    pt.loops = 0
    pt.encastre /= 2
  } // lo que se logra loopeando un Main no puede ganarle a una mezcla bien hecha
  if (m.k) {
    pt.intencion /= 2
    pt.encastre = 0
  }
  if (largo < MINIMO) pt.encastre *= largo / MINIMO
  for (const k in pt) pt[k] = Math.round(pt[k])
  const hizo = u.d === 0 ? que : ['bajar', 'mantener', 'subir'].find((q) => union(q).d === 0) || ''
  return {
    total: pt.intencion + pt.encastre + pt.colores + pt.loops,
    pt,
    k: m.k || 0,
    d: u.d,
    sola,
    hizo,
    ev,
    col,
    fallas,
    enMain,
    largo,
    ta,
    tb,
    ua: u.a,
  }
}

const ALARGA = (p) => (p.s === 2 ? [] : [1, 2, 4].filter((x) => x <= p.n)) // una vuelta de 16, 32 o 64 pulsos, como las perillas de «Planificar una mezcla»
// La mejor mezcla posible con dos loops como mucho. La intencion bien hecha vale siempre mas que cualquier otra cosa: se prueban todas las que la cumplen.
function mejor(A, B, pa, pb, que, conLoops = true) {
  const [sa, sb] = UNION[que],
    ua0 = A.sec[sa],
    ds = [0],
    ss = pa
      .map((x) => x.de)
      .filter((x) => x > ua0)
      .concat(A.fin)
  let top = null
  const cs = [[[], []]]
  if (conLoops) {
    const un = []
    pa.forEach((x, i) => {
      if (x.a > ua0 - 20) for (const e of ALARGA(x)) un.push([0, i, e])
    })
    pb.forEach((x, i) => {
      if (x.de < B.sec[sb] + 12) for (const e of ALARGA(x)) un.push([1, i, e])
    })
    un.forEach((u, k) => {
      cs.push([[u], []])
      for (let j = k + 1; j < un.length; j++) if (un[j][0] !== u[0] || un[j][1] !== u[1]) cs.push([[u, un[j]], []])
    })
  }
  for (const [ls] of cs) {
    const la = {},
      lb = {}
    let pre = 0
    for (const [q, i, e] of ls) {
      ;(q ? lb : la)[i] = e
      if (!q && pa[i].de < ua0) pre += e
    }
    for (const d of ds) {
      if (ls.some(([q, i]) => q && pb[i].a <= d)) continue
      let ub = 0
      for (let i = 0; i < pb.length; i++) if (pb[i].de >= d && pb[i].de < B.sec[sb]) ub += pb[i].n + (lb[i] || 0)
      const p = ua0 - ub + pre
      if (p < 0 || p > ua0 || ls.some(([q, i]) => !q && pa[i].a <= p) || (p - pa.find((x) => x.a > p || x.a === A.fin).de) % 2)
        continue
      for (const s of ss) {
        if (s <= p || ls.some(([q, i]) => !q && pa[i].de >= s)) continue
        const m = { d, p, la, lb, s },
          e = evalua(A, B, pa, pb, que, m)
        const vale = e && e.total - 2.5 * ls.length // un loop tiene que ganarse su lugar: si suma menos de 3 puntos, no va
        if (e && (!top || vale > top.vale || (vale === top.vale && ls.length < top.n))) top = { m, e, n: ls.length, vale }
      }
    }
  }
  return top
}
// el cambio unico que mas suma, sobre una mezcla marcada a mano (loops por lugar y cierre sobre B)
function unCambio(A, B, pa, pb, que, m) {
  const base = evalua(A, B, pa, pb, que, m, 2),
    o = []
  let top = null
  if (m.k || (m.ch && m.ch.length)) o.push(['k', { ...m, k: 0, ch: [] }, 0])
  for (let p = Math.max(0, m.p - 16); p <= Math.min(A.fin - 2, m.p + 16); p++) if (p !== m.p) o.push(['p', { ...m, p }, p - m.p])
  for (let c = 2; c <= B.fin; c++) if (c !== m.c) o.push(['c', { ...m, c }, c - m.c])
  for (const [k, pz, de] of [
    ['la', pa, m.p],
    ['lb', pb, 0],
  ]) {
    pz.forEach((x, i) => {
      if (x.a <= de) return
      const hay = m[k].find((y) => y.q === x.a),
        sin = m[k].filter((y) => y.q !== x.a)
      for (const l of [0, ...ALARGA(x)])
        if (l !== (hay ? hay.l : 0)) o.push([k, { ...m, [k]: l ? sin.concat({ q: x.a, l }) : sin }, [i, l]])
    })
    m[k].forEach((y) => {
      if (!pz.some((x) => x.a === y.q)) o.push([k, { ...m, [k]: m[k].filter((z) => z !== y) }, [-1, y]])
    })
  }
  for (const [q, n, v] of o) {
    const e = evalua(A, B, pa, pb, que, n)
    if (e && (!top || e.total > top.e.total)) top = { que: q, m: n, v, e }
  }
  return top && top.e.total - (base ? base.total : 0) >= 3 ? top : null
}

// ============ LOS PASOS: que marca esta bien y donde iba ============
// r, la ronda: { A, B, pa, pb, que, top }. f, lo marcado (medias cuadraturas): { pa, pb, p, c }. esA: true el track A, false el B.
function armaRonda(A, B, que) {
  const pa = piezas(A),
    pb = piezas(B),
    top = mejor(A, B, pa, pb, que)
  return top && { A, B, pa, pb, que, top }
}
// el pivot: lo dicen la energia pedida y las secciones que marco mate
const vaPivot = (r, esA) => (esA ? r.A : r.B).sec[UNION[r.que][esA ? 0 : 1]]
// cuanto se puede alargar un tramo con loops permitidos: nunca en un Main ni sobre una voz
function alargues(r, esA, de, a) {
  let o = new Set([0])
  const t = esA ? r.A : r.B
  for (const p of esA ? r.pa : r.pb)
    if (p.de >= de && p.a <= a) {
      const l = ALARGA(p).filter((x) => !t.col.slice(p.a - x, p.a).includes('voz'))
      o = new Set([...o].flatMap((x) => [x, ...l.map((y) => x + y)]))
    }
  return o
}
// el play esta bien si desde ahi B puede llegar a su pivot justo cuando A llega al suyo. Todos los lugares que valen
function vanPlay(r, f) {
  return [...new Set([...alargues(r, false, 0, f.pb)].map((x) => f.pa - f.pb - x).concat(r.top.m.p))]
    .filter((x) => x >= 0 && x < f.pa)
    .sort((a, b) => a - b)
}
// hasta que punto de B suena A en la mejor mezcla
function cierreDeLaMejor(r) {
  const e = r.top.e
  let o = 0
  for (const y of e.tb)
    for (let x = y.de + 1; x <= y.a; x++) if ((x === y.a ? y.t + y.n + y.x : y.t + x - y.de) <= e.largo) o = Math.max(o, x)
  return o
}
// el cierre esta bien ('') si A sale donde cambia un fragmento, de B o de A, y le alcanza la musica. Si no: 'fin', 'corta', 'larga' o 'nada'
function porqueNoCierra(r, f, c) {
  const n = c - f.pb,
    hay = r.A.fin - f.pa,
    largo = f.pa - f.p + n
  if (n > hay && !alargues(r, true, f.pa, r.A.fin).has(n - hay)) return 'fin'
  if (largo < MINIMO || n < 2) return 'corta'
  if (largo > MAXIMO) return 'larga'
  return n === hay ||
    r.pb.some((p) => p.de === c) ||
    r.pa.some((p) => p.de === f.pa + n) ||
    r.B.leves.includes(c) ||
    (f.p === r.top.m.p && c === cierreDeLaMejor(r))
    ? ''
    : 'nada'
}
function vanCierre(r, f) {
  const o = []
  for (let c = f.pb + 1; c <= r.B.fin; c++) if (!porqueNoCierra(r, f, c) && !r.B.leves.includes(c)) o.push(c)
  return o
}
const cerca = (l, v) => l.reduce((a, x) => (Math.abs(x - v) < Math.abs(a - v) ? x : a))
// lo que marco contra lo que va: { v: lo que puso, va: donde sigue la mezcla, ok, por }
function corrigePlay(r, f) {
  const l = vanPlay(r, f),
    ok = !l.length || l.includes(f.p)
  return { v: f.p, ok, va: ok ? f.p : cerca(l, f.p), por: '' }
}
function corrigeCierre(r, f) {
  const l = vanCierre(r, f),
    por = porqueNoCierra(r, f, f.c),
    ok = !l.length || !por
  return { v: f.c, ok, va: ok ? f.c : cerca(l, f.c), por: ok ? '' : por }
}

// la mezcla que marco: de A, del play a donde sale; de B, del comienzo al cierre. Y los fragmentos que suenan ahi
const zona = (r, f, esA) => (esA ? [f.p, Math.min(r.A.fin, f.pa + f.c - f.pb)] : [0, f.c])
function suenan(r, f, esA) {
  const [z0, z1] = zona(r, f, esA)
  return (esA ? r.pa : r.pb).filter((p) => p.a > z0 && p.de < z1)
}
// los fragmentos que marco, [{ de, a }], contra los de verdad.
// bien: fragmentos bien marcados. mal: { ps, corte } uno que partio, { ps, junto } varios que marco como uno, { ps, u, di, da } con el inicio o el final corridos.
// falta: los que no marco. sobra: los que no son. Un corte en un cambio leve vale. Si viene de antes del play o sigue despues del cierre, vale marcarlo hasta ahi.
function revisaFragmentos(r, f, esA, U) {
  const t = esA ? r.A : r.B,
    [z0, z1] = zona(r, f, esA),
    us = new Set(),
    hechos = new Set(),
    o = { bien: [], mal: [], falta: [], sobra: [] },
    T = suenan(r, f, esA)
  const ini = (p, x) => x === p.de || (p.de < z0 && x === z0),
    fin = (p, x) => x === p.a || (p.a > z1 && x === z1)
  for (const p of T) {
    const c = [U.find((y) => !us.has(y) && ini(p, y.de) && y.a <= p.a)]
    while (c[0] && !fin(p, c[c.length - 1].a)) {
      const u = c[c.length - 1],
        sig = U.find((y) => y.de === u.a && y.a <= p.a)
      if (!sig) c.length = 0
      else c.push(sig)
    }
    if (!c[0]) continue
    c.forEach((y) => us.add(y))
    hechos.add(p)
    const co = c
      .slice(1)
      .map((y) => y.de)
      .filter((x) => !t.leves.includes(x))
    if (co.length) o.mal.push({ ps: [p], corte: co })
    else o.bien.push(p)
  }
  for (const u of U)
    if (!us.has(u)) {
      const q = T.filter((p) => !hechos.has(p) && p.a > u.de && p.de < u.a)
      if (q.length > 1 && ini(q[0], u.de) && fin(q[q.length - 1], u.a)) {
        us.add(u)
        q.forEach((p) => hechos.add(p))
        o.mal.push({ ps: q, junto: q.slice(1).map((p) => p.de) })
      }
    }
  for (const p of T)
    if (!hechos.has(p)) {
      const e = (y) => Math.min(y.a, p.a) - Math.max(y.de, p.de),
        u = U.filter((y) => !us.has(y) && e(y) > 0).sort((a, b) => e(b) - e(a))[0]
      if (!u) {
        o.falta.push(p)
        continue
      }
      us.add(u)
      o.mal.push({ ps: [p], u, di: ini(p, u.de) ? 0 : p.de - u.de, da: fin(p, u.a) ? 0 : p.a - u.a })
    }
  o.sobra = U.filter((y) => !us.has(y) && !(esA ? r.pa : r.pb).some((p) => p.de === y.de && p.a === y.a))
  return o
}
// [bien marcados, cuantos habia, de mas]
function cuentaFragmentos(a, b) {
  const n = (k) => a[k].length + b[k].length
  return [n('bien'), n('bien') + n('falta') + a.mal.concat(b.mal).reduce((x, y) => x + y.ps.length, 0), n('sobra')]
}
// que cambia en x, como se ve: { suben: ['azul'], bajan: ['naranja'], seccion: 2 o -1 }. t.b: lo que devuelve bandasDe
function queCambia(t, x) {
  const med = (a, z, k) => {
      let s = 0
      for (let i = a; i < z; i++) s += t.b[i][k]
      return s / Math.max(1, z - a)
    },
    d = [0, 1, 2].map((k) => med(x, Math.min(t.fin, x + 2), k) - med(Math.max(0, x - 2), x, k)),
    top = Math.max(...d.map(Math.abs))
  const q = d
    .map((v, k) => [v, ['azul', 'naranja', 'blanco'][k]])
    .filter(([v]) => Math.abs(v) >= Math.max(0.03, top * 0.45))
    .sort((a, z) => Math.abs(z[0]) - Math.abs(a[0]))
  return {
    suben: q.filter((y) => y[0] > 0).map((y) => y[1]),
    bajan: q.filter((y) => y[0] < 0).map((y) => y[1]),
    seccion: t.sec.indexOf(x) || -1,
  }
}

// ============ LA MEZCLA: los loops y los matches ============
// la lista para loopear y matchear. No cambia mientras se marca. De A van todos hasta el final: si B loopea, A sigue sonando
function bloques(r, f, esA) {
  const [de, a] = esA ? [f.p, r.A.fin] : [0, f.c],
    pv = esA ? f.pa : f.pb,
    o = []
  ;(esA ? r.pa : r.pb).forEach((p, i) => {
    const x = Math.max(p.de, de),
      y = Math.min(p.a, a)
    if (y > x) o.push({ id: (esA ? 'A' : 'B') + x, esA, i, de: x, a: y, n: y - x, s: p.s, post: x >= pv })
  })
  return o
}
// loops: { [id del bloque]: pulsos }, con 4, 8, 16, 32 o 64. Devuelve la mezcla que entiende evalua()
function mezclaDe(r, f, loops) {
  const la = [],
    lb = [],
    ch = []
  let k = 0
  for (const esA of [true, false])
    for (const b of bloques(r, f, esA)) {
      const v = loops[b.id] || 0
      if (v >= 16) {
        const q = v / 16,
          l = [4, 2, 1].find((x) => x <= Math.min(q, b.n))
        ;(esA ? la : lb).push(l < q ? { q: b.a, l, pide: v } : { q: b.a, l })
      } else if (v) {
        k += (esA ? -1 : 1) * v
        if (b.s === 2) ch.push({ A: esA, i: b.i })
      }
    }
  return { d: 0, p: f.p, c: f.c, la, lb, k, ch }
}
// los matches, [{ a: id de A, b: id de B }]. Los que comparten un fragmento se juntan. ok: arrancan y terminan juntos. toca: al menos suenan juntos
function casan(r, f, m, une) {
  const ta = estira(r.pa, m.p, m.la),
    tb = estira(r.pb, 0, m.lb),
    L = [...bloques(r, f, true), ...bloques(r, f, false)],
    g = []
  for (const u of une) {
    const a = L.find((b) => b.id === u.a),
      b = L.find((x) => x.id === u.b)
    if (!a || !b) continue
    const n = { a: [a], b: [b] }
    for (const x of g.filter((x) => x.a.includes(a) || x.b.includes(b))) {
      n.a.push(...x.a)
      n.b.push(...x.b)
      g.splice(g.indexOf(x), 1)
    }
    n.a = [...new Set(n.a)].sort((x, y) => x.de - y.de)
    n.b = [...new Set(n.b)].sort((x, y) => x.de - y.de)
    g.push(n)
  }
  const tramo = (tr, l) => {
    const q = tr.filter((p) => l.some((b) => p.de >= b.de && p.a <= b.a)),
      u = q[q.length - 1]
    return u ? [q[0].t, u.t + u.n + u.x, l.every((b, i) => !i || l[i - 1].a === b.de)] : [0, 0, false]
  }
  return g.map((x) => {
    const [a0, a1, ca] = tramo(ta, x.a),
      [b0, b1, cb] = tramo(tb, x.b)
    return { ...x, ok: !m.k && ca && cb && a0 === b0 && a1 === b1, toca: a0 < b1 && b0 < a1 }
  })
}
// como se dibuja y como suena una mezcla. otras: las demas que se van a comparar en la misma pantalla (asi A no se mueve al pasar de una a otra).
// tw y tb: los tramos de A y de B, con su lugar t. off: donde entra B. sale: donde se va A. union: donde se juntan. W: el ancho total
function arreglo(r, m, otras = []) {
  const ps = [r.top.m, m, ...otras].map((x) => x.p),
    d = Math.max(0, Math.min(r.A.sec[3] - 8, ...ps)),
    w0 = [...r.pa].reverse().find((p) => p.de <= d).de,
    tw = estira(r.pa, w0, m.la),
    tb = estira(r.pb, m.d, m.lb),
    en = enFila(tw, m.p),
    off = en + (m.k || 0) / 16,
    sale = m.c !== undefined ? Math.min(en + enFila(tb, m.c), tw.dura) : m.s >= r.A.fin ? tw.dura : enFila(tw, m.s),
    [sa, sb] = UNION[r.que],
    ua = cuando(tw, r.A.sec[sa])
  return {
    tw,
    tb,
    w0,
    off,
    en,
    sale,
    ua,
    ub: off + cuando(tb, r.B.sec[sb]),
    W: r.A.fin - w0 + 14,
    union: ua >= off && ua <= sale ? ua : Math.max(off, sale),
    hasta: Math.min(off + tb.dura, Math.max(sale, off) + 4),
  }
}

// ============ DEL WAVEFORM A LOS FRAGMENTOS ============
// que alto ocupa cada color en el waveform general, de 0 a 1, por media cuadratura. p: threeBandPreview, sin tocar.
// bordes: donde empieza cada media cuadratura y donde termina la ultima, como fraccion del track (0 a 1). peso y gana: los de CDJOverview
function bandasDe(p, bordes, peso, gana) {
  const L = [
    [p.low, peso.low],
    [p.mid, peso.mid],
    [p.high, peso.high],
  ]
  return bordes.slice(0, -1).map((b, h) => {
    const a = Math.min(p.n - 1, Math.round(b * p.n)),
      z = Math.max(a + 1, Math.min(p.n, Math.round(bordes[h + 1] * p.n))),
      o = [0, 0, 0]
    for (let i = a; i < z; i++) {
      let tope = 1
      L.forEach(([x, w], k) => {
        const v = Math.min(tope, (x[i] / 255) * w * gana)
        tope -= v
        o[k] += v
      })
    }
    return o.map((v) => v / (z - a))
  })
}
// un track listo para jugar. sec: donde empieza cada seccion (5). col: el color de cada media cuadratura. b: bandasDe
// cortes: donde empieza un fragmento. leves: cambios que valen si se marcan, pero no se piden.
// La seccion que marco mate manda: un cambio a media cuadratura de una seccion, o del final, no arma otro fragmento.
function track(sec, col, b) {
  const c = cambiosDe(b),
    fin = b.length,
    solo = (h) => sec.includes(h) || (sec.every((s) => Math.abs(s - h) > 1) && fin - h > 1),
    cortes = [...new Set(c.filter((x) => x.claro && solo(x.h)).map((x) => x.h))]
  const bajones = b.flatMap((_, h) => (esBajon(b, h) ? [h, h + 1] : [])),
    leves = [...new Set([...c.map((x) => x.h), ...bajones])]
      .filter((h) => !cortes.includes(h) && !sec.includes(h))
      .sort((x, y) => x - y)
  return { sec, col, b, fin, cortes, leves }
}
// ============ FRAGMENTOS POR EL WAVEFORM: donde sube o baja lo que se ve, azul (graves), naranja (medios) o blanco (agudos) ============
// b: por cada media cuadratura, [azul, naranja, blanco] = que alto ocupa cada color, de 0 a 1 de la altura del waveform
const CLARO = 0.11,
  LEVE = 0.05
const alto = (x) => x[0] + x[1] + x[2]
// un bajon de media cuadratura (el kick que se va un ratito) no parte un fragmento: hace falta que el cambio dure 1 cuadratura
const esBajon = (b, h) => h > 0 && h < b.length - 1 && alto(b[h]) < Math.min(alto(b[h - 1]), alto(b[h + 1])) - CLARO
const sinBajones = (b) =>
  b.map((x, h) => (h && h < b.length - 1 ? x.map((v, k) => [b[h - 1][k], v, b[h + 1][k]].sort((p, q) => p - q)[1]) : x))
function cambiosDe(crudo) {
  const b = sinBajones(crudo),
    n = b.length,
    med = (a, z, k) => {
      let s = 0
      for (let i = a; i < z; i++) s += b[i][k]
      return s / Math.max(1, z - a)
    }
  // cuanto cambia cada color entre la cuadratura de antes y la de despues
  const d = Array.from({ length: n }, (_, h) =>
    h < 1 || h >= n - 1 ? [0, 0, 0] : [0, 1, 2].map((k) => med(h, Math.min(n, h + 2), k) - med(Math.max(0, h - 2), h, k)),
  )
  const f = d.map((x) => Math.max(Math.abs(x[0]), Math.abs(x[1]), Math.abs(x[2]), Math.abs(x[0] + x[1] + x[2]) * 0.8)),
    o = []
  // en cada subida o bajada se queda el punto donde mas cambia; dos fragmentos nunca estan a menos de 1 cuadratura
  const orden = f
    .map((x, h) => [x, h])
    .filter((x) => x[0] >= LEVE)
    .sort((a, z) => z[0] - a[0] || (a[1] % 2) - (z[1] % 2))
  for (const [x, h] of orden) if (!o.some((y) => Math.abs(y.h - h) < 2)) o.push({ h, f: x, claro: x >= CLARO, d: d[h] })
  // si justo antes del cambio hay un bajon, el fragmento nuevo arranca cuando el bajon termina
  return o.map((x) => (esBajon(crudo, x.h) ? { ...x, h: x.h + 1 } : x)).sort((a, z) => a.h - z.h)
}

export {
  SECC,
  RUEDA,
  UNION,
  PESOS,
  MINIMO,
  MAXIMO,
  bandasDe,
  cambiosDe,
  track,
  piezas,
  juntos,
  armaRonda,
  mejor,
  evalua,
  unCambio,
  vaPivot,
  vanPlay,
  vanCierre,
  porqueNoCierra,
  corrigePlay,
  corrigeCierre,
  zona,
  suenan,
  revisaFragmentos,
  cuentaFragmentos,
  queCambia,
  bloques,
  mezclaDe,
  casan,
  arreglo,
  estira,
  lugar,
  enFila,
  cuando,
}
