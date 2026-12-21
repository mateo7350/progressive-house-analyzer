// The one catalog of the app's words. `T.<screen>.<file>.<text>`.
import { apiTexts } from './api'
import { appTexts } from './app'
import { commonTexts } from './common'
import { discoverTexts } from './discover'
import { djUiTexts } from './djUi'
import { libraryTexts } from './library'
import { mixTrainerTexts } from './mixTrainer'
import { prepareTexts } from './prepare'
import { serverTexts } from './server'
import { settingsTexts } from './settings'

export const T = {
  api: apiTexts,
  app: appTexts,
  common: commonTexts,
  discover: discoverTexts,
  djUi: djUiTexts,
  library: libraryTexts,
  mixTrainer: mixTrainerTexts,
  prepare: prepareTexts,
  server: serverTexts,
  settings: settingsTexts,
}
