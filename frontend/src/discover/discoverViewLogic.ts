// Pure logic pulled out of DiscoverView.tsx so it is testable without rendering (same convention as
// prepare/reviewLogic.ts) - never imports React/JSX, so a plain node + assert test can import it directly.
import type { PricingStatus } from './discoveryProvider'
import { T } from '../texts'

/** 2026-10-07: "Import Downloaded File" is offered for every pricing status now (it never downloads anything
 * itself - always a manual file picker, same for a paid release as for FREE_NYP). Only this label, on the
 * button that takes the user TO Bandcamp, still varies by price: the "(set $0)" hint only makes sense for a
 * release that can actually be set to $0. */
export function openInBandcampLabel(pricingStatus: PricingStatus, opened: boolean): string {
  if (opened) return T.discover.discoverViewLogic.abiertoEnBandcampAbrirDe
  return pricingStatus === 'FREE_NYP' ? T.discover.discoverViewLogic.bajarloAManoEnBandcamp : T.discover.discoverViewLogic.abrirEnBandcamp
}
