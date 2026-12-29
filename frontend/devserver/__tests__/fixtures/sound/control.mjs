// Prueba de que el motor llego sano. En la terminal, desde la carpeta de este archivo: node control.mjs ./sonido/motorSonido.js
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
const codigo = readFileSync(resolve(process.argv[2] ?? './sonido/motorSonido.js'))
const { tema } = await import(`data:text/javascript;base64,${codigo.toString('base64')}`)
const r6 = (x) => typeof x === 'number' ? Math.round(x * 1e6) / 1e6 : Array.isArray(x) ? x.map(r6) : x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).filter(([, v]) => typeof v !== 'function').map(([k, v]) => [k, r6(v)])) : x
const cerca = (a, b, d, malos) => { if (typeof a === 'number' && typeof b === 'number') { if (Math.abs(a - b) > 2e-6 * Math.max(1, Math.abs(a))) malos.push(`${d}: ${a} / ${b}`) } else if (a && b && typeof a === 'object' && typeof b === 'object') { for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) cerca(a[k], b[k], `${d}.${k}`, malos) } else if (a !== b && !(a == null && b == null)) malos.push(`${d}: ${a} / ${b}`) }
const { temas } = JSON.parse(readFileSync(new URL('./control.json', import.meta.url)))
let mal = 0
for (const t of temas) { const malos = []; cerca(t, JSON.parse(JSON.stringify(r6(tema(t.sem)))), `tema ${t.sem}`, malos); if (malos.length) { mal++; console.log(malos.slice(0, 5).join('\n')) } }
console.log(mal ? `MAL: ${mal} de ${temas.length} loops no coinciden` : `BIEN: ${temas.length} loops coinciden`)
process.exit(mal ? 1 : 0)
