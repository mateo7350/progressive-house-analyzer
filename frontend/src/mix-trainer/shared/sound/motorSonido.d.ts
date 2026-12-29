export type Parte = 'kick' | 'clap' | 'hihat' | 'shaker' | 'perc' | 'bajo' | 'pluck' | 'pad'
export type Perilla = 'det' | 'cut' | 'res' | 'fa' | 'fd' | 'va' | 'vr' | 'la'
export type Son = 'pluck' | 'bajo' | 'pad'
/** Las posiciones de las perillas, de 0 a 100. */
export type Posiciones = Record<Perilla | 'amt', number>
export interface Sonido { readonly o: readonly string[]; readonly k?: number; readonly sub?: number }
/** Un loop: tempo, tono, ritmos y timbres. Sale entero de un numero (`sem`). `lt`: lo que dura, en segundos. */
export interface Tema { sem: number; bpm: number; esc: string; raiz: number; lt: number; nf: number; rit: string; rp: string; tip: Record<Parte, string[]>; [mas: string]: unknown }
export const SR: number
export const PAS: number
export const PARTES: readonly Parte[]
export const TIPOS: Readonly<Record<Parte, readonly { n: string }[]>>
export const NIVEL: Readonly<Record<Parte, number>>
export const ZONA: Readonly<Record<Parte, readonly [number, number]>>
export const PUNTAS: Readonly<Record<Perilla, readonly [number, number]>>
export const BASE: Readonly<Record<Son, readonly { o: Sonido; P: Posiciones }[]>>
export function tema(sem: number, evita?: Partial<Record<Parte, string[]>>): Tema
export function arma(M: Tema, parte: Parte | '', solo?: { son: Son; P: Posiciones; o: Sonido }): Promise<AudioBuffer>
export function parche(son: Son, azar: () => number): { o: Sonido; P: Posiciones }
export function puntas(k: Perilla, azar: () => number): [number, number]
/** [pico, volumen percibido en LUFS] */
export function fuerza(b: AudioBuffer): [number, number]
export function nivela(b: AudioBuffer, lufs: number, tope: number): number
export function cambio(a: Float32Array, b: Float32Array): number
export function enZona(p: Parte, b: AudioBuffer): number
export function suma(pistas: readonly (readonly [AudioBuffer, number])[]): Float32Array
