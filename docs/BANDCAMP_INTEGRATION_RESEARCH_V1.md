# Bandcamp Integration Research V1

Status: **research only.** No code written, nothing implemented, nothing
downloaded, no scraping performed beyond a handful of single, manual,
unauthenticated GET requests to public pages/endpoints (the same kind of
request any browser makes loading that page once) to verify field names
first-hand rather than guess from stale blog posts. No login, no purchase,
no automation of any kind was performed.

Method: official Bandcamp documentation and blog were read directly;
Bandcamp's reverse-engineered mobile-app API was read from a third-party
OpenAPI spec (`michaelherger/Bandcamp-API`, MIT-licensed documentation
project, not Bandcamp's own code); the actual embedded pricing JSON
(`TralbumData`) was verified against one real, live Simon Vuarambon track
page and yt-dlp's open-source Bandcamp extractor (which has to track this
JSON shape to keep working, so it's a good freshness signal).

---

## 1. Official capabilities

Bandcamp publishes a real, documented, OAuth 2.0 API at
`https://bandcamp.com/developer`. It exists, but it is **explicitly scoped
to labels and merch fulfillment partners** — the page states this directly.

Documented endpoints:
- `Account API` — list the bands/labels a user manages, basic account
  metadata.
- `Sales Report API` — sales line items (digital/physical/merch/subscription)
  over a date range, for a label's own catalog.
- `Merch Orders API` — for fulfillment partners to list/update merch orders.

None of this touches search, discovery, fan accounts, purchases-as-a-fan,
or public catalog browsing. **There is no official API for what PHA's
Discover section needs.** This isn't a gap in the research — it's the
actual shape of what Bandcamp offers.

---

## 2. Fan account capabilities

There is no OAuth-grantable API for fan accounts. What exists instead is
the same mechanism Bandcamp's own website and mobile app use internally:
an `identity` session cookie, obtained by a real login in a real browser
session, sent as a `Cookie` header. This is documented (informally, by
third parties, not by Bandcamp) for endpoints like:

- `POST /api/fancollection/1/collection_items` — a fan's owned collection
- `POST /api/fancollection/1/wishlist_items` — wishlist
- `POST /api/fancollection/1/following_bands` / `following_fans`
- `GET /api/fan/2/collection_summary` — collection summary

All of these require the `identity` cookie. There is no token exchange, no
scope system, no expiry contract — it's literally "however Bandcamp's own
browser session cookie behaves," which can change without notice.

**Practical read for PHA:** this is usable for "what does my account
already own" (relevant once a track has been acquired), but it is a
session-cookie integration, not an API integration — see §8 for the risk
implications.

---

## 3. Subsonic / OpenSubsonic

This is the most significant *official* fan-facing capability found, and
it's real, current, and documented on Bandcamp's own blog (July 16, 2026).

**What it is:** Bandcamp now runs a Subsonic- and OpenSubsonic-compatible
server at `https://bandcamp.com/api/subsonic`. A fan generates credentials
from **Fan Settings → Subsonic** and adds Bandcamp as a server in any
Subsonic-compatible client.

**Confirmed supported clients:** Amperfy, Feishin, Submariner (others may
work — standard Subsonic protocol clients generally should).

**What it gives you, once a release is already in the fan's collection:**
- Streaming
- Downloading
- Creating/editing playlists (which sync back to the fan's Bandcamp
  collection on web/app too)

**What it does NOT give you:** catalog search, Discover browsing, pricing,
or anything about music the fan doesn't already own. It is a **collection
access protocol, not a discovery or acquisition protocol.**

**Status:** explicitly "open beta." Bandcamp's own post warns performance
may be slow for large collections. No rate limits or full method coverage
are documented — the standard Subsonic API surface (`getMusicDirectory`,
`stream`, `getPlaylists`, etc.) is presumably what's implemented, but this
isn't itemized anywhere official.

**Relevance to PHA:** this is the right tool for the *far* end of the
pipeline — once a track is legitimately in the user's Bandcamp collection,
Subsonic is a clean, sanctioned way to pull the audio file and metadata
into New Official Library, instead of reverse-engineering the download
flow (§7). It does nothing for Discover itself.

---

## 4. Discovery access

Two layers exist, both unofficial in the sense that neither is on
`bandcamp.com/developer`, but one is publicly server-side and directly
verified working with **zero authentication and zero API key**:

### `GET /api/discover/3/get_web`
Verified live with a single unauthenticated request
(`?s=top&g=all&p=0&f=all&w=0`). This is the exact endpoint the public
`bandcamp.com/discover` web page itself calls. Confirmed response shape
includes, per item: `primary_text` (title), `secondary_text` (artist),
`genre_text`, `location_text`, `publish_date`, `art_id`, and a
`featured_track.file["mp3-128"]` **streaming URL** — i.e. a ready-to-play
preview clip URL is returned directly in the discovery listing, no further
request needed.

Confirmed query parameters:
- `s` — sort/section: `top` (best-selling), `pic` (staff picks), `new`
  (new arrivals), `most` (most recommended)
- `g` — genre (`all`, or a specific top-level Bandcamp genre slug, e.g.
  `electronic`)
- `p` — page
- `f` — format filter (seen as `all` in responses)
- `w` — an integer, purpose unconfirmed (possibly a window/week parameter
  for "new" sorting)

Not confirmed in this pass: the exact parameter for **sub-genre/free-text
tags** (e.g. "progressive house" specifically, as opposed to the broad
`electronic` genre bucket) or for **artist-follow filtering** (the feature
Bandcamp added alongside Subsonic in the same July 2026 release). The
per-tag browse pages (`bandcamp.com/discover/<tag-slug>`, confirmed to
exist — e.g. `bandcamp.com/discover/simon-vuarambon` is a real, live URL)
likely call the same or a sibling endpoint with a resolved internal tag ID
rather than the free-text slug; resolving that mapping is implementation
work, not something to guess at here.

### `GET /api/band/3/search`
Documented in the reverse-engineered mobile-app spec, requires a `DevKey`
query parameter. This key is issued to Bandcamp's own official apps; there
is no path for a third-party app to obtain one. **Not usable for PHA
without violating the same undocumented-API risk this whole document is
flagging** (see §8) — listed here for completeness, not as a recommendation.

**Conclusion:** genre/sort-level discovery is realistically buildable
today against `/api/discover/3/get_web` (same technique the live public
Discover page uses, no login, no key). Fine-grained tag/artist-seed
discovery needs a short additional investigation spike (not full
implementation) to nail down tag-ID resolution before it's buildable.

---

## 5. Name-Your-Price detection

Fully confirmed by fetching one real, live track page
(`simonvuarambon.bandcamp.com/track/dec`) and reading its embedded
`data-tralbum` attribute — the same JSON blob every Bandcamp track/album
page embeds, unauthenticated, and the same blob every third-party tool
(yt-dlp, bandcamp-dl, etc.) already depends on to function.

Confirmed real fields (from the live fetch), inside `tralbum.current`:

```
download_pref: 2            // matches the blob's own FREE:1 / PAID:2 constants
is_set_price: null | true   // true = artist forced a fixed price (no NYP)
set_price: 1.5              // the price shown/suggested to a buyer
minimum_price: 1.3          // the actual floor - THIS is the field that matters
minimum_price_nonzero: 1.3  // same value, alternate key
```

...and at the top level of the same blob:
```
freeDownloadPage: null | "<url>"   // populated only when a free-claim page exists
defaultPrice: 1.5
FREE: 1
PAID: 2
```

**The decision rule this gives PHA, with no ambiguity:**
- `minimum_price === 0` (or `download_pref === FREE`) → the release is
  free / true name-your-price-from-zero.
- `minimum_price > 0` → there's a real floor; it may still say "pay what
  you want" above that floor, but it is **not** a $0-obtainable NYP item
  for PHA's purposes.
- `freeDownloadPage` non-null is a second, redundant confirmation signal —
  it's the artist's own opt-in "Free Download" link, present only when the
  $0 path is actually available.

This is a plain public JSON field read from a page every browser already
loads to render the price — not an inferred or fragile heuristic.

---

## 6. Embed / preview

**Official mechanism:** Bandcamp's own `EmbeddedPlayer` iframe, e.g.
`https://bandcamp.com/EmbeddedPlayer/track=<id>/size=large/...`. This is
Bandcamp's sanctioned, artist-code-generated embed (visible any time you
click "Share/Embed" on a real Bandcamp page).

**Localhost verification:** checked the actual response headers from both
the `EmbeddedPlayer` path and a normal track page. **No `X-Frame-Options`
header and no `frame-ancestors` directive in the Content-Security-Policy**
were present on either. That means nothing at the HTTP layer blocks
embedding it in an iframe served from `localhost` during development — the
official embed is not origin-locked.

**Alternative already visible in the data:** the raw `mp3-128` stream URL
sitting directly in `trackinfo[].file` (§5) plays without any iframe at
all — a plain `<audio>` tag would work. But this is **rate/session
gated**: the same fetched page also returned
`play_cap_data: { streaming_limits_enabled: true, streaming_limit: 3 }` —
Bandcamp caps anonymous/non-owner streaming to **3 plays per track**
before requiring purchase. This is a real, confirmed behavioral limit, not
a guess.

**Recommendation:** use the official `EmbeddedPlayer` iframe as the
primary preview mechanism (it's the sanctioned path and handles the
play-cap UX itself, showing Bandcamp's own "buy to continue" message
rather than PHA silently breaking); treat the raw stream URL as
implementation detail Bandcamp could rate-limit or revoke without notice,
not something to build the whole preview UX around.

---

## 7. Acquisition / download flow

Two genuinely separate things, and they should stay separate in the design:

**A. Getting the file once it's already free/owned.** yt-dlp's extractor
(read directly, source-verified) does exactly this: if `freeDownloadPage`
is present, it fetches that page, reads a second embedded blob
(`data-blob`) containing `digital_items[].downloads`, and for each format
calls a `/statdownload/` endpoint with a randomized `.rand` query param
that returns a signed, time-limited `retry_url` — this is the reverse-
engineered algorithm Bandcamp's own `download_*_bundle_*.js` implements
client-side. It's real, it works, and it is **completely undocumented and
unsupported by Bandcamp.**

**B. Actually claiming a $0 name-your-price item.** This is the part that
is genuinely **not** covered by any documented or reverse-engineered API
found in this research. It's Bandcamp's normal web checkout flow: enter
$0 (or your chosen amount), Bandcamp's standard checkout asks for an
email address (their own stated requirement for any transaction,
including $0 ones, so they can send the receipt/download-link email and
attach the item to a fan account), and the item then shows up in that
fan's collection. There is no API path found that performs this claim
step for you — every download-automation tool located in this research
(yt-dlp included) assumes the item is *already* free-standing or already
claimed; none of them perform the checkout itself.

**What this means concretely for PHA:**
- Automating "browse → find NYP-at-$0 track" → fully viable (§4, §5).
- Automating "fetch the actual audio file, once already owned/free" →
  technically viable via the reverse-engineered flow in (A), or — cleaner
  and sanctioned — via Subsonic (§3) once the item is in the collection.
- Automating the **checkout/claim step itself** (entering email, clicking
  "I want this!", confirming $0) → not found to be exposed by any API;
  doing it via a scripted browser would mean automating Bandcamp's actual
  purchase flow, which is exactly the kind of thing this research was
  told not to attempt and that risks the account. **This step should stay
  a manual, human click in PHA's UI** (open the real Bandcamp page in a
  browser/webview, let the user click through their own checkout), not an
  automated POST.

---

## 8. Automation limits

Explicit boundaries this research respected and recommends PHA keep
respecting going forward:

- No login/session automation was performed or is recommended for routine
  use — the `identity` cookie mechanism (§2) is real but undocumented and
  ToS-adjacent; if PHA ever uses it, it should be via the user's own
  logged-in browser session (e.g. an embedded webview the user logs into
  themselves), never credential automation.
- No CAPTCHA handling, no login-form automation.
- No checkout/purchase automation (§7B) — kept manual by design, not just
  by omission.
- The `/api/band/3/search` and other `DevKey`-gated endpoints are
  explicitly **not** recommended — that key belongs to Bandcamp's own
  apps; using it (even if one were extracted from a public app binary)
  would be impersonating that app, which is a materially different
  (worse) risk than reading an unauthenticated public JSON blob a browser
  already loads.
- The `/api/discover/3/get_web` and `data-tralbum` techniques used in this
  research are **read-only, unauthenticated, single-page-load-equivalent**
  requests — the same request pattern a normal visitor's browser makes.
  This is the same class of technique yt-dlp, bandcamp-dl, and numerous
  other long-running open-source tools rely on; it is fragile (Bandcamp
  can change field names or add anti-bot measures at any time) but not an
  abuse pattern.
- Nothing here should be run at high frequency/volume against Bandcamp's
  servers. A Discover session firing a handful of requests as a human
  browses is fine; a background job hammering the discover endpoint across
  thousands of tag/genre combinations is not something this research
  recommends or was tested against.

---

## 9. Proposed `DiscoveryProvider` contract

The interface proposed in `docs/PRODUCT_ARCHITECTURE_V1.md` §10 was
deliberately generic (`search`, `getPreviewStreamUrl`, `download`). Based
on what's actually real, it should be adjusted — not because the original
shape was wrong, but because "download" turned out to be two different
things with two different automation postures:

```
DiscoveryProvider (Bandcamp implementation)

  search(query, filters) -> DiscoveryResult[]
    // backed by /api/discover/3/get_web (genre/sort today;
    // tag/artist-seed pending the follow-up spike in §4)

  getRelease(id) -> ReleaseDetail
    // backed by the public data-tralbum blob on the release's own page

  getPricing(id) -> { minimumPrice, setPrice, isFree, freeDownloadPageUrl | null }
    // direct read of current.minimum_price / download_pref / freeDownloadPage - §5

  getPreviewEmbedUrl(id) -> string
    // the official EmbeddedPlayer iframe URL - §6, not a raw stream URL

  acquire(id) -> { requiresManualCheckout: true, checkoutUrl: string }
    // NEVER performs the checkout itself (§7B) - hands the real Bandcamp
    // URL to the UI, which opens it for the user to complete by hand

  downloadOwnedRelease(id) -> { audioPath } | null
    // only valid AFTER acquire() has been completed by the user -
    // implemented via Subsonic (§3) where possible, since it's the
    // sanctioned path; the reverse-engineered statdownload flow (§7A) is
    // a documented fallback, not the default
```

`search`/`getRelease`/`getPricing`/`getPreviewEmbedUrl` are read-only and
low-risk. `acquire` is intentionally *not* a real download — it's a
hand-off to a human. `downloadOwnedRelease` only ever runs after that
hand-off succeeded.

---

## 10. Proposed PHA workflow

```
SEARCH (genre/sort via /api/discover/3/get_web, tag refinement pending)
   ↓
RESULTS (title, artist, release, genre_text, location_text, artwork,
         featured preview stream URL - all from the same response)
   ↓
PRELISTEN (official EmbeddedPlayer iframe; expect Bandcamp's own 3-play
            cap to kick in for repeated listens - §6)
   ↓
PRICING CHECK (minimum_price / freeDownloadPage - §5)
   → if minimum_price > 0 and not something the user wants to pay for
     right now: classify anyway (rating/color/comment), leave workflowStatus
     at 'discovered'/'classified' - no download attempted
   → if minimum_price === 0 (or user chooses to pay): proceed
   ↓
CLASSIFY (rating/color/comment - already built in Shell V1's DiscoverView)
   ↓
ACQUIRE (opens the real Bandcamp checkout in-app/browser for the user to
          complete by hand - never automated, §7B/§8)
   ↓
DOWNLOAD (once acquired: Subsonic pull preferred, §3; reverse-engineered
           flow as documented fallback, §7A) → saved into
           newOfficialLibraryPath (Settings, §8 of the architecture doc)
   ↓
ADD TO LIBRARY (workflowStatus: 'downloaded') → PREPARE
```

This slots directly into the existing `Track` model and `workflowStatus`
enum from `PRODUCT_ARCHITECTURE_V1.md` §2 with no changes needed there.

---

## 11. Risks / terms / fragility

- **Everything outside §1 and §3 is unofficial.** `/api/discover/3/get_web`
  and the `data-tralbum` blob are stable *in practice* (multiple
  independent long-running open-source projects depend on them), but
  Bandcamp owes no compatibility guarantee and could change either without
  notice. PHA's implementation should fail soft (treat a parse failure as
  "couldn't classify this release," never crash or silently invent data).
- **Terms of Service risk is concentrated in automation, not reading.**
  Reading a public JSON blob a browser already loads is low-risk. Anything
  resembling automated account actions (checkout, login, using a
  reverse-engineered `DevKey`) is the part that could plausibly violate
  Bandcamp's terms — which is exactly why §7B and §8 draw that line as a
  hard boundary, not a "nice to have."
- **Subsonic beta status** (§3): explicitly beta, undocumented rate
  limits, unclear long-term commitment. Good sign (it's an official,
  intentional feature), but not yet something to treat as permanently
  stable either.
- **The 3-play anonymous streaming cap** (§6) means PHA's own prelisten
  UX will eventually hit Bandcamp's own paywall messaging inside the
  embed for a track a user keeps re-auditioning — expected Bandcamp
  behavior, not a PHA bug, worth documenting in-product so it isn't
  mistaken for one.
- **Tag/genre discovery precision is unresolved** (§4) — today's confirmed
  capability is genre-bucket + sort, not "Simon Vuarambon-adjacent" style
  matching. See §12/§H below for how to bridge that gap without ML.

---

## 12. Recommended V1 implementation

Not "build the whole thing" — a minimal, honestly-scoped first slice:

1. **Read-only Discover, genre/sort only.** Implement `search()`/
   `getRelease()`/`getPricing()`/`getPreviewEmbedUrl()` against
   `/api/discover/3/get_web` + the `data-tralbum` blob. No tag refinement
   yet (needs the follow-up spike from §4). This alone gives real search
   results, real pricing, real preview — replacing `MockDiscoveryProvider`
   entirely for these four methods without touching `DiscoverView.tsx`'s
   UI at all (same interface).
2. **Keep `acquire()` as a hand-off, not a feature to "finish" later** —
   it's complete as designed the moment it opens the real checkout URL.
   Resist the urge to automate it further; that's a deliberate, permanent
   boundary, not a TODO.
3. **`downloadOwnedRelease()` via Subsonic**, once a user has a Bandcamp
   Subsonic credential configured in Settings (a new field, alongside
   `rekordboxDbPath` etc.) — this is the only acquisition-adjacent piece
   worth building against an *official* surface first.
4. **Defer the tag-ID resolution spike and the reverse-engineered
   statdownload fallback** until the above is working and there's a real
   case (a paid/non-Subsonic-collection track) that needs it.

### Recommendation engine (H) — what's realistically possible without ML

No model needed for V1; three signals already sit inside data already
being fetched for other reasons:

- **`genre_text` + `location_text` per result** (already in the
  `/api/discover/3/get_web` response, §4) — a simple client-side filter/
  sort ("electronic" genre bucket, optionally weighted toward
  known-relevant locations) gets a coarse first pass for free.
- **Artist/label seeding.** `bandcamp.com/discover/<artist-or-tag-slug>`
  pages are real, public, and confirmed to exist for artist names (e.g.
  Simon Vuarambon's own page functions as a "discover items tagged with
  this artist" page). A small seed list (Simon Vuarambon, his labels —
  Moments, SCI+TEC/Bedrock per his own discography, and any other
  artist/label the user names) turned into repeated `search()` calls is a
  concrete, buildable "more like this" without any tag-ID mapping work.
- **Bandcamp's own `following` mechanics** (`api/fancollection/1/
  following_bands`, the July 2026 artist-follow Discover filter, §2/§3) —
  once a fan session exists, "show new releases from artists I follow" is
  literally a first-party Bandcamp feature PHA could surface rather than
  reimplement, by reading the fan's own follow list and re-running
  `search()` per followed artist.
- **What's explicitly NOT possible without more work:** true tag-level
  "progressive house" / "deep progressive" precision (blocked on the tag-
  ID resolution noted in §4), and anything resembling audio-similarity
  ("sounds like Simon Vuarambon") — no Bandcamp surface found in this
  research exposes audio embeddings or similarity scores; that would be a
  genuinely new (and out-of-scope-for-now) ML component, not a Bandcamp
  integration question.

---

## References

- [Bandcamp Help Center — Does Bandcamp have an API?](https://get.bandcamp.help/hc/en-us/articles/23020649597335-Does-Bandcamp-have-an-API)
- [Bandcamp Developer Portal](https://bandcamp.com/developer)
- [Bandcamp Updates — Discover Improvements and Subsonic Implementation (Jul 16, 2026)](https://blog.bandcamp.com/2026/07/16/discover-improvements-and-subsonic-implementation/)
- [michaelherger/Bandcamp-API — unofficial OpenAPI documentation of the mobile-app API](https://github.com/michaelherger/Bandcamp-API)
- [yt-dlp — bandcamp.py extractor source](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/bandcamp.py)
- Live verification: `simonvuarambon.bandcamp.com/track/dec` (embedded `data-tralbum` JSON, fetched directly, single request)
- Live verification: `bandcamp.com/api/discover/3/get_web` (fetched directly, single unauthenticated request)
- Live verification: response headers of `bandcamp.com/EmbeddedPlayer/...` and a track page (checked for `X-Frame-Options`/`frame-ancestors`)
