import type { Parte, Perilla, Posiciones, Son, Sonido, Tema } from './motorSonido.js'
export const TOTAL: number
export const NOTA: number
export const EN: number
export const PERILLAS_4: readonly Perilla[]
export const PERILLAS_8: readonly Perilla[]
/** Lo que los juegos recuerdan entre rondas y entre dias. Es JSON puro: se guarda tal cual. */
export interface Memoria {
  vistos: Partial<Record<Parte, string[]>>
  ultimo: { rit: string; rp: string; bpm: number } | null
  cuenta: number
  volvio: boolean
  vuelve: { partes: { k: Parte; en: number }[]; perillas: { k: Perilla; en: number }[] }
}
export type Volumenes = Partial<Record<string, number>>
export interface Partes { bufs: Record<Parte, AudioBuffer>; g: Record<Parte, number>; solo: Record<Parte, number>; zona: Record<Parte, number>; lt: number }
export interface RondaPartes extends Partes { k: Parte; enB: boolean; d: number; ab: [Volumenes, Volumenes] }
export interface RondaPerillas { k: Perilla; son: Son; M: Tema; PA: Posiciones; o: Sonido; sube: boolean; va: number; vb: number; g: number; d: number; z: number; nota: number; lt: number; bufs: { a: AudioBuffer; b: AudioBuffer }; ab: [Volumenes, Volumenes] }
export interface RondaElementos extends Partes { suenan: Parte[]; nota: Partial<Record<Parte, number>>; vol: Volumenes }
export function memoriaNueva(): Memoria
export function nuevoLoop(H: Memoria): Tema
export function partesDe(M: Tema): Promise<Partes>
export function elige<K extends Parte | Perilla>(H: Memoria, modo: 'partes' | 'perillas', ops: readonly K[]): K
export function anotaFallo(H: Memoria, modo: 'partes' | 'perillas', k: Parte | Perilla): void
export function rondaPartes(H: Memoria): Promise<RondaPartes>
export function rondaPerillas(H: Memoria, ops: readonly Perilla[]): Promise<RondaPerillas>
export function habriaHecho(r: RondaPerillas, k: Perilla): Promise<{ de: number; a: number; buf: AudioBuffer }>
export function rondaElementos(H: Memoria, cuantas: readonly [number, number]): Promise<RondaElementos>
export function suenaPerillas(M: Tema, son: Son, P: Posiciones, o: Sonido): Promise<AudioBuffer>
export function volumenPar(a: AudioBuffer, b: AudioBuffer): number
/** Un AudioContext y las pistas de la ronda, todas en marcha. Se crea con el primer clic y se cierra al salir del juego. */
export class Equipo {
  c: AudioContext
  t0: number
  lt: number
  pone(bufs: Record<string, AudioBuffer>, vol: Volumenes, lt: number): void
  suma(k: string, b: AudioBuffer, g: number): void
  mezcla(vol: Volumenes, t?: number): void
  calla(): void
  get pos(): number
}
