/** Todo va en medias cuadraturas (1 = 16 pulsos), contadas desde el comienzo de la grilla del track. */
export type Energia = 'bajar' | 'mantener' | 'subir'
/** Los colores de PHA. 'neutro' es el verde; 'voz', el rosa. */
export type Color = 'rojo' | 'naranja' | 'amarillo' | 'celeste' | 'azul' | 'violeta' | 'neutro' | 'voz'
/** Que alto ocupan el azul, el naranja y el blanco en el waveform general, de 0 a 1. */
export type Bandas = [azul: number, naranja: number, blanco: number]
export interface Cambio { h: number; f: number; claro: boolean; d: Bandas }
export interface TrackJuego { sec: number[]; col: (Color | null)[]; b: Bandas[]; fin: number; cortes: number[]; leves: number[] }
/** Un fragmento: de `de` a `a`. `s`: la seccion (0 Intro, 1 Build Up, 2 Main, 3 Build Down, 4 Outro). */
export interface Pieza { de: number; a: number; n: number; s: number }
/** Un tramo tal como suena: `t` es su lugar en la mezcla y `x` lo que agrega el loop, que repite las ultimas `l` antes de `q`. */
export interface Tramo { i: number; de: number; a: number; n: number; t: number; x: number; l: number; q: number; corte: boolean; s: number; pide?: number }
export type Tramos = Tramo[] & { dura: number }
export interface LoopEn { q: number; l: number; pide?: number }
export interface Mezcla { d: number; p: number; c?: number; s?: number; la: LoopEn[] | Record<number, number>; lb: LoopEn[] | Record<number, number>; k?: number; ch?: { A: boolean; i: number }[] }
export interface Puntos { intencion: number; encastre: number; colores: number; loops: number }
export interface Falla { quien: 'A' | 'B'; i: number; por: 'main' | 'manda' | 'voz' | 'largo'; pide?: number }
export interface Evaluacion {
  total: number; pt: Puntos
  /** Cuanto se corrio B, en pulsos, por loops de 4 u 8. */
  k: number
  /** Cuanto despues (+) o antes (-) que A llega B a la union. null: no se juntan. */
  d: number | null
  sola: boolean; hizo: Energia | ''
  ev: { h: number; a: boolean; b: boolean; v: number }[]
  /** Por media cuadratura: 1 van bien, .8 riesgo bajo, 0 chocan, null no se sabe. */
  col: (number | null)[]
  fallas: Falla[]; enMain: boolean; largo: number; ta: Tramos; tb: Tramos; ua: number | null
}
export interface Ronda { A: TrackJuego; B: TrackJuego; pa: Pieza[]; pb: Pieza[]; que: Energia; top: { m: Mezcla; e: Evaluacion; n: number; vale: number } }
/** Lo marcado: pivot de A, pivot de B, play (en A) y cierre (en B). */
export interface Marcas { pa: number; pb: number; p: number; c: number }
export interface Correccion { v: number; va: number; ok: boolean; por: '' | 'fin' | 'corta' | 'larga' | 'nada' }
export interface Marcado { de: number; a: number }
export type Error = { ps: Pieza[]; corte: number[] } | { ps: Pieza[]; junto: number[] } | { ps: Pieza[]; u: Marcado; di: number; da: number }
export interface Revision { bien: Pieza[]; mal: Error[]; falta: Pieza[]; sobra: Marcado[] }
export interface Bloque { id: string; esA: boolean; i: number; de: number; a: number; n: number; s: number; post: boolean }
export interface Match { a: Bloque[]; b: Bloque[]; ok: boolean; toca: boolean }
export interface Arreglo { tw: Tramos; tb: Tramos; w0: number; off: number; en: number; sale: number; ua: number | null; ub: number; W: number; union: number; hasta: number }

export const SECC: readonly string[]
export const RUEDA: readonly Color[]
export const UNION: Record<Energia, [seccionDeA: number, seccionDeB: number]>
export const PESOS: Puntos
export const MINIMO: number
export const MAXIMO: number
export function bandasDe(p: { n: number; low: ArrayLike<number>; mid: ArrayLike<number>; high: ArrayLike<number> }, bordes: number[], peso: { low: number; mid: number; high: number }, gana: number): Bandas[]
export function cambiosDe(b: Bandas[]): Cambio[]
export function track(sec: number[], col: (Color | null)[], b: Bandas[]): TrackJuego
export function piezas(t: TrackJuego): Pieza[]
export function juntos(a: Color | null, b: Color | null): number | null
export function armaRonda(A: TrackJuego, B: TrackJuego, que: Energia): Ronda | null
export function mejor(A: TrackJuego, B: TrackJuego, pa: Pieza[], pb: Pieza[], que: Energia, conLoops?: boolean): Ronda['top'] | null
export function evalua(A: TrackJuego, B: TrackJuego, pa: Pieza[], pb: Pieza[], que: Energia, m: Mezcla, minimo?: number): Evaluacion | null
export function unCambio(A: TrackJuego, B: TrackJuego, pa: Pieza[], pb: Pieza[], que: Energia, m: Mezcla): { que: 'k' | 'p' | 'c' | 'la' | 'lb'; m: Mezcla; v: number | [number, number | LoopEn]; e: Evaluacion } | null
export function vaPivot(r: Ronda, esA: boolean): number
export function vanPlay(r: Ronda, f: Pick<Marcas, 'pa' | 'pb'>): number[]
export function vanCierre(r: Ronda, f: Omit<Marcas, 'c'>): number[]
export function porqueNoCierra(r: Ronda, f: Omit<Marcas, 'c'>, c: number): Correccion['por']
export function corrigePlay(r: Ronda, f: Omit<Marcas, 'c'>): Correccion
export function corrigeCierre(r: Ronda, f: Marcas): Correccion
export function zona(r: Ronda, f: Marcas, esA: boolean): [number, number]
export function suenan(r: Ronda, f: Marcas, esA: boolean): Pieza[]
export function revisaFragmentos<M extends Marcado>(r: Ronda, f: Marcas, esA: boolean, U: M[]): Revision
export function cuentaFragmentos(a: Revision, b: Revision): [bien: number, habia: number, deMas: number]
export function queCambia(t: TrackJuego, x: number): { suben: string[]; bajan: string[]; seccion: number }
export function bloques(r: Ronda, f: Marcas, esA: boolean): Bloque[]
export function mezclaDe(r: Ronda, f: Marcas, loops: Record<string, number>): Mezcla
export function casan(r: Ronda, f: Marcas, m: Mezcla, une: { a: string; b: string }[]): Match[]
export function arreglo(r: Ronda, m: Mezcla, otras?: Mezcla[]): Arreglo
export function estira(pz: Pieza[], desde: number, loops: Mezcla['la']): Tramos
export function lugar(tr: Tramos, h: number): number
export function enFila(tr: Tramos, x: number): number
export function cuando(tr: Tramos, x: number): number | null
