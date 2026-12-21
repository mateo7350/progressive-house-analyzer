// The energy-section marks are a draft until «Guardar secciones». Whatever would take the track off the screen
// (another track, zone, section of the app, or the end of the marking session) asks here first.
import { T } from '../texts'

let pending = false

export function setUnsavedMarks(value: boolean): void {
  pending = value
}

/** true = go on: there is nothing to lose, or the person accepted losing it. */
export function confirmLeaveMarks(): boolean {
  if (!pending) return true
  if (!window.confirm(T.prepare.unsavedMarks.leaveWithUnsavedMarks)) return false
  pending = false
  return true
}
