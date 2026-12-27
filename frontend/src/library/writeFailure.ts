// What to say when a write into Rekordbox fails: what happened in the server's own words when they are meant for people,
// what still stands, and the technical words apart («Copiar detalle»).
import { T } from '../texts'

export interface WriteFailure { what: string; still?: string; detail: string }

/** Codes whose message is not for people. */
const TECHNICAL = /^(NETWORK|CONTRACT|PYTHON_|HTTP_|INTERNAL)/

export function writeFailure(res: { error: string; message: string }, title: string, still: string): WriteFailure {
  const detail = `${res.error}: ${res.message}`
  // written and then found different: saying that nothing changed would be false
  if (res.error === 'READBACK_MISMATCH') return { what: title, still: T.library.biblio.releidoMal, detail }
  if (TECHNICAL.test(res.error) || !res.message) return { what: title, still, detail }
  return { what: title, still: res.message, detail }
}
