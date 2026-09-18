// Discover in-app preview: pure helpers for resolving a release's public
// Bandcamp stream (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md, preview
// addendum). No fetch, no fs - directly unit-testable.
//
// Real, previously-verified mechanism (research/style_similarity_validation_v1,
// bandcamp_stream_probe.json): a release page's data-tralbum blob carries
// trackinfo[].file['mp3-128'] - a signed https://*.bcbits.com/stream/... URL
// (~24h expiry) when the track has a public stream, and file:null when it is
// purchase-only. Signed URLs are NEVER persisted or sent to the browser: the
// list API only exposes a stable proxy path keyed by the release URL, and the
// proxy re-resolves the signed URL at request time.

export interface PublicStream {
  url: string
  title: string | null
}

interface TrackInfoLike {
  title?: string
  file?: Record<string, string> | null
}

/** First track with a real public mp3-128 stream, or null for a purchase-only
 * / unresolvable release. */
export function pickPublicStream(tralbum: unknown): PublicStream | null {
  const trackinfo = (tralbum as { trackinfo?: TrackInfoLike[] } | null)?.trackinfo
  if (!Array.isArray(trackinfo)) return null
  for (const t of trackinfo) {
    const url = t?.file?.['mp3-128']
    if (typeof url === 'string' && isAllowedStreamHost(url)) return { url, title: t.title ?? null }
  }
  return null
}

function hostOf(url: string): { protocol: string; hostname: string } | null {
  try {
    const u = new URL(url)
    return { protocol: u.protocol, hostname: u.hostname }
  } catch {
    return null
  }
}

/** The proxy only ever fetches Bandcamp release pages (never an arbitrary
 * URL supplied by the client). */
export function isAllowedBandcampReleaseUrl(url: string): boolean {
  const h = hostOf(url)
  return !!h && h.protocol === 'https:' && h.hostname.endsWith('.bandcamp.com')
}

/** ...and only ever streams from Bandcamp's own CDN. */
export function isAllowedStreamHost(url: string): boolean {
  const h = hostOf(url)
  return !!h && h.protocol === 'https:' && (h.hostname === 'bcbits.com' || h.hostname.endsWith('.bcbits.com'))
}

/** Stable, non-expiring path the browser plays. Carries only the release
 * URL - never a signed stream URL or token. */
export function buildStreamPath(releaseUrl: string): string {
  return `/api/discover/stream-audio?url=${encodeURIComponent(releaseUrl)}`
}
