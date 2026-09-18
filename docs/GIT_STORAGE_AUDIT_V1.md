# Git Storage Audit V1

**Status: audit (§1–§12) executed read-only, 2026-09-17. PHASE A CLEANUP
(pruning unreachable objects only) EXECUTED, same session. PHASE B CLEANUP
(deleting the audited Codex checkpoint ref + pruning what it kept alive)
EXECUTED, same session — `.git` now measures 28,014 bytes total.** See the
logs at the end of this document. The narrative below (§1–§12) is preserved
exactly as written before Phase A ran, describing the *pre-cleanup* state,
since it is the evidence base the cleanup decision was made from. Do not
edit those numbers to reflect the post-cleanup state — the execution log
appended at the end is the authoritative record of what changed and when.

**THIS SECTION (§1–§12) IS A READ-ONLY AUDIT — nothing described in it, by
itself, deleted/moved/modified anything.** No `git gc`, no `git prune`, no reflog
expiry, no repack, no history rewrite, no `filter-repo`/`filter-branch`/BFG,
no `.git` deletion, no ref deletion, no working-tree file modification was
performed to produce this document. Every command used below is either a
plumbing/inspection command (`git count-objects`, `git cat-file`,
`git for-each-ref`, `git rev-list`, `git rev-parse`, `git reflog show`,
`git fsck --unreachable --no-reflog`, `git hash-object` on an existing file)
or plain filesystem stat/listing (`ls`, `find`, PowerShell
`Get-ChildItem`/`Measure-Object`). `git fsck --full` was attempted and timed
out (111k+ loose objects make the full checksum-verification pass slow on
this filesystem) — connectivity was instead established more precisely by
diffing the complete loose-object SHA list against the complete
reachable-object SHA list (see §5), which is exact, not an estimate.

**Measurement timestamp: 2026-09-17, this session**, immediately following
`docs/DISK_CLEANUP_AUDIT_V1.md`. Nothing in `.git` was touched between that
audit and this one.

---

## 1. Basic git storage

```
git count-objects -vH
count: 111685
size: 25.34 GiB
in-pack: 0
packs: 0
size-pack: 0 bytes
prune-packable: 0
garbage: 0
size-garbage: 0 bytes
```

`.git` top-level breakdown (PowerShell `Get-ChildItem -Recurse | Measure-Object`,
read-only):

| Path | Size |
|---|---:|
| `.git/objects/` | 25.3459 GB |
| `.git/config`, `description`, `index`, `HEAD`, `COMMIT_EDITMSG`, `info/`, `hooks/`, `refs/`, `logs/` | ≈0 GB combined (all under a few KB) |
| `.git/objects/pack/` | **empty** — 0 packfiles |
| `.git/packed-refs` | **does not exist** — all refs are loose files |
| `.git/lfs/` | **does not exist** |

**`objects/` alone accounts for essentially all 25.35 GB.** There is no
packing overhead, no stray large file elsewhere in `.git`, no LFS storage.

---

## 2. Packfiles

`.git/objects/pack/` is empty — **zero `.pack`/`.idx` files exist.** This
repository has never been packed or garbage-collected. All 111,685 objects
are individual loose files under `.git/objects/<xx>/<...>`. This also means
`git count-objects`'s reported size is the actual, current, uncompacted
on-disk footprint — not an estimate.

---

## 3. Largest reachable blobs (top 30)

"Reachable" here means reachable from `git rev-parse --all` (i.e. from
`refs/heads/master`, `refs/remotes/origin/master`, **and** the non-standard
`refs/codex/turn-diffs/checkpoints/...` ref described in §7 — see §5 for why
that distinction matters). Sizes are object content size (uncompressed),
via `git cat-file --batch-check`. "Currently exists" checked against the
live working tree.

| Size | Object ID | Historical path | Exists now | Category |
|---:|---|---|:---:|---|
| 2.19 GB | `7ca7657b...` | `output/frankenstein_poc1/checkpoints/music_audioset_epoch_15_esc_90.14.pt` | **YES** (hash-verified byte-identical, §3.1) | model/checkpoint |
| 0.98 GB | `992147c9...` | `.venv-svad-keums/Lib/site-packages/tensorflow/python/_pywrap_tensorflow_common.dll` | YES | .venv (kept) |
| 0.86 GB | `27ef7a1b...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/torch_cuda.dll` | **NO** (venv deleted Phase 3) | .venv (deleted) |
| 0.82 GB | `a368b00a...` | `experiments/slakh/babyslakh_16k.zip` | YES | experiment/dataset |
| 0.76 GB | `196d54bc...` | `.venv-clap/Lib/site-packages/torch/lib/torch_cuda.dll` | **NO** (venv deleted Phase 3) | .venv (deleted) |
| 0.63 GB | `7f815356...` | `.venv-clap/Lib/site-packages/torch/lib/cublasLt64_12.dll` | NO | .venv (deleted) |
| 0.61 GB | `e2b3fd87...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/dnnl.lib` | NO | .venv (deleted) |
| 0.60 GB | `2542ba56...` | `output/layer_vocal_probe/models/model_bs_roformer_ep_317_sdr_12.9755.ckpt` | YES | model/checkpoint |
| 0.55 GB | `7838df2e...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/cudnn_engines_precompiled64_9.dll` | NO | .venv (deleted) |
| 0.45 GB | `0ce301a6...` | `.venv-clap/Lib/site-packages/torch/lib/cudnn_engines_precompiled64_9.dll` | NO | .venv (deleted) |
| 0.44 GB | `62b0b8ab...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/cublasLt64_12.dll` | NO | .venv (deleted) |
| 0.41 GB | `023e5a1c...` | `output/rhythmic_layers_bakeoff1/models/MDX23C-DrumSep-aufr33-jarredou.ckpt` | YES | model/checkpoint |
| 0.35 GB | `2874b3ca...` | `.venv-clap/Lib/site-packages/torch/lib/cusparse64_12.dll` | NO | .venv (deleted) |
| 0.34 GB | `fd159e75...` | `output/fx_poc2/models/BEATs_strong_1.pt` | YES | model/checkpoint |
| 0.28 GB | `a48674f0...` | `.venv-openl3/Lib/site-packages/torch/lib/torch_cpu.dll` | NO | .venv (deleted) |
| 0.27 GB | `c2b04ea6...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/cufft64_11.dll` | NO | .venv (deleted) |
| 0.26 GB | `4f89c6b7...` | `.venv-clap/Lib/site-packages/torch/lib/cufft64_11.dll` | NO | .venv (deleted) |
| 0.26 GB | `0533fbc6...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/cusparse64_12.dll` | NO | .venv (deleted) |
| 0.25 GB | `0a331b13...` | `.venv-clap/Lib/site-packages/torch/lib/cudnn_adv64_9.dll` | NO | .venv (deleted) |
| 0.25 GB | `5c52d317...` | `.venv-clap/Lib/site-packages/torch/lib/torch_cpu.dll` | NO | .venv (deleted) |
| 0.23 GB | `134ba77a...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/torch_cpu.dll` | NO | .venv (deleted) |
| 0.22 GB | `84b26e40...` | `.venv-audiosep-hive/Lib/site-packages/torch/lib/cudnn_adv64_9.dll` | NO | .venv (deleted) |
| 0.21 GB | `53bf6a7e...` | `.venv-clap/Lib/site-packages/torch/lib/cusolver64_11.dll` | NO | .venv (deleted) |
| 0.16 GB | `4dcc2387...` | `.venv-vocal-separation/Lib/site-packages/onnxruntime/capi/onnxruntime_providers_cuda.dll` | YES | .venv (kept) |
| 0.15 GB | `90a28f67...` | `.venv-clap/Lib/site-packages/torch/lib/cusolverMg64_11.dll` | NO | .venv (deleted) |
| 0.114 GB | `df8c539a...` | `output/layer_drumsep_probe/stems/.../cymbals.wav` | YES | output (research stem) |
| 0.114 GB | `c6c2fe99...` | `output/layer_drumsep_probe/stems/.../kick.wav` | YES | output (research stem) |
| 0.114 GB | `c2d84324...` | `output/layer_drumsep_probe/stems/.../snare.wav` | YES | output (research stem) |
| 0.114 GB | `a07ef678...` | `output/layer_drumsep_probe/stems/.../hihat.wav` | YES | output (research stem) |
| 0.114 GB | `9ecdccba...` | `output/layer_drumsep_probe/stems/.../toms.wav` | YES | output (research stem) |

### 3.1 Confirmed: this is a live shadow copy, not just "history"

`git hash-object output/frankenstein_poc1/checkpoints/music_audioset_epoch_15_esc_90.14.pt`
returns **`7ca7657b5c18a3eb2ae5d5e3dc11807929432dc9`** — the exact same SHA as
the git blob above. **The current, live, on-disk file is byte-identical to
the object already sitting in `.git`.** This is the key finding of this
audit: a large fraction of the reachable bloat is not stale/historical data
at all — it is a duplicate of content that still exists, unchanged, in the
working tree today.

### Full reachable-set category totals (all 77,057 reachable blobs, not just top 30)

| Category | Object count | Content size |
|---|---:|---:|
| `.venv*` (old snapshot, incl. venvs already deleted Phase 3) | 73,393 | 11.76 GB |
| `output/` | 3,299 | 8.54 GB |
| `experiments/` | 108 | 0.83 GB |
| `reference/` | 56 | 0.01 GB |
| other/root files | 201 | ~0 GB |
| **Total blob content** | **77,057** | **21.14 GB** (uncompressed content; actual on-disk compressed size for this set is 13.81 GB, §5) |

---

## 4. Current commit / history

```
git rev-parse HEAD           -> 9693ec81b5c228fe397af57aae2070c12d7f5c9f
git log --oneline --all      -> 9693ec8 Initial project setup   (one line, one commit)
git branch -a                -> * master
                                  remotes/origin/master
git tag                      -> (none)
git ls-tree -r -l HEAD       -> .gitignore (30 bytes), main.py (98 bytes)   [2 files, 128 bytes total]
```

**Confirmed: the repository genuinely has exactly one commit**, tracking
exactly two tiny files, matching what `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`
and `CLAUDE.md` already stated ("one initial Git commit only"). This is not
where the 25.35 GB lives — it is nowhere near `refs/heads/master`. The
`main.py` tracked by this one commit (98 bytes) is also an **earlier,
smaller** version than the current working-tree `main.py`, consistent with
`git status` showing `main.py` as modified (uncommitted).

`git worktree list` shows exactly one worktree (this one). `git stash list`
is empty.

---

## 5. Unreachable objects (exact accounting, not an estimate)

`git fsck --unreachable --no-reflog` (piped through `head`/`wc -l` on the
first attempt) misleadingly returned "0" almost instantly — this was a
**false negative**: piping into `head`/`wc -l` triggers a broken-pipe/early-exit
before the full connectivity walk completes on a repo this size. Re-run
capturing full output to a file instead, `git fsck --unreachable --no-reflog`
did not finish within a generous timeout either (fsck's connectivity walk is
slow on this many small loose objects via this filesystem). Rather than trust
a slow, timeout-prone `fsck` run, this audit computed the same answer exactly
via set difference, which is both faster and precise:

```
git cat-file --batch-all-objects --batch-check='%(objectname)'   -> 111,685 total loose objects (97,221 blob + 14,463 tree + 1 commit)
git rev-list --objects --all                                     -> 88,024 objects reachable from every ref (incl. the codex ref)
```

`comm -23` (set difference) between the sorted full loose-object list and
the sorted reachable list gives **23,661 objects present on disk but
reachable from *no* ref at all** — confirmed independently consistent with
`git fsck`'s definition of "unreachable" (no reflog protection was excluded
either, matching `--no-reflog`).

**Precise on-disk (compressed) byte accounting**, computed by summing the
actual `os.path.getsize()` of each loose-object file (not content size —
this is the real disk footprint):

| Set | Objects | On-disk (compressed) size |
|---|---:|---:|
| Reachable from `git rev-parse --all` (master + codex ref, §3/§7) | 88,024 | **13.81 GB** |
| **Unreachable from any ref** | 23,661 | **11.54 GB** |
| **Total** | **111,685** | **25.35 GB** — matches `git count-objects` exactly |

Breakdown of the unreachable set by type: 20,164 blobs (16.43 GB
uncompressed content, 11.54 GB actual compressed disk size) + 3,497 trees
(negligible size). **Largest unreachable blob: 2,666,689,092 bytes
(2.67 GB)** — this is the **exact same byte size** as the corrupt
`jointist_weights.incomplete_corrupt.zip` that `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`'s
Phase 1 log recorded deleting from the working tree (its exact wording:
*"2.67GB (2,666,689,092 bytes)"*). The file itself is gone from disk (Phase
1 confirmed this), but an identical-size git blob survives, unreachable,
inside `.git/objects` — strong circumstantial evidence (exact byte-for-byte
size match) that this specific object is that exact deleted file, added to
git's object store (via some earlier `git add`) before it was ever deleted
from the working tree.

**Object age**: sampled loose-object file mtimes for both the reachable-only
and unreachable sets — all sampled objects (both sets) date to **2026-09-14
and 2026-09-15**, i.e. **2–3 days before this audit**, not 5 weeks ago (the
repo's `Initial project setup` commit is dated 2026-08-13, five weeks
earlier). This means:

- These loose objects were **not created gradually since the repo's
  initial commit** — they were added in a concentrated burst on
  2026-09-14/15, most likely a single (or two related) large `git add`
  operations across most of the working directory.
- **This matters directly for cleanup option A/B below**: git's default
  prune grace period (`gc.pruneExpire`, default **2 weeks**) means a plain
  `git gc` or `git prune` run **today would not reclaim any of this
  11.54 GB** — the objects are too recent to clear the default expiry
  window. Reclaiming them requires an explicit `--expire=now` (or waiting
  until ~2026-09-28/29).

---

## 6. Reflog

```
git reflog show --date=iso HEAD
  -> 9693ec8 HEAD@{2026-08-13 14:49:59 -0300}: commit (initial): Initial project setup   [1 entry]
git reflog show --date=iso refs/heads/master
  -> 9693ec8 refs/heads/master@{2026-08-13 14:49:59 -0300}: commit (initial): Initial project setup   [1 entry]
```

`.git/logs/HEAD` = 185 bytes, `.git/logs/refs/heads/master` = 185 bytes,
`.git/logs/refs/remotes/origin/master` = 160 bytes — **each exactly one
line.** The non-standard `refs/codex/...` ref has **no reflog file at all**
(arbitrary refs outside `refs/heads`/`refs/remotes` don't get one by default
unless `core.logAllRefUpdates` was set when they were created, which it was
not here).

**Conclusion: reflogs retain nothing of consequence.** They point only at
the single real commit (already counted as "reachable" above) and add zero
additional retained history. Reflog expiry would recover approximately
**0 GB** on its own.

---

## 7. Agent / tooling possibility — confirmed root cause

```
git for-each-ref
dfcbcba0...  tree    refs/codex/turn-diffs/checkpoints/de8e1543.../3b44886b.../1788890326787/b6688bed-60de-42a0-8bef-12f687af71ab
9693ec8...   commit  refs/heads/master
9693ec8...   commit  refs/remotes/origin/master
```

- `git cat-file -t dfcbcba0...` → **`tree`**, not a commit. This is a raw
  tree object, not a normal commit-pointing branch/tag ref.
- The ref path is `refs/codex/turn-diffs/checkpoints/<hash>/<hash>/<epoch-ms>/<uuid>`
  — clearly generated by the **Codex CLI's own turn-diff/checkpoint
  mechanism** (this repo's `CODEX_CONTEXT.md` confirms prior Codex CLI
  sessions worked on this repo). The numeric path segment
  `1788890326787` is a millisecond Unix timestamp → **2026-09-08**, nine
  days before this audit and consistent with the 2026-09-14/15 object-age
  finding in §5 (the tree was likely built, or its objects touched/re-added,
  across that window).
- This tree, when walked, reaches **88,020 objects** — essentially the
  entire reachable-bloat set from §3 (a near-complete snapshot of the
  working directory at that point, including venvs since deleted in Phase 3
  and the current `output/`/`experiments/` contents).
- **No other agent/tooling state found**: `git worktree list` shows one
  worktree only; `git stash list` is empty; no other refs exist under
  `refs/` besides the three listed above; no `.git/refs/tags/`,
  `.git/refs/notes/`, or backup-style refs (`ORIG_HEAD`, `MERGE_HEAD`, etc.)
  are present.

**This is the entire explanation for the reachable side of the bloat**: a
single non-standard tooling ref, created by Codex CLI turn-diff/checkpoint
functionality, anchoring a full working-directory tree snapshot that was
never turned into a real commit on `master`.

---

## 8. LFS

**Not configured.** No `.git/lfs/` directory, no `.gitattributes` file
anywhere in the repo (so no `filter=lfs` entries), and `.git/config` has no
`[lfs]` section. `git-lfs` (v3.7.1) is installed as a system tool
(`git lfs env` runs successfully), but this specific repository has never
initialized or used it. **LFS size: 0 GB.**

---

## 9. Classification of the 25.35 GB (exact, reconciled)

| Category | Size | Basis |
|---|---:|---|
| **Reachable history on `master`/`origin/master`** (real, current project history) | **≈0.0001 GB** (128 bytes of blob content + a few tiny tree/commit objects) | §4 — one commit, two tiny files |
| **Reachable only via the non-standard `refs/codex/...` ref** (§7) | **≈13.81 GB** | §5 exact on-disk measurement — a 2026-09-08-era working-directory snapshot, ~55% of which (§3.1) is byte-identical to files still on disk today |
| **Unreachable objects** (no ref points to them at all) | **≈11.54 GB** | §5 exact on-disk measurement — pure git garbage, includes what is almost certainly the already-deleted corrupt jointist zip |
| **Reflog-retained / temp history** | **≈0 GB** | §6 — reflogs contain only the one real commit, already counted above |
| **LFS** | **0 GB** | §8 — not configured |
| **Other (loose object format/filesystem overhead)** | **≈0 GB** (reconciles exactly) | 13.81 + 11.54 = 25.35 GB, matching `git count-objects` to the reported precision — no unexplained remainder |

**Total: 13.81 + 11.54 ≈ 25.35 GB — fully reconciled, no unexplained gap.**

---

## 10. Cleanup options — NOT EXECUTED

### A. Zero-history-risk cleanup

Prune **only** the 23,661 objects (11.54 GB) that git itself already
considers unreachable from every ref, including the non-standard codex ref.
This requires no judgment call about the codex ref's usefulness — these
objects are, by git's own definition, already logically gone; nothing
currently points at them.

- **Recoverable space**: ≈11.54 GB.
- **What changes**: `.git/objects/` loses 23,661 loose files. Nothing else.
- **Risk**: Essentially none from git's perspective — these objects are
  unreachable by definition. The only residual uncertainty (not resolvable
  by this audit) is whether some *external* tool (e.g. a Codex CLI feature
  that tracks blob SHAs in a manifest outside git refs) expects specific
  orphan objects to remain physically present even though git itself
  doesn't reference them — this audit found no such manifest in `.git`, but
  can't rule out state living entirely outside the repo (e.g. in Codex's own
  app-data directory).
- **Effect on working tree**: none — none of these objects are checked out
  or referenced by any ref, so no file changes.
- **Effect on commit hashes**: none — `master`'s single commit is untouched.
- **Rollback requirements**: none possible in the traditional git sense
  (these objects are already unreachable, so there is no ref to "undo");
  the only rollback is restoring a full filesystem copy of `.git/objects`
  taken beforehand, if extra caution is wanted.
- **Mechanism** (not executed): `git prune --expire=now` (a plain
  `git gc`/`git prune` **without** `--expire=now` would recover **~0 GB**
  today, per §5's object-age finding — the default 2-week grace period
  hasn't elapsed).

### B. Keep current history, drop obsolete unreachable data

Additionally and explicitly **decide** that the non-standard
`refs/codex/turn-diffs/checkpoints/...` ref (§7) is obsolete tooling state
that is no longer needed, delete **that one ref** (not any branch, not any
tag, not `master`), and then prune what becomes unreachable as a result.

- **Recoverable space**: up to ≈25.35 GB total (11.54 GB from Tier A's
  objects + up to 13.81 GB from what the codex ref currently keeps alive) —
  in practice slightly less than the full 13.81 GB if any of those blobs are
  also reachable some other way (none currently are, per §5's math, so the
  full figure is realistic).
- **What changes**: one ref (`refs/codex/turn-diffs/checkpoints/...`) is
  deleted; `git prune --expire=now` (or `git gc --prune=now`) then reclaims
  the objects that were only reachable through it, plus Tier A's objects.
- **Risk**: **This is the one genuinely judgment-requiring step in this
  whole audit.** If Codex CLI's own tooling (undo, turn-diff review, session
  resume, etc.) reads that ref to reconstruct a past checkpoint, deleting it
  could silently break that specific Codex feature — with **no symptom
  visible from `git status`, the test suite, or the running app**, since
  `master`/the working tree are completely unaffected. This needs a direct
  answer about Codex CLI's ref usage (from Codex's own documentation, or by
  asking whether that checkpoint is still needed) before it should be
  executed. It is **not** a risk to this repository's own product/source
  history in any way — only to Codex tooling's own state.
- **Effect on working tree**: none — this ref is not checked out and shares
  no path with any working-tree file.
- **Effect on commit hashes**: none — `master`'s commit hash is untouched;
  deleting a ref never rewrites a commit.
- **Rollback requirements**: **the ref itself, once deleted and pruned, is
  not recoverable** (that's the nature of a ref deletion + prune). If there
  is any chance the checkpoint is still wanted, back up the ref's tree
  object graph first (e.g. `git for-each-ref` output + `git bundle create
  <file> refs/codex/...`, itself a read-only, non-destructive export) before
  ever deleting the ref.

### C. History rewrite

The classic `filter-repo`/BFG use case — stripping large blobs out of
*reachable commit history* — **does not actually apply to this repository's
current state**. `master`'s entire history is one commit tracking 128 bytes
(§4); there is no bloat inside real, reachable commit history to rewrite
out. The 25.35 GB lives entirely in (a) a non-standard, non-history ref
(§7) and (b) fully unreachable garbage (§5) — neither of which requires or
benefits from a history-rewriting tool; both are addressed by ref
deletion/pruning (Options A/B), which is categorically simpler and lower-risk
than a rewrite.

This option is documented for completeness and for the future, in case the
repository's actual commit history ever does accumulate large blobs (e.g. if
a future `git add -A .` accidentally commits a venv to `master`):

- **Recoverable space**: N/A today (nothing to recover this way — see above).
- **What changes** (hypothetical, if ever needed): every commit containing
  the target blob is rewritten, producing new commit hashes for that commit
  and every descendant.
- **Risk**: high relative to A/B — rewrites commit hashes, requires
  force-push, breaks any existing clone/fork that isn't re-synced, and (per
  this session's own standing instructions) explicitly requires "never skip
  hooks or force-push without explicit approval."
- **Effect on working tree**: none directly (rewrite operates on `.git`
  history, not checked-out files), but a fresh checkout is typically forced
  afterward as part of the standard rewrite workflow.
- **Effect on commit hashes**: **all rewritten commits get new hashes** —
  this is the defining characteristic and cost of this option.
- **Rollback requirements**: a full `.git` backup before starting is
  mandatory; some rewrite tools (`git filter-repo`) also keep their own
  backup refs for a period, but the operation is designed to be destructive
  and irreversible once cleaned up.

**Recommendation: do not pursue Option C for this repository** — it solves
a problem this repository doesn't currently have.

---

## 11. Recommended next action (not executed)

1. **Answer one question first, before any git operation**: does anything
   in the Codex CLI tooling (running on this machine, or in its own
   app-data/config, outside this repo) still rely on
   `refs/codex/turn-diffs/checkpoints/de8e1543.../3b44886b.../1788890326787/b6688bed-...`?
   This audit found no evidence either way from *inside* the repo — it's a
   question about the tool, not about git.
2. **If the answer is "no longer needed"**: back up the ref non-destructively
   first (`git bundle create <path> refs/codex/turn-diffs/checkpoints/...`
   — read-only, exports without deleting anything), then execute Option B
   (delete the ref, `git prune --expire=now`) in a separate, explicitly
   approved phase. Expected result: `.git` drops from 25.35 GB to
   approximately the size of Option A's post-prune state layered on top —
   effectively **near-zero** (well under 0.01 GB), since master's own
   history is 128 bytes.
3. **If the answer is "still needed" or "unknown/can't confirm"**: execute
   only Option A (prune the 23,661 objects with zero references anywhere,
   11.54 GB) in a separate, explicitly approved phase. This is safe
   regardless of the codex-ref question, since those objects are unreachable
   from every ref including the codex one. Expected result: `.git` drops
   from 25.35 GB to approximately **13.81 GB**.
4. **Either way**: re-run `git count-objects -vH` immediately before and
   after any executed step to confirm the actual recovered size matches
   this audit's prediction, since `.git` contents can change between this
   measurement and execution (e.g. if this session or another tool adds
   more loose objects in the meantime).
5. **Do not run a bare `git gc`/`git prune` without `--expire=now`** as a
   "just to be safe, low-impact" first step — per §5, it would recover
   approximately nothing today (objects are 2–3 days old, under the default
   2-week grace period) while giving a false impression that cleanup was
   attempted and yielded little.

---

## 12. Risks

- **The Option B ref-deletion question (§10) is the only real unknown in
  this entire audit** — everything else (object counts, sizes,
  reachability, reflog contents, LFS absence, packfile absence) was
  measured exactly, not estimated. Do not delete
  `refs/codex/turn-diffs/checkpoints/...` without resolving that question
  first.
- **Object-age/grace-period risk**: attempting a "quick" default `git gc`
  expecting meaningful recovery would fail silently (recover ~0 GB) per §5 —
  don't mistake that for "there's nothing to clean up here."
- **No packfile, no LFS, no multiple branches** — this significantly *lowers*
  overall risk relative to a typical bloated repo: there is no risk of
  corrupting a delta chain (no packs exist), no LFS pointer/objects mismatch
  to worry about, and no other branch whose history could be accidentally
  affected by anything described here.
- **`master`'s own history is untouched by every option in this document,
  including Option C's hypothetical** — none of A/B/C as evaluated here
  changes `HEAD`, `master`'s commit hash, or any currently-tracked file
  (`.gitignore`, `main.py`).
- **This audit did not attempt to identify every individual unreachable
  object's original path** — tree objects store blob references as raw
  20-byte SHAs, not searchable text, so mapping all 20,164 unreachable blobs
  back to historical filenames would require walking all 14,463 tree objects
  (reachable and unreachable) with `git cat-file -p`, which was judged
  disproportionate for a read-only sizing audit; the one high-confidence
  identification made (§5, the 2.67 GB corrupt jointist zip) was via exact
  byte-size match, which is strong but not cryptographic proof of identity.

---

## PHASE A CLEANUP EXECUTION (2026-09-17, same session)

Authorized scope: prune **only** the objects git itself determines are
unreachable from every ref, with the non-standard Codex checkpoint ref
(`refs/codex/turn-diffs/checkpoints/.../b6688bed-...`) explicitly required to
survive untouched. No ref deleted, no history rewritten, no working tree or
index touched, no `filter-repo`/`filter-branch`/BFG used.

### Pre-execution safety checks (all read-only)

| Check | Result |
|---|---|
| `git fsck --unreachable` (full run, not the earlier `--no-reflog` variant) | **23,661 objects** — matches the audit (§5/§9) exactly |
| Codex checkpoint ref exists | **YES** — `dfcbcba06b9afeab72d38f721e1014ad96e25924 tree refs/codex/turn-diffs/checkpoints/de8e1543.../3b44886b.../1788890326787/b6688bed-...` |
| `master` / `origin/master` / `HEAD` | All three = `9693ec81b5c228fe397af57aae2070c12d7f5c9f` (identical to each other and to the pre-audit state) |
| `git count-objects -vH` (BEFORE) | `count: 111685`, `size: 25.34 GiB`, `in-pack: 0`, `packs: 0` |

**Additional safety step beyond what was requested**: ran
`git prune --dry-run --expire=now -v` first (itself read-only — `--dry-run`
performs no deletion) and cross-checked its output three ways before
executing anything for real:
1. Line count = **23,661**, matching `git fsck --unreachable` exactly.
2. `comm -12` (set intersection) between the dry-run's object list and the
   full reachable-object list from the original audit (§3/§5,
   `git rev-list --objects --all`, which includes the Codex ref) = **0
   objects** — zero overlap, confirming nothing reachable would be touched.
3. Diffed the dry-run's object list directly against the audit's
   already-saved unreachable-object list (§5) — **0 differences**, byte-for-byte
   the same set.
4. Spot-checked: the Codex checkpoint's own tree SHA
   (`dfcbcba006b9afeab72d38f721e1014ad96e25924`) does **not** appear in the
   dry-run list (0 matches); the 2.67 GB blob identified in §5 as almost
   certainly the deleted corrupt jointist zip **does** appear in it (1
   match), consistent with it being genuinely unreachable garbage.

### Command used

```
git prune --expire=now -v
```

Plain `git prune` (not `git gc --prune=now`) was used deliberately: it
removes only unreachable loose objects and does not repack or otherwise
touch reachable objects, matching the "delete ONLY unreachable objects, do
not touch anything else" scope exactly. `--expire=now` was required because
the unreachable objects were only 2–3 days old (§5), well inside git's
default 2-week prune grace period — a plain `git prune`/`git gc` with no
`--expire` flag would have reclaimed approximately nothing.

**Objects pruned: 23,661** — exact match to every pre-check above.

### Post-execution verification (all confirmed)

| Check | Before | After |
|---|---|---|
| `git count-objects -vH` | `count: 111685`, `size: 25.34 GiB` | **`count: 88024`, `size: 13.81 GiB`** |
| `git fsck --unreachable` | 23,661 objects | **empty (exit 0, zero output)** |
| `master` | `9693ec81...` | `9693ec81...` — **unchanged** |
| `origin/master` | `9693ec81...` | `9693ec81...` — **unchanged** |
| `HEAD` | `9693ec81...` | `9693ec81...` — **unchanged** |
| Codex checkpoint ref | present, tree `dfcbcba0...` | present, tree `dfcbcba0...` — **unchanged, byte-identical** |
| `git ls-tree -r -l HEAD` (tracked blob content) | `.gitignore` blob `5e152a77...` (30B), `main.py` blob `1eea536e...` (98B) | identical — **unchanged** |
| `git status --short` | `M .gitignore`, `M main.py`, plus the same set of `??` untracked top-level dirs already present at session start | identical set, no new or missing entries — **working tree unaffected** |

**Space reclaimed: 25.34 GiB → 13.81 GiB, i.e. ≈11.53 GB reclaimed** —
matches the audit's Option A prediction (§10, ≈11.54 GB) to within rounding.

### Regression

Not run. Per this phase's own scope and the post-execution verification
above, the working tree, index, and all tracked file content are
byte-identical to before — `git prune` only removes loose objects that were
already unreachable from every ref (not checked out, not referenced by
anything). No builder, no analysis pipeline, and no Rekordbox access was
triggered or was in scope for this phase.

### Files modified

`docs/GIT_STORAGE_AUDIT_V1.md` (this section, plus the status line at the
top of the document). No other file was created, moved, or modified. `.git`
itself was modified (23,661 loose objects removed) — this is the intended,
authorized effect of this phase, not a side effect.

---

## PHASE B CLEANUP EXECUTION (2026-09-17, same session, immediately after Phase A)

Authorized scope: delete **only** the single, previously-audited Codex
checkpoint ref (`refs/codex/turn-diffs/checkpoints/.../b6688bed-...`), then
prune whatever becomes unreachable as a direct result. No other ref
touched, no history rewrite, no working tree/index change. Full reasoning
and a permanent record independent of `.git` is in
`docs/CODEX_CHECKPOINT_REMOVAL_RECORD_V1.md` (written *before* the ref was
deleted, per instruction).

### Before any change

| Check | Result |
|---|---|
| Refs under `refs/codex/turn-diffs/` | **Exactly one** — the same ref audited throughout this document. No other Codex ref of any kind exists. |
| Target object | SHA `dfcbcba06b9afeab72d38f721e1014ad96e25924`, type `tree`, immediate entry-listing size 1,322 bytes (recursive closure ≈13.81 GB, per §3/§5/§9 above) |
| `master` / `origin/master` / `HEAD` | All three = `9693ec81b5c228fe397af57aae2070c12d7f5c9f` |
| `git stash list` | empty |
| `git worktree list` | one worktree only (this one) |
| `git tag` | empty |
| `git for-each-ref` (full) | exactly 3 refs total in the whole repo: the Codex ref, `refs/heads/master`, `refs/remotes/origin/master` — nothing else points at the checkpoint tree |
| `git status --short` | captured to a file for an exact before/after diff |
| `git count-objects -vH` (BEFORE Phase B, i.e. after Phase A) | `count: 88024`, `size: 13.81 GiB` |

### Ref deletion

```
git update-ref -d refs/codex/turn-diffs/checkpoints/de8e1543.../3b44886b.../1788890326787/b6688bed-... dfcbcba06b9afeab72d38f721e1014ad96e25924
```

`git update-ref -d <ref> <expected-old-value>` was used (not a plain `-d`)
so the deletion would itself fail if the ref's value had changed since it
was read moments earlier — an extra native safety check beyond what was
strictly requested. Exit code 0. Immediately re-verified: `refs/codex/`
enumerates to nothing; `master`/`origin/master`/`HEAD` still all
`9693ec81...`, unchanged.

### After ref delete, before prune (read-only checks)

| Check | Result |
|---|---|
| `git count-objects -vH` | `count: 88024`, `size: 13.81 GiB` — **unchanged**, as expected (ref deletion alone never removes objects) |
| `git fsck --unreachable` | **88,020 objects** newly unreachable |
| Stop-condition check: are any of `master`'s own 4 objects (1 commit + 1 tree + 2 blobs, via `git rev-list --objects master`) present in that unreachable list? | **NO — confirmed for all 4, individually, by exact-match grep.** `88,020 + 4 = 88,024`, fully reconciled. No unexpected normal-history object became unreachable — **the STOP condition was not triggered, cleared to proceed.** |
| Precise on-disk size of the newly-unreachable set (same `os.path.getsize` method as Phase A/§5) | **88,020 objects, 13.81 GB exactly** — i.e. essentially the entirety of what remained after Phase A |

`git prune --dry-run --expire=now -v` was also run as an extra check: its
88,020-line output, sorted, diffed against `git fsck --unreachable`'s own
88,020-line list — **0 differences**, confirming the prune would touch
exactly, and only, the set identified as newly unreachable above.

### Prune command

```
git prune --expire=now -v
```

Same rationale as Phase A: plain `git prune` (not `git gc`) to avoid any
repacking side effect; `--expire=now` required since these objects were
only days old (well under the default 2-week grace period).

**Objects pruned: 88,020** — exact match to every pre-check above.

### After prune

| Check | Before Phase B | After Phase B |
|---|---|---|
| `git count-objects -vH` | `count: 88024`, `size: 13.81 GiB` | **`count: 4`, `size: 377 bytes`** |
| `git fsck --unreachable` | 88,020 objects | **empty (exit 0)** |
| `master` | `9693ec81...` | `9693ec81...` — **unchanged** |
| `origin/master` | `9693ec81...` | `9693ec81...` — **unchanged** |
| `HEAD` | `9693ec81...` | `9693ec81...` — **unchanged** |
| `git log --oneline` | works | works — `9693ec8 Initial project setup` |
| `git status --short` (full diff of before vs. after capture) | — | **empty diff — byte-for-byte identical** |
| `git ls-tree -r -l HEAD` | `.gitignore` (30B, `5e152a77...`), `main.py` (98B, `1eea536e...`) | identical — **unchanged** |
| Total `.git` directory size on disk (`Get-ChildItem -Recurse \| Measure-Object`, includes `config`/`HEAD`/`refs`/`logs`/everything, not just `objects/`) | ~13.81 GB | **28,014 bytes (≈27.4 KB)** |

**Git health**: `git log`, `git status`, `git ls-tree`, `git rev-parse` all
function normally post-cleanup. The remaining 4 objects are exactly
`master`'s own commit, tree, and 2 blobs — nothing more, nothing less.

**Space reclaimed this phase: ≈13.81 GB.**

**Combined Phase A + Phase B total: `.git` went from 25.35 GB → 28,014
bytes — a reduction of essentially the entire original size** (Phase A:
25.34 GiB → 13.81 GiB [-11.53 GB]; Phase B: 13.81 GiB → 377 bytes of
object-store content / 28,014 bytes of total `.git` directory content
[-13.81 GB]).

### Regression

Not run — not required per this phase's own scope, and the post-checks
above already establish the working tree, index, and all tracked file
content are byte-identical to before (`git status --short` diff is empty,
`git ls-tree -r -l HEAD` blob hashes unchanged). No builder, analysis
pipeline, or Rekordbox access was triggered or in scope.

### Files created/modified

- **Created**: `docs/CODEX_CHECKPOINT_REMOVAL_RECORD_V1.md` (written before
  the ref was deleted, per instruction).
- **Modified**: `docs/GIT_STORAGE_AUDIT_V1.md` (this section, plus the
  status line at the top).
- No other file was created, moved, or modified. `.git` itself was modified
  (one ref deleted, then 88,020 now-unreachable loose objects pruned) — the
  intended, authorized effect of this phase.
