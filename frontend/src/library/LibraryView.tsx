// LIBRARY - real track list, sourced from the same review.entries "Para revisar" already uses (the ~249 real
// tracks PHA knows about), passed down from AppShell.tsx (one shared useReviewState() instance, so this view
// never re-pays the Python-spawning fetch on its own). Previously rendered MOCK_TRACKS (Shell V1 placeholder
// data, 6 fixed rows) - that's gone now; DJ metadata this view used to show (BPM/Key/Rating/Color/Comment) has
// no real source yet (ReviewEntry doesn't carry it), so those columns are dropped rather than shown empty/faked.
//
// User-defined libraries (custom name, create/rename/delete, move tracks one at a time or in bulk) are a SEPARATE,
// purely organizational concept from the internal "old"/"new"/"dev" `source` tag on ReviewEntry (which analysis
// pipeline produced this track's proposed cues) - that tag is never shown here at all, on purpose: it's plumbing,
// not something the user organizes by. Libraries are the opposite: entirely user-owned, starting empty (every
// track "Unassigned" until the user sorts them). See track_libraries.py and libraryState.ts.
import { useEffect, useRef, useState, type ReactNode, type CSSProperties } from 'react'
import { Pencil, Plus, Trash2, X } from 'lucide-react'
import { colors, inputStyle, buttonPrimary, buttonSmall, pageContentStyle, segmentedItem } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { decisionLabel, libraryCounts, normalizePath, splitArtistTitle, unassignedCount, type ReviewEntry } from '../prepare/reviewLogic'
import type { ReviewState } from '../prepare/ReviewSection'
import WriteMarkPill from '../prepare/WriteMarkPill'
import type { LibraryState } from './libraryState'
import { useAvailableListHeight } from '../app/useAvailableListHeight'
import { SkeletonRows } from '../app/LoadingSkeleton'

/** null = "All", 'unassigned' = no library, otherwise a library id. */
type LibraryFilter = null | 'unassigned' | string

const smallBtn = buttonSmall

const th: CSSProperties = { padding: '10px 12px', fontWeight: 700, letterSpacing: '0.04em', whiteSpace: 'nowrap' }
const td: CSSProperties = { padding: '10px 12px', verticalAlign: 'middle' }
const tdSecondary: CSSProperties = { ...td, color: colors.textFaint, fontSize: 12 }

// Hover highlight is a global CSS rule (motion.css's `tbody tr:hover`, matching colors.card) rather than
// useState/onMouseEnter/onMouseLeave - real :hover animates on its own, no JS needed.
function LibraryRow({ children }: { children: ReactNode }) {
  return <tr style={{ borderBottom: `1px solid ${colors.rowDivider}` }}>{children}</tr>
}

/** Reuses decisionLabel (reviewLogic.ts, already covers "Decisión vieja"/pending/approved/corrected) rather than
 * inventing a second status vocabulary here - color-coded by the same tiers Pipeline's StageTracker uses. */
function StatusPill({ entry }: { entry: ReviewEntry }) {
  const label = entry.decision.status === 'pending' && entry.proposedCues === 0 ? 'Sin cues' : decisionLabel(entry)
  const color = entry.stale ? colors.warn : entry.decision.status === 'approved' ? colors.approved : entry.proposedCues > 0 ? colors.computed : colors.textFaint
  return <span style={{ fontSize: 10.5, fontWeight: 700, padding: '2px 8px', borderRadius: 999, background: colors.inputBg, color }}>{label}</span>
}

// 2026-10-07 (Discover "Fase 1" point 4): where a Discover-imported track stands in the (future, not yet
// implemented) "Enviar a Rekordbox" flow - null (no chip at all) for any track that never went through Discover's
// import ("importado" must never be confused with "este track no tiene este dato"). Only 'imported' can occur
// today; the other two values exist in the Registry schema already for the phases this one doesn't build yet.
const REKORDBOX_STATUS_LABEL: Record<string, string> = { imported: 'Importado', sent_pending_analysis: 'Enviado', analyzed: 'Analizado' }

function RekordboxStatusChip({ status }: { status: string | null }) {
  if (!status) return null
  return <span style={{ fontSize: 10.5, fontWeight: 700, padding: '2px 8px', borderRadius: 999, background: colors.inputBg, color: colors.textDim }}>{REKORDBOX_STATUS_LABEL[status] ?? status}</span>
}

/** Inline "+ New library" - a plain text field + Create button instead of window.prompt(), consistent with the
 * rest of the app's own small dialogs (BatchDeleteDialog, VocalSection's BatchDialog). */
function NewLibraryForm({ onCreate, onCancel }: { onCreate: (name: string) => void; onCancel: () => void }) {
  const [name, setName] = useState('')
  const submit = () => {
    if (name.trim()) onCreate(name.trim())
  }
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <input
        autoFocus
        placeholder="Library name"
        value={name}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') submit()
          if (e.key === 'Escape') onCancel()
        }}
        style={{ ...inputStyle, width: 160 }}
      />
      <button style={name.trim() ? buttonPrimary : { ...buttonPrimary, opacity: 0.5, cursor: 'default' }} disabled={!name.trim()} onClick={submit}>
        Create
      </button>
      <button style={smallBtn} onClick={onCancel}>
        <X size={12} />
      </button>
    </div>
  )
}

/** One library tab: name + count, with a pencil (inline rename) and trash (delete, confirmed) that only show on
 * hover-equivalent (always visible here, small enough not to clutter) - never for "All"/"Unassigned", which aren't
 * real libraries. */
function LibraryTab({ id, name, count, active, onSelect, onRename, onDelete }: {
  id: string
  name: string
  count: number
  active: boolean
  onSelect: () => void
  onRename: (name: string) => void
  onDelete: () => void
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(name)
  if (editing) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
        <input
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && draft.trim()) {
              onRename(draft.trim())
              setEditing(false)
            }
            if (e.key === 'Escape') {
              setDraft(name)
              setEditing(false)
            }
          }}
          style={{ ...inputStyle, width: 120, padding: '4px 8px' }}
        />
        <button style={smallBtn} onClick={() => { if (draft.trim()) { onRename(draft.trim()); setEditing(false) } }}>
          ✓
        </button>
      </div>
    )
  }
  return (
    <div style={{ display: 'flex', alignItems: 'center' }}>
      <button onClick={onSelect} style={segmentedItem(active)}>
        {name} ({count})
      </button>
      {active && (
        <div style={{ display: 'flex', gap: 2, marginLeft: 4 }}>
          <button title="Rename" style={{ ...smallBtn, padding: '4px 6px' }} onClick={() => { setDraft(name); setEditing(true) }}>
            <Pencil size={11} />
          </button>
          <button
            title="Delete library"
            style={{ ...smallBtn, padding: '4px 6px' }}
            onClick={() => {
              if (window.confirm(`Delete "${name}"? Its tracks go back to Unassigned - nothing else is lost.`)) onDelete()
            }}
          >
            <Trash2 size={11} />
          </button>
        </div>
      )}
    </div>
  )
}

export default function LibraryView({ review, libraries }: { review: ReviewState; libraries: LibraryState }) {
  const [libraryFilter, setLibraryFilter] = useState<LibraryFilter>(null)
  const [query, setQuery] = useState('')
  const [creating, setCreating] = useState(false)
  const [selectMode, setSelectMode] = useState(false)
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set())
  const [moveTarget, setMoveTarget] = useState('')
  // 2026-10-07 (Discover "Fase 1" point 4): normalized-audio-path -> rekordboxStatus, fetched once from the
  // Registry (same /api/tracks endpoint PrepareView's "Edit Sections" lookup already uses, never a second source
  // of truth). A path with no entry (or one with no discover_classification) simply isn't in this map.
  const [rekordboxStatusByPath, setRekordboxStatusByPath] = useState<Map<string, string>>(new Map())
  useEffect(() => {
    let cancelled = false
    fetch('/api/tracks')
      .then((r) => r.json())
      .then((body: { tracks?: Array<{ audioPath: string; rekordboxStatus: string | null }> }) => {
        if (cancelled) return
        const map = new Map<string, string>()
        for (const t of body.tracks ?? []) if (t.rekordboxStatus) map.set(normalizePath(t.audioPath), t.rekordboxStatus)
        setRekordboxStatusByPath(map)
      })
      .catch(() => { /* additive - Library still shows everything else without this chip */ })
    return () => { cancelled = true }
  }, [])
  // Same fixed-height, own-scrollbar treatment as Prepare's Finder/Review/Pipeline lists (useAvailableListHeight),
  // so Library reads as roughly the same height at a glance instead of growing to fit all ~249 rows.
  const sectionRef = useRef<HTMLDivElement>(null)
  const tableWrapRef = useRef<HTMLDivElement>(null)
  const tableMaxHeight = useAvailableListHeight(sectionRef, tableWrapRef)

  const counts = libraryCounts(review.entries, libraries.assignments)
  const unassigned = unassignedCount(review.entries, libraries.assignments)

  const entries = review.entries.filter((e) => {
    if (query && !e.name.toLowerCase().includes(query.toLowerCase())) return false
    if (libraryFilter === 'unassigned' && libraries.assignments[e.key]) return false
    if (libraryFilter && libraryFilter !== 'unassigned' && libraries.assignments[e.key] !== libraryFilter) return false
    return true
  })

  const toggleSelectMode = () => {
    setSelectMode((v) => !v)
    setSelectedKeys(new Set())
  }
  const toggleSelected = (key: string) => {
    setSelectedKeys((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const applyMove = () => {
    if (selectedKeys.size === 0 || !moveTarget) return
    const libraryId = moveTarget === 'unassigned' ? null : moveTarget
    void libraries.assign([...selectedKeys], libraryId).then((ok) => {
      if (ok) {
        setSelectedKeys(new Set())
        setSelectMode(false)
        setMoveTarget('')
      }
    })
  }

  return (
    <div ref={sectionRef} style={pageContentStyle}>
      <SectionHeader title="Library" subtitle={`${entries.length} of ${review.entries.length} tracks`} />

      <div style={{ display: 'flex', gap: 10, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <button onClick={() => setLibraryFilter(null)} style={segmentedItem(libraryFilter === null)}>
          All
        </button>
        <button onClick={() => setLibraryFilter('unassigned')} style={segmentedItem(libraryFilter === 'unassigned')}>
          Unassigned ({unassigned})
        </button>
        {libraries.libraries.map((lib) => (
          <LibraryTab
            key={lib.id}
            id={lib.id}
            name={lib.name}
            count={counts.get(lib.id) ?? 0}
            active={libraryFilter === lib.id}
            onSelect={() => setLibraryFilter(lib.id)}
            onRename={(name) => void libraries.rename(lib.id, name)}
            onDelete={() => {
              void libraries.remove(lib.id)
              if (libraryFilter === lib.id) setLibraryFilter(null)
            }}
          />
        ))}
        {creating ? (
          <NewLibraryForm
            onCancel={() => setCreating(false)}
            onCreate={(name) => {
              void libraries.create(name).then((lib) => {
                setCreating(false)
                if (lib) setLibraryFilter(lib.id)
              })
            }}
          />
        ) : (
          <button style={smallBtn} onClick={() => setCreating(true)}>
            <Plus size={12} style={{ marginRight: 4, verticalAlign: -1 }} />
            New library
          </button>
        )}
      </div>
      {libraries.error && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 10 }}>{libraries.error}</div>}

      <div style={{ display: 'flex', gap: 10, marginBottom: 18, flexWrap: 'wrap', alignItems: 'center' }}>
        <input placeholder="Search title or artist" value={query} onChange={(e) => setQuery(e.target.value)} style={{ ...inputStyle, maxWidth: 260 }} />
        <button style={selectMode ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn} onClick={toggleSelectMode}>
          {selectMode ? 'Cancel selection' : 'Select tracks'}
        </button>
        {selectMode && (
          <>
            <span style={{ fontSize: 11.5, color: colors.textFaint }}>{selectedKeys.size} selected</span>
            <select value={moveTarget} onChange={(e) => setMoveTarget(e.target.value)} style={{ ...inputStyle, width: 180 }}>
              <option value="">Move to…</option>
              <option value="unassigned">Unassigned</option>
              {libraries.libraries.map((lib) => (
                <option key={lib.id} value={lib.id}>
                  {lib.name}
                </option>
              ))}
            </select>
            <button
              style={selectedKeys.size && moveTarget ? buttonPrimary : { ...buttonPrimary, opacity: 0.5, cursor: 'default' }}
              disabled={!selectedKeys.size || !moveTarget}
              onClick={applyMove}
            >
              Move {selectedKeys.size || ''}
            </button>
          </>
        )}
      </div>

      <div ref={tableWrapRef} style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 14, maxHeight: tableMaxHeight, overflowY: 'auto', background: colors.bg }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5, tableLayout: 'fixed' }}>
          <colgroup>
            {selectMode && <col style={{ width: '4%' }} />}
            <col style={{ width: '32%' }} />
            <col style={{ width: '22%' }} />
            <col style={{ width: '9%' }} />
            <col style={{ width: '17%' }} />
            <col style={{ width: '16%' }} />
          </colgroup>
          <thead>
            <tr style={{ textAlign: 'left', color: colors.textFaint, borderBottom: `1px solid ${colors.divider}`, fontSize: 11, background: colors.bg, position: 'sticky', top: 0, zIndex: 1 }}>
              {selectMode && <th style={th} />}
              <th style={th}>Title</th>
              <th style={th}>Artist</th>
              <th style={th}>Cues</th>
              <th style={th}>Status</th>
              <th style={{ ...th, textAlign: 'right' }}>Library</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => {
              const { artist, title } = splitArtistTitle(e.name)
              const libId = libraries.assignments[e.key]
              const libName = libId ? (libraries.libraries.find((l) => l.id === libId)?.name ?? '—') : '—'
              return (
                <LibraryRow key={e.key}>
                  {selectMode && (
                    <td style={td}>
                      <input type="checkbox" checked={selectedKeys.has(e.key)} onChange={() => toggleSelected(e.key)} />
                    </td>
                  )}
                  <td style={{ ...td, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={e.name}>
                    {title}
                  </td>
                  <td style={{ ...td, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{artist || '—'}</td>
                  <td style={tdSecondary}>{e.proposedCues}</td>
                  <td style={td}>
                    <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                      <StatusPill entry={e} />
                      <WriteMarkPill entry={e} />
                      <RekordboxStatusChip status={rekordboxStatusByPath.get(normalizePath(e.path)) ?? null} />
                    </span>
                  </td>
                  <td style={{ ...tdSecondary, textAlign: 'right', color: libId ? colors.textDim : colors.textFaint }}>{libName}</td>
                </LibraryRow>
              )
            })}
            {entries.length === 0 && review.loading && (
              <tr>
                <td colSpan={selectMode ? 6 : 5} style={{ padding: 12 }}>
                  <SkeletonRows rows={6} height={32} gap={6} />
                </td>
              </tr>
            )}
            {entries.length === 0 && !review.loading && (
              <tr>
                <td colSpan={selectMode ? 6 : 5} style={{ padding: 24, textAlign: 'center', color: colors.textFaint }}>
                  No tracks match this filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
