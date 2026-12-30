// Prueba de que la logica llego sana. En la terminal, desde la carpeta de este archivo: node control.mjs ./logica/encastre.js
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
const codigo = readFileSync(resolve(process.argv[2] ?? './logica/encastre.js'))
const E = await import(`data:text/javascript;base64,${codigo.toString('base64')}`)
const { rondas, capturas, tracks } = JSON.parse(readFileSync(new URL('./control.json', import.meta.url)))
// el mismo contenido, sin importar el orden de las claves
const orden = (x) => (Array.isArray(x) ? x.map(orden) : x && typeof x === 'object' ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, orden(x[k])])) : x)
const texto = (x) => JSON.stringify(orden(JSON.parse(JSON.stringify(x ?? null))))
let mal = 0
const ve = (que, sale, espera) => { if (texto(sale) !== texto(espera)) { mal++; if (mal <= 8) console.log(`${que}\n  sale:   ${texto(sale).slice(0, 160)}\n  espera: ${texto(espera).slice(0, 160)}`) } }
rondas.forEach((c, n) => {
  const r = E.armaRonda(E.track(c.A.sec, c.A.col, c.A.b), E.track(c.B.sec, c.B.col, c.B.b), c.que), f = { ...c.f }, x = c.espera, d = (k) => `ronda ${n + 1}, ${k}`
  ve(d('cortes de A'), r.A.cortes, x.cortesA); ve(d('cortes de B'), r.B.cortes, x.cortesB)
  ve(d('la mejor'), { total: r.top.e.total, m: r.top.m }, x.mejor)
  ve(d('pivots'), [E.vaPivot(r, true), E.vaPivot(r, false)], [f.pa, f.pb])
  const p = E.corrigePlay(r, f); ve(d('play'), p, x.play); f.p = p.va
  const k = E.corrigeCierre(r, f); ve(d('cierre'), k, x.cierre); f.c = k.va
  ve(d('fragmentos'), E.cuentaFragmentos(E.revisaFragmentos(r, f, true, c.marcas.A), E.revisaFragmentos(r, f, false, c.marcas.B)), x.cuenta)
  const m = E.mezclaDe(r, f, c.loops), e = E.evalua(r.A, r.B, r.pa, r.pb, r.que, m, 2); ve(d('puntaje'), e && { total: e.total, ...e.pt }, x.nota)
  const u = E.unCambio(r.A, r.B, r.pa, r.pb, r.que, m); ve(d('un solo cambio'), u && { que: u.que, v: u.v, total: u.e.total }, x.cambio)
  ve(d('matches'), E.casan(r, f, m, c.une).map((g) => [g.a.map((b) => b.id), g.b.map((b) => b.id), g.ok, g.toca]), x.matches)
})
for (const w of capturas) ve(`fragmentos de ${w.track}`, E.cambiosDe(w.b).map((y) => [y.h, y.claro]), w.cambios)
for (const w of tracks) { const t = E.track(w.sec, w.b.map(() => 'rojo'), w.b); ve(`track ${w.track}`, { cortes: t.cortes, leves: t.leves, largos: E.piezas(t).map((p) => p.n) }, w.espera) }
console.log(mal ? `MAL: ${mal} diferencias` : `BIEN: ${rondas.length} rondas y ${capturas.length + tracks.length} waveforms coinciden`)
process.exit(mal ? 1 : 0)
