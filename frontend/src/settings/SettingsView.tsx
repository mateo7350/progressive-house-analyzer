// Ajustes: appearance, the library folder, the Bandcamp account and the system check, one under the other.
import SectionHeader from '../app/SectionHeader'
import { pageContentStyle } from '../app/theme'
import HealthCheckPanel from '../prepare/HealthCheckPanel'
import { T } from '../texts'
import AppearanceSetting from './AppearanceSetting'
import BandcampAccountCard from './BandcampAccountCard'
import LibraryFolderCard from './LibraryFolderCard'
import StartOverCard from './StartOverCard'

export default function SettingsView() {
  return (
    <div style={pageContentStyle}>
      <SectionHeader title={T.settings.settingsView.ajustes} />
      <AppearanceSetting />
      <LibraryFolderCard />
      <BandcampAccountCard />
      <HealthCheckPanel />
      <StartOverCard />
    </div>
  )
}
