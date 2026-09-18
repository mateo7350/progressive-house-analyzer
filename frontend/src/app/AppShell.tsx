// APP SHELL V1 - top-level navigation for the new product frontend.
// Owns navigation, layout, and section switching only. Never touches
// Trainer internals: MixTrainerApp is imported and rendered exactly as it
// already exists in mix-trainer/ - not modified, not copied.
import { useState } from 'react'
import { Library, Search, Wrench, Gamepad2, Settings as SettingsIcon } from 'lucide-react'
import LibraryView from '../library/LibraryView'
import DiscoverView from '../discover/DiscoverView'
import PrepareView from '../prepare/PrepareView'
import SettingsView from '../settings/SettingsView'
import MixTrainerApp from '../mix-trainer/MixTrainerApp'
import { colors, pageStyle } from './theme'

type Section = 'library' | 'discover' | 'prepare' | 'trainer' | 'settings'

const NAV_ITEMS: Array<{ id: Section; label: string; icon: typeof Library }> = [
  { id: 'library', label: 'Library', icon: Library },
  { id: 'discover', label: 'Discover', icon: Search },
  { id: 'prepare', label: 'Prepare', icon: Wrench },
  { id: 'trainer', label: 'Mix Trainer', icon: Gamepad2 },
  { id: 'settings', label: 'Settings', icon: SettingsIcon },
]

const SIDEBAR_WIDTH = 208

export default function AppShell() {
  const initial = (new URLSearchParams(window.location.search).get('section') as Section) || 'library'
  const [section, setSection] = useState<Section>(initial)

  return (
    <div style={{ ...pageStyle, minHeight: '100vh', display: 'flex' }}>
      <nav
        style={{
          width: SIDEBAR_WIDTH,
          flex: 'none',
          borderRight: `1px solid ${colors.cardBorder}`,
          padding: '22px 0',
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
        }}
      >
        <div
          style={{
            fontSize: 13,
            fontWeight: 700,
            letterSpacing: 1.5,
            color: colors.textDim,
            padding: '0 22px 22px',
            marginBottom: 6,
            borderBottom: `1px solid ${colors.cardBorder}`,
          }}
        >
          PHA
        </div>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon
          const active = section === item.id
          return (
            <button
              key={item.id}
              onClick={() => setSection(item.id)}
              style={{
                position: 'relative',
                display: 'flex',
                alignItems: 'center',
                gap: 11,
                background: active ? 'rgba(59,127,217,0.10)' : 'transparent',
                border: 'none',
                borderLeft: `2px solid ${active ? colors.accent : 'transparent'}`,
                color: active ? colors.text : colors.textDim,
                fontSize: 13,
                fontWeight: active ? 600 : 400,
                padding: '10px 22px',
                cursor: 'pointer',
                textAlign: 'left',
              }}
            >
              <Icon size={15} strokeWidth={active ? 2.25 : 1.75} color={active ? colors.accent : colors.textFaint} />
              {item.label}
            </button>
          )
        })}
      </nav>

      {/* Mix Trainer is a real conditional mount, same as every other
          section - leaving 'trainer' unmounts MixTrainerApp entirely
          (EXIT SESSION semantics, not hide-and-resume). Returning to
          Trainer always remounts fresh, so MixTrainerApp's own `screen`
          state starts back at 'menu' for free - no extra reset logic
          needed here. This also fixes a real bug: while the tree used to
          stay mounted forever under display:none, an in-progress game's
          CDJWaveform canvas could get measured (via its resize-on-redraw
          effect) while zero-sized/hidden and never recover a correct size
          on return. Its wrapper is intentionally left unconstrained (full
          remaining width) - the two-deck game layouts need it, unlike the
          other sections which share a centered CONTENT_MAX_WIDTH (see
          theme.ts). */}
      <main style={{ flex: 1, minWidth: 0, overflow: 'auto' }}>
        {section === 'library' && <LibraryView />}
        {section === 'discover' && <DiscoverView />}
        {section === 'prepare' && <PrepareView />}
        {section === 'settings' && <SettingsView />}
        {section === 'trainer' && <MixTrainerApp />}
      </main>
    </div>
  )
}
