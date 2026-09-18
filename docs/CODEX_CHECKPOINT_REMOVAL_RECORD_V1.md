# Codex Checkpoint Ref Removal Record V1

This is a small, permanent record of a single git ref deletion performed as
Phase B of the git storage cleanup (`docs/GIT_STORAGE_AUDIT_V1.md`). It
exists so the fact and reasoning of this removal survive independently of
`.git` internals, which by design no longer retain any trace of the deleted
ref after pruning.

## What was removed

- **Exact ref name**:
  `refs/codex/turn-diffs/checkpoints/de8e1543a62572650281c1d106b87da0e16dc6a4742189b7c8ffd03252ba29f4/3b44886b5065258f3faf4ce6b79901de2fba53abef646c2904b74e521795289b/1788890326787/b6688bed-60de-42a0-8bef-12f687af71ab`
- **Target object SHA**: `dfcbcba06b9afeab72d38f721e1014ad96e25924`
- **Object type**: `tree` (not a commit — confirmed via `git cat-file -t`)
- **Immediate tree object size**: 1,322 bytes (its own entry listing; the
  full recursive object graph it anchored was ≈13.81 GB — see
  `docs/GIT_STORAGE_AUDIT_V1.md` §3/§5/§9 for the full accounting)
- **Ref path decoding**: the numeric path segment `1788890326787` is a
  millisecond Unix timestamp → **2026-09-08 UTC-ish**, i.e. this checkpoint
  was created by a Codex CLI turn-diff/checkpoint operation approximately
  nine days before this removal.

## Timestamp of this removal

2026-09-17, this session (immediately following Phase A of the git storage
cleanup, same day).

## Reason for removal

1. `docs/GIT_STORAGE_AUDIT_V1.md` (full read-only audit, same day) confirmed
   this ref was the **sole reason** essentially all of the repository's
   remaining `.git` bloat after Phase A (≈13.81 GB) was classified as
   "reachable": it pointed at a raw tree object (not a commit reachable from
   `master`), created by Codex CLI's own turn-diff/checkpoint tooling as an
   internal/local snapshot mechanism — never part of this project's real
   commit history.
2. `master`'s actual, real history is one commit tracking 128 bytes
   (`.gitignore` + an old `main.py`) — this checkpoint tree was never a
   parent, child, or otherwise structurally connected to that history.
3. Confirmed via `git hash-object` (§3.1 of the audit) that a large fraction
   of what this checkpoint anchored is **byte-identical to files still
   present in the current working tree** (e.g.
   `output/frankenstein_poc1/checkpoints/music_audioset_epoch_15_esc_90.14.pt`)
   — i.e. it was a point-in-time copy of already-untracked, already-on-disk
   working-directory content, not unique historical information.
4. Confirmed, immediately before removal (this session): exactly one ref
   exists under `refs/codex/turn-diffs/` (this one); no stash, no additional
   worktrees, no tags, no other ref anywhere in the repository points at
   this tree or anything reachable from it.
5. This was an internal/local Codex CLI checkpoint artifact, not something
   this project's own tooling, tests, or product code reads — confirmed by
   the same audit's downstream-dependency reasoning (nothing under `src/`,
   `scripts/`, or `frontend/` references any `refs/codex/*` ref).

## `.git` size immediately before this removal

```
git count-objects -vH
count: 88024
size: 13.81 GiB
in-pack: 0
packs: 0
```

(This is the state *after* Phase A's unreachable-object prune, which
already removed a separate 11.54 GB of pure garbage unrelated to this ref —
see `docs/GIT_STORAGE_AUDIT_V1.md`'s Phase A execution log.)

## What was explicitly NOT done

- The ≈13.81 GB tree itself was **not** exported, copied, backed up, or
  archived anywhere (per instruction — this ref's content is a disposable,
  reconstructable working-directory snapshot, not irreplaceable data; every
  file it was later confirmed to reference either still exists on disk
  unchanged or corresponds to research/venv content already covered by this
  repo's separate disk-cleanup audit and reproducibility manifests).
- No other `refs/codex/*` ref was touched — only the single, exact,
  previously-audited ref above.
- No branch, tag, remote ref, reflog, the index, or any working-tree file
  was modified by this removal.

See `docs/GIT_STORAGE_AUDIT_V1.md`'s "PHASE B CLEANUP EXECUTION" section for
the full before/after measurements and verification of this removal.
