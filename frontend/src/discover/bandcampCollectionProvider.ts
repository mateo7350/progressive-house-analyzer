import { z } from 'zod'
import { apiFetchJson, apiGet } from '../api/client'
import { T } from '../texts'
// BandcampCollectionProvider - music the user has ALREADY acquired, read
// via Subsonic/OpenSubsonic. Deliberately separate from
// BandcampDiscoveryProvider (music not yet owned) - different
// responsibility, different data source (Subsonic vs the public discover/
// tralbum pages), never mixed. See docs/PRODUCT_ARCHITECTURE_V1.md and
// this session's Subsonic investigation for the reasoning.
//
// All network calls go through the local dev proxy's /subsonic/* and
// /config routes (devserver/bandcampProxyPlugin.ts + subsonicClient.ts) -
// this file never sees the Subsonic username/password, which stay
// server-side only (frontend/.env.local, read by vite.config.ts).
export type CollectionStatus = 'not_configured' | 'connected' | 'auth_failed' | 'unavailable'
type OwnedStatus = 'YES' | 'NO' | 'UNKNOWN'

export interface OwnedAlbum {
  id: string
  title: string
  artist: string
  songCount: number
}

export interface OwnedSong {
  id: string
  title: string
  artist: string
  album: string
  suffix: string
  size: number
}

export interface DownloadOutcome {
  ok: boolean
  audioPath?: string
  error?: string
}

/** Best available matching signal (confirmed by investigation): Subsonic's
 * standard schema exposes no Bandcamp release ID or canonical URL per
 * album/song - only artist/title/album text. Priority order from the
 * approved spec (Bandcamp IDs > canonical URL > artist+title) collapses to
 * "artist+title" here because the higher-priority identifiers simply
 * aren't present in the data Subsonic returns. This is a documented
 * limitation, not a shortcut taken casually. */
export interface OwnedReleaseCandidate {
  artist: string
  title: string
}

export interface OwnedMatch {
  status: OwnedStatus
  matchedAlbumId?: string
}

interface BandcampCollectionProvider {
  connect(): Promise<CollectionStatus>
  getLibrary(): Promise<OwnedAlbum[]>
  findOwnedRelease(candidate: OwnedReleaseCandidate): Promise<OwnedMatch>
  getAlbumSongs(albumId: string): Promise<OwnedSong[]>
  downloadTrack(song: OwnedSong): Promise<DownloadOutcome>
}

const OwnedAlbumSchema = z.object({ id: z.string(), title: z.string(), artist: z.string(), songCount: z.number() })
const OwnedSongSchema = z.object({ id: z.string(), title: z.string(), artist: z.string(), album: z.string(), suffix: z.string(), size: z.number() })
const SubsonicStatusBody = z.looseObject({ configured: z.boolean() })
const SubsonicPingBody = z.looseObject({ ok: z.boolean() })
const CollectionBody = z.looseObject({ albums: z.array(OwnedAlbumSchema) })
const MatchBody = z.looseObject({ status: z.enum(['YES', 'NO', 'UNKNOWN']), matchedAlbumId: z.string().optional() })
const AlbumSongsBody = z.looseObject({ songs: z.array(OwnedSongSchema) })
const DownloadBody = z.looseObject({ audioPath: z.string().optional(), error: z.string().nullish() })

export class BandcampSubsonicCollectionProvider implements BandcampCollectionProvider {
  async connect(): Promise<CollectionStatus> {
    const status = await apiGet('/api/bandcamp-proxy/subsonic/status', SubsonicStatusBody)
    if (!status.configured) return 'not_configured'
    try {
      const ping = await apiGet('/api/bandcamp-proxy/subsonic/ping', SubsonicPingBody)
      return ping.ok ? 'connected' : 'auth_failed'
    } catch {
      return 'unavailable'
    }
  }

  async getLibrary(): Promise<OwnedAlbum[]> {
    const { albums } = await apiGet('/api/bandcamp-proxy/subsonic/collection', CollectionBody)
    return albums
  }

  async findOwnedRelease(candidate: OwnedReleaseCandidate): Promise<OwnedMatch> {
    try {
      const params = new URLSearchParams({ artist: candidate.artist, title: candidate.title })
      const result = await apiGet(`/api/bandcamp-proxy/subsonic/match?${params.toString()}`, MatchBody)
      return { status: result.status, matchedAlbumId: result.matchedAlbumId }
    } catch {
      return { status: 'UNKNOWN' }
    }
  }

  async getAlbumSongs(albumId: string): Promise<OwnedSong[]> {
    const { songs } = await apiGet(`/api/bandcamp-proxy/subsonic/album-songs?albumId=${encodeURIComponent(albumId)}`, AlbumSongsBody)
    return songs
  }

  async downloadTrack(song: OwnedSong): Promise<DownloadOutcome> {
    try {
      const res = await apiFetchJson('/api/bandcamp-proxy/subsonic/download', { method: 'POST', body: { songId: song.id, artist: song.artist, title: song.title, suffix: song.suffix } })
      const body = DownloadBody.parse(res.json ?? {})
      if (!res.ok) return { ok: false, error: body.error || T.discover.bandcampCollectionProvider.laDescargaFallo(res.status) }
      return { ok: true, audioPath: body.audioPath }
    } catch (err) {
      return { ok: false, error: String(err) }
    }
  }
}
