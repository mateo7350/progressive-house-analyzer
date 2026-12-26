// Ajustes opens ON TOP of the screen the person was on, which stays as it was (what is playing keeps playing, nothing is
// lost). That screen cannot be clicked (`inert`), and its keyboard shortcuts must not act on what nobody is looking at.
let covered = false

export function setScreenCovered(value: boolean): void {
  covered = value
}

export function isScreenCovered(): boolean {
  return covered
}

/** Fired when Ajustes saves the music folder: the screen under it is still there and has to read the folder again. */
export const FOLDER_SAVED = 'pha:folder-saved'
