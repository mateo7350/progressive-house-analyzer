// Tests for "Load from link" (an album/EP link -> every track as a card):
// buildReleaseTracks / BandcampDiscoveryProvider.inspectRelease
// (src/discover/bandcampDiscoveryProvider.ts) and the per-track stream helpers
// (devserver/discoverStream.ts). Same manual runner as the other devserver
// tests (plain node + assert):
//
//   npx tsc devserver/__tests__/releaseTracks.test.ts --ignoreConfig --outDir <tmpdir> \
//     --module commonjs --target es2020 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/devserver/__tests__/releaseTracks.test.js
import assert from 'node:assert/strict'
import { buildReleaseTracks, BandcampDiscoveryProvider } from '../../src/discover/bandcampDiscoveryProvider'
import { pickPublicStreamForTrack, pickPublicStream, buildStreamPath } from '../discoverStream'

let failures = 0
async function test(name: string, fn: () => void | Promise<void>) {
  try {
    await fn()
    console.log(`ok   ${name}`)
  } catch (err) {
    failures += 1
    console.error(`FAIL ${name}\n     ${(err as Error).stack}`)
  }
}

const RELEASE = 'https://someartist.bandcamp.com/album/some-ep'
const STREAM = (n: number) => `https://t4.bcbits.com/stream/abc${n}/mp3-128/${n}?p=0&ts=1&t=xyz`

// An EP with 3 tracks: #1 and #3 have a public stream, #2 is purchase-only,
// #3 credits a different artist.
const TRALBUM = {
  artist: 'Some Artist',
  art_id: 1234,
  id: 555,
  item_type: 'album',
  current: { title: 'Some EP', minimum_price: 7, is_set_price: false, currency: 'USD' },
  trackinfo: [
    { id: 11, track_num: 1, title: 'First Light', artist: null, file: { 'mp3-128': STREAM(1) } },
    { id: 12, track_num: 2, title: 'Second Wind', artist: null, file: null },
    { id: 13, track_num: 3, title: 'Third Coast', artist: 'Guest Artist', file: { 'mp3-128': STREAM(3) } },
  ],
}
const TAGS = ['deep house', 'progressive house']

void (async () => {
  await test('one card per track, in order, with the track\'s own title', () => {
    const tracks = buildReleaseTracks(RELEASE, TRALBUM, TAGS)
    assert.deepEqual(tracks.map((t) => t.title), ['First Light', 'Second Wind', 'Third Coast'])
    assert.equal(new Set(tracks.map((t) => t.id)).size, 3) // unique card ids
    assert.deepEqual(tracks.map((t) => t.id), [`${RELEASE}#track-1`, `${RELEASE}#track-2`, `${RELEASE}#track-3`])
  })

  await test('artist is the track\'s own credit, falling back to the release artist', () => {
    const tracks = buildReleaseTracks(RELEASE, TRALBUM, TAGS)
    assert.deepEqual(tracks.map((t) => t.artist), ['Some Artist', 'Some Artist', 'Guest Artist'])
  })

  await test('release-level data is shared: sourceUrl, release name, tags, pricing', () => {
    const tracks = buildReleaseTracks(RELEASE, TRALBUM, TAGS)
    for (const t of tracks) {
      assert.equal(t.sourceUrl, RELEASE) // Open in Bandcamp / import work as for any card
      assert.equal(t.release, 'Some EP')
      assert.deepEqual(t.tags, TAGS)
      assert.equal(t.pricing.status, 'MINIMUM_PRICE')
      assert.equal(t.source, 'bandcamp')
    }
  })

  await test('a track only gets a preview when it really has a public stream (its own, never another track\'s)', () => {
    const tracks = buildReleaseTracks(RELEASE, TRALBUM, TAGS)
    assert.equal(tracks[0]!.streamPath, buildStreamPath(RELEASE, 1))
    assert.equal(tracks[1]!.streamPath, undefined) // purchase-only
    assert.equal(tracks[2]!.streamPath, buildStreamPath(RELEASE, 3))
    assert.ok(tracks.every((t) => t.previewEmbedUrl === undefined)) // the album-wide embed is never used per track
    assert.ok(tracks.every((t) => !JSON.stringify(t).includes('bcbits.com/stream'))) // signed URLs never reach the UI
  })

  await test('a single-track page is one card; a page with no track list is not a release', () => {
    const single = buildReleaseTracks('https://a.bandcamp.com/track/x', { ...TRALBUM, item_type: 'track', trackinfo: [TRALBUM.trackinfo[0]!] }, TAGS)
    assert.equal(single.length, 1)
    assert.deepEqual(buildReleaseTracks(RELEASE, { ...TRALBUM, trackinfo: [] }, TAGS), [])
    assert.deepEqual(buildReleaseTracks(RELEASE, null, TAGS), [])
  })

  await test('tracks without track_num fall back to their position', () => {
    const noNums = { ...TRALBUM, trackinfo: TRALBUM.trackinfo.map(({ track_num: _n, ...rest }) => rest) }
    const tracks = buildReleaseTracks(RELEASE, noNums, TAGS)
    assert.equal(tracks[2]!.streamPath, buildStreamPath(RELEASE, 3))
  })

  await test('stream proxy helpers: per-track pick, purchase-only and bad input', () => {
    assert.equal(pickPublicStreamForTrack(TRALBUM, 1)?.url, STREAM(1))
    assert.equal(pickPublicStreamForTrack(TRALBUM, 3)?.url, STREAM(3))
    assert.equal(pickPublicStreamForTrack(TRALBUM, 2), null) // purchase-only: NOT track 1's or 3's audio
    assert.equal(pickPublicStreamForTrack(TRALBUM, 9), null)
    assert.equal(pickPublicStreamForTrack(TRALBUM, 0), null)
    assert.equal(pickPublicStreamForTrack(TRALBUM, 1.5), null)
    assert.equal(pickPublicStreamForTrack(null, 1), null)
    // a non-Bandcamp host is never streamed
    assert.equal(pickPublicStreamForTrack({ trackinfo: [{ track_num: 1, file: { 'mp3-128': 'https://evil.example/x.mp3' } }] }, 1), null)
    // release-level behaviour is unchanged: first public stream
    assert.equal(pickPublicStream(TRALBUM)?.url, STREAM(1))
    assert.equal(buildStreamPath(RELEASE), `/api/discover/stream-audio?url=${encodeURIComponent(RELEASE)}`)
    assert.equal(buildStreamPath(RELEASE, 2), `/api/discover/stream-audio?url=${encodeURIComponent(RELEASE)}&track=2`)
  })

  // ---- inspectRelease with a stubbed fetch: request count and error mapping ----
  const realFetch = globalThis.fetch
  const provider = new BandcampDiscoveryProvider()
  function stubFetch(handler: (url: string) => { status: number; body: unknown }) {
    const calls: string[] = []
    globalThis.fetch = (async (input: unknown) => {
      const url = String(input)
      calls.push(url)
      const { status, body } = handler(url)
      return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
    }) as typeof fetch
    return calls
  }

  try {
    await test('inspectRelease loads ALL tracks with exactly ONE request', async () => {
      const calls = stubFetch(() => ({ status: 200, body: { tralbum: TRALBUM, tags: TAGS } }))
      const out = await provider.inspectRelease(RELEASE)
      assert.equal(calls.length, 1)
      assert.ok(calls[0]!.includes('/api/bandcamp-proxy/tralbum') && calls[0]!.includes(encodeURIComponent(RELEASE)))
      assert.ok(out.ok)
      if (out.ok) {
        assert.equal(out.tracks.length, 3)
        assert.deepEqual(out.release, { title: 'Some EP', artist: 'Some Artist', url: RELEASE })
      }
    })

    await test('inspectRelease: invalid links cost no request', async () => {
      const calls = stubFetch(() => ({ status: 200, body: {} }))
      for (const bad of ['', 'not a url', 'https://example.com/album/x', 'https://someartist.bandcamp.com/', 'https://someartist.bandcamp.com/music']) {
        assert.deepEqual(await provider.inspectRelease(bad), { ok: false, error: 'invalid_url' }, bad)
      }
      assert.equal(calls.length, 0)
    })

    await test('inspectRelease: rate limit, network error and "no track list" are reported distinctly', async () => {
      stubFetch(() => ({ status: 429, body: { error: 'bandcamp_rate_limited' } }))
      assert.deepEqual(await provider.inspectRelease(RELEASE), { ok: false, error: 'rate_limited' })

      globalThis.fetch = (async () => {
        throw new Error('offline')
      }) as typeof fetch
      assert.deepEqual(await provider.inspectRelease(RELEASE), { ok: false, error: 'network_error' })

      stubFetch(() => ({ status: 200, body: { tralbum: null, tags: [] } }))
      assert.deepEqual(await provider.inspectRelease(RELEASE), { ok: false, error: 'not_a_release' })
    })
  } finally {
    globalThis.fetch = realFetch
  }

  if (failures > 0) {
    console.error(`\n${failures} test(s) failed`)
    process.exit(1)
  }
  console.log('\nall releaseTracks tests passed')
})()
