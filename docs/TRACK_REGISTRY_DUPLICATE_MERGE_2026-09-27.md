# Track Registry duplicate merge (2026-09-27)

Four audio files had two entries each in `data/track_registry.json`: the pipelines that register tracks identified
"the same track" by different keys (Rekordbox ContentID, New Library sha id, legacy Trainer slug), so the same file
was registered twice. Since commits `5f8aacd`/`ed89bca` there is one identity rule - the normalized audio path
(`src.track_registry.normalize_audio_path`: `\` to `/`, lower-cased) - and a second entry for a registered file is
refused. These four existing pairs were merged with `scripts/product/merge_registry_duplicates_v1.py --apply` in one
locked write.

Backup taken first: `C:\Users\mateh\Backups\PHA\track_registry_before_merge_2026-09-27\` (the registry and its
`.bak` exactly as they were). Full `data/` backup after the merge: `C:\Users\mateh\Backups\PHA\data_2026-09-27_after_registry_merge\`.

## The four pairs

| Audio file | Entries | Kept (base) | Why the base | Taken from the discarded entry |
|---|---|---|---|---|
| `C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3` | `1061204d` (legacy Trainer backfill, trackId `escape_velocity`) + `2ef5b45a` (old-library playlist backfill, trackId `829613779` = ContentID) | `1061204d` | Complete metadata (title, artist, duration 400 s, BPM 123, key Fm) vs title/artist only | `rekordbox` block (verified 2026-09-26 00:58 vs 2026-09-25 22:25; same facts, only `last_verified_at` differed) |
| `C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3` | `ca01d04b` (legacy Trainer backfill, `running_in_circles`) + `308c0476` (playlist backfill, `177411067`) | `ca01d04b` | Complete metadata (duration 480 s, BPM 122, key Gm) vs title/artist only | `rekordbox` block (verified 2026-09-26 00:30 vs 2026-09-25 22:25; only `last_verified_at` differed) |
| `C:\MediaHuman\Primera tanda\Dubfire - I Feel Speed (SNYL Remix).wav` | `f94b1254` (New Library analysis, `f8dee397e5bba698`) + `cc4b0048` (playlist backfill, `158519144`) | `f94b1254` | Has the New Library analysis: `artifact_dir`, `analyzed_at`, BPM, ground-truth path | `rekordbox` block (verified 2026-09-26 00:06 vs 2026-09-25 22:25; only `last_verified_at` differed) |
| `C:\MediaHuman\Primera tanda\Tantum & Hyunji-A - Keep My Letters (Simon Vuarambon Remix).wav` | `e69bc481` (New Library analysis, `15bd543c6ddb2219`) + `e117dbaa` (playlist backfill, `241750802`) | `e69bc481` | Has the New Library analysis: `artifact_dir`, `analyzed_at`, BPM, ground-truth path | `rekordbox` block (verified 2026-09-26 00:19 vs 2026-09-25 22:25; only `last_verified_at` differed) |

In every pair the discarded entry had no other field the base was missing (its only non-empty extras were already on
the base), its `registered_at` was later than the base's, and its Rekordbox facts (ContentID, ANLZ, waveform) were the
same. Each kept entry keeps its own `registry_track_id`, `analysis.track_id` (the id its Mix Trainer artifacts are
exported under - all four have them) and audio path, and got a `notes` line naming the merged entry. The other 231
entries are byte-for-byte unchanged. Nothing else referenced the discarded ids (searched `data/`, `frontend/.local/`,
`frontend/public/`).

Result: 239 -> 235 entries, no audio file registered twice, Mix Trainer list 235 -> 231 with each of these four files
once. Re-running the library backfill for the discarded ContentIDs now reuses the kept entry and exports under its id
(`register_rekordbox_track_v1` reports that entry's `analysisTrackId`).

## Same song, two different files (resolved 2026-09-27, see below)

Four songs exist as two separate files, one in `C:\MediaHuman\Primera tanda\` and one in `...\Segunda tanda\`, each
imported separately into Rekordbox (different ContentIDs). Under the agreed identity rule (the audio path) they are
different tracks, so the registry merge left both and the song showed twice in the Mix Trainer:

| Song | Primera tanda entry | Segunda tanda entry | Files |
|---|---|---|---|
| Dubfire - I Feel Speed (SNYL Remix) | `f94b1254` | `b217ee80` (ContentID 29370819) | byte-identical |
| Tantum & Hyunji-A - Keep My Letters (Simon Vuarambon Remix) | `e69bc481` | `4ca92546` (ContentID 31889690) | byte-identical |
| Agustin Pengov & Tirso Enríquez - Tempest (Gai Barone & Aubrey Fry Remix) | `09c29f37` (129074150) | `56f8f2f1` (173130442) | same edit and length, two conversions; Segunda low-passed at ~16 kHz |
| Robin Tordjman - Educated Wish | `4b085d01` (147044248) | `4ab10ec3` (53145717) | same audio (PCM identical); only the comment tag differs |

## Resolution of the four same-song pairs (2026-09-27, user decision)

The user kept the **Primera tanda** copy of each song and removed the **Segunda tanda** copy. Done with Rekordbox and
its Agent closed. A full row-level fingerprint of master.db (46 tables, 4966 rows) was taken on a copy first and
compared after each step.

**1. Adjustments to the kept copies** - `scripts/rekordbox_writers/apply_track_adjustments_v1.py`, rehearsed on a copy
of master.db first. Backups in `%APPDATA%\Pioneer\rekordbox\`: `master.db.pha_adjust_20260927_185658.bak` and
`masterPlaylists6.xml.pha_adjust_20260927_185658.bak`; report and RESTORE.txt in
`output/rekordbox_track_adjustments_v1/20260927_185658/`.

| Kept copy (Primera tanda) | ContentID | Change | Result |
|---|---|---|---|
| I Feel Speed (SNYL Remix) | 158519144 | rating 4 -> 2; added to Peak and PHA - Rating Validation | 2 stars; Groove, Peak, PHA - Rating Validation |
| Keep My Letters (Simon Vuarambon Remix) | 241750802 | rating 3 -> 2 | 2 stars; Groove |
| Tempest (Gai Barone & Aubrey Fry Remix) | 129074150 | added to PHA - Rating Validation | 2 stars (unchanged); Peak, PHA - Rating Validation |
| Educated Wish | 147044248 | none | 5 stars; Closing; 5 memory cues |

master.db diff for this step: exactly 2 djmdContent rows (Rating, plus Rekordbox's own rb_local_usn/updated_at),
3 new djmdSongPlaylist rows, and agentRegistry.localUpdateCount 93437 -> 93442. Nothing else; masterPlaylists6.xml
unchanged. Integrity check ok, WAL checkpointed, re-read from a new connection.

**2. Deletion of the Segunda tanda copies** - through the same command as Prepare's "Eliminar" button
(`review_api.py delete` with `{"key", "confirm": true}`): per track, a verified master.db backup
(`master.db.pha_delete_<id>_20260927_1858xx.bak`), all-or-nothing delete with read-back, the audio file moved to
`C:\MediaHuman\Segunda tanda\Eliminados\`, PHA sidecars cleaned, the plan archived as forgotten.

| Deleted copy (Segunda tanda) | ContentID | Registry entry removed | Also removed | Audio moved to Eliminados (sha256) |
|---|---|---|---|---|
| I Feel Speed (SNYL Remix) | 29370819 | `b217ee80` | 8 PHA memory cues, 2 playlist memberships, 2 history plays | `5a085dada76da11e...` |
| Keep My Letters (Simon Vuarambon Remix) | 31889690 | `4ca92546` | 6 PHA memory cues, 1 playlist membership, 2 history plays | `237ae383d638ab9a...` |
| Tempest (Gai Barone & Aubrey Fry Remix) | 173130442 | `56f8f2f1` | 2 playlist memberships, 7 history plays | `e1bd39740c4d90f9...` |
| Educated Wish | 53145717 | `4ab10ec3` | 5 PHA memory cues, 1 playlist membership, 2 history plays, review decision | `b3c5c3810bbf466e...` |

master.db diff for this step: 69 rows removed across 8 tables (djmdContent 4, djmdCue 19, contentCue 3, contentFile 16,
djmdMixerParam 4, djmdSongHistory 13, djmdSongMyTag 4, djmdSongPlaylist 6), every one belonging to the four deleted
ContentIDs; no row added or changed anywhere else. The moved files hash exactly as before the move; the Primera copies
are untouched.

Correction to the earlier comparison: the Segunda copy of Educated Wish also carried 5 PHA memory cues (as did the
Primera copy), not 0 - a misreading of a comparison table that printed equal values only once.

Result: registry 235 -> 231 entries; Mix Trainer list 231 -> 227 tracks with no repeated title; each of the six songs
involved in this clean-up (Escape Velocity, Running in Circles, I Feel Speed, Keep My Letters, Tempest, Educated Wish)
appears once. `data/` backup after this step: `C:\Users\mateh\Backups\PHA\data_2026-09-27_after_duplicate_cleanup\`.
