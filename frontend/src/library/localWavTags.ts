// Client-side WAV RIFF INFO (IART/INAM) reader (2026-10-14, "Agregar archivos") - pre-fills the title/artist
// fields for a local file add before the user confirms, entirely in the browser via the File API, so a (possibly
// large) file never has to round-trip to the server just to read its first few chunk headers. Mirrors the Node
// side's own wavMetadata.ts readWavInfo() (same RIFF/LIST/INFO chunk walk, same two tag ids) - no server-side
// equivalent exists for this because nothing else in the app needed to read WAV tags from inside the browser
// before this feature. AIFF has its own, different chunk format (FORM/COMM/NAME/AUTH, not RIFF/LIST/INFO) with no
// reader anywhere in this codebase yet - readLocalAudioTags() returns nulls for it rather than guessing.
export interface LocalAudioTags {
  title: string | null
  artist: string | null
}

const EMPTY: LocalAudioTags = { title: null, artist: null }

function chunkId(view: DataView, offset: number): string {
  return String.fromCharCode(view.getUint8(offset), view.getUint8(offset + 1), view.getUint8(offset + 2), view.getUint8(offset + 3))
}

/** Parses one LIST/INFO chunk's body (everything after the 4-byte "INFO" list-type tag) into {IART, INAM, ...}
 * sub-chunks - each is id(4) + size(4, LE) + NUL-terminated text, padded to an even size, same shape
 * wavMetadata.ts's own readInfoFields reads server-side. */
function parseInfoFields(body: Uint8Array): Record<string, string> {
  const fields: Record<string, string> = {}
  const view = new DataView(body.buffer, body.byteOffset, body.byteLength)
  let i = 0
  while (i + 8 <= body.length) {
    const id = chunkId(view, i)
    const size = view.getUint32(i + 4, true)
    const start = i + 8
    const end = Math.min(start + size, body.length)
    if (end < start) break // corrupt size - stop rather than loop forever
    const raw = body.subarray(start, end)
    const nul = raw.indexOf(0)
    fields[id] = new TextDecoder('utf-8').decode(nul >= 0 ? raw.subarray(0, nul) : raw)
    i = start + size + (size % 2) // RIFF sub-chunks are word-aligned
  }
  return fields
}

/** Reads IART (artist) / INAM (title) from a WAV file's RIFF INFO chunk, if present - never loads the file's own
 * audio payload into memory: chunks are walked by their own declared size, read fully only when they ARE the
 * LIST/INFO chunk being looked for, otherwise skipped via `file.slice()` (cheap, lazy - nothing is read until
 * `.arrayBuffer()` is called on it). Returns {title:null, artist:null} for anything that doesn't parse as a
 * well-formed RIFF/WAVE file, or that has no LIST/INFO chunk at all - never throws, never guesses from the
 * filename. */
export async function readLocalAudioTags(file: File): Promise<LocalAudioTags> {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  if (ext !== 'wav') return EMPTY // AIFF: no reader exists for its chunk format yet - see this file's own header
  try {
    const header = await file.slice(0, 12).arrayBuffer()
    const hv = new DataView(header)
    if (chunkId(hv, 0) !== 'RIFF' || chunkId(hv, 8) !== 'WAVE') return EMPTY
    let offset = 12
    let guard = 0
    while (offset + 8 <= file.size && guard < 2000) {
      guard += 1
      const chunkHeader = new DataView(await file.slice(offset, offset + 8).arrayBuffer())
      const id = chunkId(chunkHeader, 0)
      const size = chunkHeader.getUint32(4, true)
      const dataStart = offset + 8
      if (id === 'LIST' && size >= 4) {
        const listType = chunkId(new DataView(await file.slice(dataStart, dataStart + 4).arrayBuffer()), 0)
        if (listType === 'INFO') {
          const body = new Uint8Array(await file.slice(dataStart + 4, dataStart + size).arrayBuffer())
          const fields = parseInfoFields(body)
          return { title: fields.INAM ?? null, artist: fields.IART ?? null }
        }
      }
      offset = dataStart + size + (size % 2)
    }
    return EMPTY
  } catch {
    return EMPTY
  }
}
