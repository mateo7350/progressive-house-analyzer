// Pure logic pulled out of DiscoverView.tsx so it is testable without rendering (same convention as
// prepare/reviewLogic.ts) - never imports React/JSX, so a plain node + assert test can import it directly.
import type { DiscoveryResult, PricingStatus } from './discoveryProvider'
import { T } from '../texts'

/** 2026-10-07: "Import Downloaded File" is offered for every pricing status now (it never downloads anything
 * itself - always a manual file picker, same for a paid release as for FREE_NYP). Only this label, on the
 * button that takes the user TO Bandcamp, still varies by price: the "(set $0)" hint only makes sense for a
 * release that can actually be set to $0. */
export function openInBandcampLabel(pricingStatus: PricingStatus, opened: boolean): string {
  if (opened) return T.discover.discoverViewLogic.abiertoEnBandcampAbrirDe
  return pricingStatus === 'FREE_NYP' ? T.discover.discoverViewLogic.bajarloAManoEnBandcamp : T.discover.discoverViewLogic.abrirEnBandcamp
}

/** The one field takes a link or words. A Bandcamp link typed without «https://» is still a link. */
export function asBandcampLink(text: string): string | null {
  const value = text.trim()
  if (/^https?:\/\//i.test(value)) return value
  if (/^\S+\.bandcamp\.com(\/\S*)?$/i.test(value) || /^www\.\S+$/i.test(value)) return T.discover.discoverViewLogic.conHttps(value)
  return null
}

const plain = (s: string): string => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim()

/** What the words ask Bandcamp for. The name of one of its genres («rock», «electrónica») asks for that genre;
 *  «electrónica: progressive» looks for «progressive» inside it; anything else is looked for in all of them. */
export function parseQuery(text: string): { tag: string; keyword: string } {
  const [head = '', ...rest] = text.split(':')
  const name = plain(head)
  const inside = rest.join(':').trim()
  if (name === plain(T.discover.discoverView.todosLosGeneros)) return { tag: 'all', keyword: inside }
  const genre = Object.entries(T.discover.discoverView.generos).find(([value, label]) => name === plain(label) || name === value)
  return genre ? { tag: genre[0], keyword: inside } : { tag: 'all', keyword: text.trim() }
}

export function priceText({ pricing }: DiscoveryResult): string {
  const t = T.discover.discoverView
  if (pricing.status === 'FREE_NYP') return t.aVoluntad
  const amount = pricing.minimumPrice
  if (pricing.status === 'UNKNOWN' || amount == null) return t.sinPrecio
  const currency = pricing.currency ?? 'USD'
  const figure = Number.isInteger(amount) ? String(amount) : amount.toFixed(2)
  return pricing.status === 'FIXED_PRICE' ? t.precio(currency, figure) : t.desde(currency, figure)
}

/** «1:58» */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** «De hoy a las 15:20» */
export function listTime(at: number, now: number = Date.now()): string {
  const when = new Date(at)
  const two = (n: number): string => String(n).padStart(2, '0')
  const time = `${two(when.getHours())}:${two(when.getMinutes())}`
  return when.toDateString() === new Date(now).toDateString()
    ? T.discover.discoverView.deHoy(time)
    : T.discover.discoverView.delDia(`${two(when.getDate())}/${two(when.getMonth() + 1)}`, time)
}
