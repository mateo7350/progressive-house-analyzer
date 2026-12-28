// Discover's one field and its search: what a text asks for, the prices on screen, and that a search reports what it
// finds, counts real answers and stops asking when told to. Plain node + assert, no network: `fetch` is replaced.
import assert from 'node:assert/strict'
import { BandcampDiscoveryProvider } from '../../src/discover/bandcampDiscoveryProvider'
import type { DiscoveryResult, SearchProgress } from '../../src/discover/discoveryProvider'
import { asBandcampLink, clock, listTime, parseQuery, priceText } from '../../src/discover/discoverViewLogic'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

const answer = (body: unknown, status = 200, headers: Record<string, string> = {}) => new Response(JSON.stringify(body), { status, headers })

/** Six releases per discover page request, all progressive house; `refuse` picks which release pages get a 429. */
function network(asked: string[], refuse: (url: string) => boolean = () => false) {
  globalThis.fetch = (async (input: unknown, init?: { signal?: AbortSignal }) => {
    const url = String(input)
    if (init?.signal?.aborted) throw new Error('aborted')
    asked.push(url)
    await new Promise((r) => setTimeout(r, 5))
    if (init?.signal?.aborted) throw new Error('aborted')
    if (url.includes('/discover?')) return answer({ items: [0, 1].map((i) => ({ id: i, type: 'a', primary_text: `T${i}`, secondary_text: 'A', url_hints: { subdomain: `s${i}`, slug: `r${i}`, item_type: 'a' } })) })
    if (url.includes('/discography?')) return answer({ releaseUrls: ['https://seed.bandcamp.com/album/uno', 'https://seed.bandcamp.com/album/dos'] })
    if (refuse(url)) return answer({ error: 'bandcamp_rate_limited' }, 429, { 'retry-after': '90' })
    return answer({ tralbum: { current: { title: decodeURIComponent(url).split('/').pop(), minimum_price: 0 } }, tags: ['progressive house'] })
  }) as typeof fetch
}

async function main() {
  await test('a link is a link with or without https; words are words', () => {
    assert.equal(asBandcampLink(' https://a.bandcamp.com/album/x '), 'https://a.bandcamp.com/album/x')
    assert.equal(asBandcampLink('a.bandcamp.com/track/y'), 'https://a.bandcamp.com/track/y')
    assert.equal(asBandcampLink('progressive house'), null)
  })

  await test('the name of a Bandcamp genre asks for it; «genre: words» looks inside it; the rest is words everywhere', () => {
    assert.deepEqual(parseQuery('Electrónica'), { tag: 'electronic', keyword: '' })
    assert.deepEqual(parseQuery('rock'), { tag: 'rock', keyword: '' })
    assert.deepEqual(parseQuery('electronica: progressive house'), { tag: 'electronic', keyword: 'progressive house' })
    assert.deepEqual(parseQuery('progressive house'), { tag: 'all', keyword: 'progressive house' })
    assert.deepEqual(parseQuery('ambient techno'), { tag: 'all', keyword: 'ambient techno' })
    assert.deepEqual(parseQuery('todos'), { tag: 'all', keyword: '' })
  })

  await test('prices, the countdown and the time of a list, in words', () => {
    const price = (pricing: DiscoveryResult['pricing']) => priceText({ pricing } as DiscoveryResult)
    assert.equal(price({ status: 'FREE_NYP', minimumPrice: 0 }), 'Gratis o a voluntad')
    assert.equal(price({ status: 'MINIMUM_PRICE', minimumPrice: 1.5, currency: 'EUR' }), 'Desde EUR 1.50')
    assert.equal(price({ status: 'FIXED_PRICE', minimumPrice: 7 }), 'USD 7')
    assert.equal(price({ status: 'UNKNOWN' }), 'Sin precio')
    assert.equal(clock(118), '1:58')
    const at = new Date(2026, 11, 27, 15, 20).getTime()
    assert.equal(listTime(at, at), 'De hoy a las 15:20')
    assert.equal(listTime(at, new Date(2026, 11, 28, 9, 0).getTime()), 'Del 27/12 a las 15:20')
  })

  await test('a search counts every real answer and hands over what it finds as it goes', async () => {
    const asked: string[] = []
    network(asked)
    const progress: SearchProgress[] = []
    const found: number[] = []
    const { results, diagnostics } = await new BandcampDiscoveryProvider().search('', {}, { onProgress: (p) => progress.push(p), onFound: (r) => found.push(r.length) })
    const lists = progress.filter((p) => p.phase === 'pages')
    assert.equal(lists[0]!.done, 0)
    assert.equal(lists.at(-1)!.done, lists.at(-1)!.total)
    const releases = progress.filter((p) => p.phase === 'releases')
    assert.equal(releases.at(-1)!.done, releases.at(-1)!.total)
    assert.equal(asked.length, lists.at(-1)!.total + releases.at(-1)!.total, 'one count per request, none invented')
    assert.equal(found.at(-1), results.length)
    assert.equal(diagnostics.rateLimited, false)
    assert.equal(diagnostics.retryAfterSeconds, undefined)
  })

  await test('«Parar»: nothing more is asked and nothing more is reported', async () => {
    const asked: string[] = []
    network(asked)
    const control = new AbortController()
    let reports = 0
    const run = new BandcampDiscoveryProvider().search('', {}, { signal: control.signal, onProgress: () => { reports++ } })
    control.abort()
    const before = asked.length
    const beforeReports = reports
    await run
    assert.equal(asked.length, before)
    assert.equal(reports, beforeReports)
  })

  await test('a pause Bandcamp asks for comes with its own figure', async () => {
    network([], (url) => url.includes('seed'))
    const { diagnostics } = await new BandcampDiscoveryProvider().search('', {})
    assert.equal(diagnostics.rateLimited, true)
    assert.equal(diagnostics.retryAfterSeconds, 90)
  })

  console.log(`\n${passed} tests passed`)
}

void main().catch((err) => { console.error(err); process.exit(1) })
