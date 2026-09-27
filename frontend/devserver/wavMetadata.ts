// WAV METADATA (Artist / Title) - writes RIFF LIST/INFO tags into a .wav
// container without touching its audio.
//
// WHY RIFF INFO (and not an ID3 chunk): rekordbox reads - and itself writes -
// WAV text tags as RIFF INFO (LIST "INFO": INAM = Title, IART = Artist,
// IPRD = Album, ICMT = Comment, IGNR = Genre). An "id3 " chunk in a WAV is
// not reliably read by rekordbox. See the sources listed in the feature
// notes; this could not be verified against a live rekordbox from here.
//
// WHAT IT TOUCHES: only the container. The `fmt ` and `data` chunks (the PCM
// samples) are never modified, re-encoded or rewritten in the common case:
//   - no INFO chunk yet (what Bandcamp WAVs look like: just fmt + data): a
//     new LIST/INFO chunk is APPENDED at the end of the file and the 4-byte
//     RIFF size field is patched. Every original byte except that size field
//     stays exactly where it was.
//   - an INFO chunk already exists: the file is copied chunk by chunk (audio
//     bytes copied verbatim) into a temp file with the old INFO chunk merged
//     into a new one (existing fields kept, INAM/IART replaced), then renamed
//     over the original.
// Anything that isn't a plain 32-bit RIFF/WAVE file is left untouched and
// reported, never modified.
//
// No dependencies: Node's fs only.
import { closeSync, existsSync, fstatSync, fsyncSync, openSync, readSync, renameSync, rmSync, writeSync } from 'node:fs'

export interface WavTags {
  artist: string
  title: string
}

export type WavTagResult =
  | { status: 'written'; layout: 'appended' | 'rewritten'; artist: string; title: string }
  | { status: 'skipped'; reason: 'no_tags' | 'not_wav' | 'unsupported_container' }
  | { status: 'error'; error: string }

export interface WavChunk {
  id: string
  /** Offset of the chunk header (the 4-char id). */
  offset: number
  /** Declared payload size (without header or pad byte). */
  size: number
  /** For LIST chunks: the list type ("INFO", "adtl", ...). */
  listType?: string
}

export interface WavLayout {
  fileSize: number
  riffSize: number
  chunks: WavChunk[]
  /** The RIFF size is odd, i.e. the last chunk has no pad byte. */
  missingTailPad: boolean
}

export interface WavFormat {
  formatTag: number
  channels: number
  sampleRate: number
  bitsPerSample: number
  blockAlign: number
}

class WavParseError extends Error {
  code: 'not_wav' | 'unsupported_container' | 'malformed'
  constructor(code: 'not_wav' | 'unsupported_container' | 'malformed', message: string) {
    super(message)
    this.code = code
  }
}

const COPY_BUFFER = 1024 * 1024
const MAX_RIFF_SIZE = 0xffffffff

function readAt(fd: number, position: number, length: number): Buffer {
  const buf = Buffer.alloc(length)
  let got = 0
  while (got < length) {
    const n = readSync(fd, buf, got, length - got, position + got)
    if (n === 0) break
    got += n
  }
  return got === length ? buf : buf.subarray(0, got)
}

/** Reads the chunk structure of a RIFF/WAVE file (headers only - never the
 * sample data). Throws WavParseError for anything that isn't a well-formed
 * 32-bit WAV whose RIFF size matches the file. */
export function parseWavLayout(fd: number): WavLayout {
  const fileSize = fstatSync(fd).size
  const head = readAt(fd, 0, 12)
  if (head.length < 12 || head.toString('ascii', 0, 4) !== 'RIFF' || head.toString('ascii', 8, 12) !== 'WAVE') {
    const magic = head.toString('ascii', 0, 4)
    if (magic === 'RF64' || magic === 'BW64') throw new WavParseError('unsupported_container', `${magic} files are not supported`)
    throw new WavParseError('not_wav', 'not a RIFF/WAVE file')
  }
  const riffSize = head.readUInt32LE(4)
  if (riffSize === MAX_RIFF_SIZE) throw new WavParseError('unsupported_container', 'RIFF size is 0xFFFFFFFF (streamed/oversized WAV)')
  const riffEnd = riffSize + 8
  if (fileSize < riffEnd) throw new WavParseError('malformed', `file is truncated (RIFF declares ${riffEnd} bytes, file has ${fileSize})`)
  if (fileSize > riffEnd) throw new WavParseError('malformed', `${fileSize - riffEnd} unexpected bytes after the end of the RIFF data`)

  const chunks: WavChunk[] = []
  let pos = 12
  let missingTailPad = false
  while (pos < riffEnd) {
    if (pos + 8 > riffEnd) throw new WavParseError('malformed', `incomplete chunk header at ${pos}`)
    const header = readAt(fd, pos, 8)
    const id = header.toString('latin1', 0, 4)
    const size = header.readUInt32LE(4)
    const end = pos + 8 + size
    if (end > riffEnd) throw new WavParseError('malformed', `chunk "${id}" at ${pos} runs past the end of the file`)
    const chunk: WavChunk = { id, offset: pos, size }
    if (id === 'LIST' && size >= 4) chunk.listType = readAt(fd, pos + 8, 4).toString('latin1')
    chunks.push(chunk)
    const padded = end + (size & 1) // odd-sized chunks are followed by one pad byte
    if (padded > riffEnd) {
      // Only legal-ish case: an odd-sized LAST chunk written without its pad byte.
      missingTailPad = true
      pos = riffEnd
    } else {
      pos = padded
    }
  }
  if (!chunks.some((c) => c.id === 'fmt ') || !chunks.some((c) => c.id === 'data')) throw new WavParseError('malformed', 'missing fmt or data chunk')
  return { fileSize, riffSize, chunks, missingTailPad }
}

export function readWavFormat(fd: number, layout: WavLayout): WavFormat {
  const fmt = layout.chunks.find((c) => c.id === 'fmt ')!
  if (fmt.size < 16) throw new WavParseError('malformed', 'fmt chunk is too small')
  const b = readAt(fd, fmt.offset + 8, 16)
  return { formatTag: b.readUInt16LE(0), channels: b.readUInt16LE(2), sampleRate: b.readUInt32LE(4), blockAlign: b.readUInt16LE(12), bitsPerSample: b.readUInt16LE(14) }
}

/** Sub-chunks of one LIST/INFO chunk as [id, value] pairs, in order. */
function readInfoFields(fd: number, chunk: WavChunk): Array<[string, string]> {
  const body = readAt(fd, chunk.offset + 12, chunk.size - 4) // after "INFO"
  const fields: Array<[string, string]> = []
  let p = 0
  while (p + 8 <= body.length) {
    const id = body.toString('latin1', p, p + 4)
    const len = body.readUInt32LE(p + 4)
    const start = p + 8
    if (start + len > body.length) break
    let end = start + len
    while (end > start && body[end - 1] === 0) end -= 1 // strip NUL terminator(s)
    fields.push([id, body.toString('utf8', start, end)])
    p = start + len + (len & 1)
  }
  return fields
}

export interface WavInfo {
  format: WavFormat
  layout: WavLayout
  /** All LIST/INFO fields, e.g. { INAM: 'Title', IART: 'Artist' }. */
  info: Record<string, string>
  /** Where the PCM sample bytes are, for byte-for-byte comparison. */
  data: { offset: number; size: number }
}

/** Read-only inspection of a WAV file: format, INFO tags, location of the audio. */
export function readWavInfo(filePath: string): WavInfo {
  const fd = openSync(filePath, 'r')
  try {
    const layout = parseWavLayout(fd)
    const info: Record<string, string> = {}
    for (const c of layout.chunks) {
      if (c.id === 'LIST' && c.listType === 'INFO') for (const [k, v] of readInfoFields(fd, c)) info[k] = v
    }
    const data = layout.chunks.find((c) => c.id === 'data')!
    return { format: readWavFormat(fd, layout), layout, info, data: { offset: data.offset + 8, size: data.size } }
  } finally {
    closeSync(fd)
  }
}

function infoSubchunk(id: string, value: string): Buffer {
  const text = Buffer.concat([Buffer.from(value, 'utf8'), Buffer.from([0])]) // NUL-terminated, per RIFF INFO
  const pad = text.length & 1 ? Buffer.from([0]) : Buffer.alloc(0)
  const header = Buffer.alloc(8)
  header.write(id, 0, 'latin1')
  header.writeUInt32LE(text.length, 4)
  return Buffer.concat([header, text, pad])
}

function buildInfoChunk(fields: Array<[string, string]>): Buffer {
  const body = Buffer.concat([Buffer.from('INFO', 'latin1'), ...fields.map(([id, v]) => infoSubchunk(id, v))])
  const header = Buffer.alloc(8)
  header.write('LIST', 0, 'latin1')
  header.writeUInt32LE(body.length, 4)
  return Buffer.concat([header, body]) // body length is always even (all parts are padded)
}

function copyRange(from: number, to: number, start: number, length: number) {
  const buf = Buffer.alloc(Math.min(COPY_BUFFER, Math.max(length, 1)))
  let done = 0
  while (done < length) {
    const n = readSync(from, buf, 0, Math.min(buf.length, length - done), start + done)
    if (n === 0) throw new Error('unexpected end of file while copying')
    writeSync(to, buf, 0, n)
    done += n
  }
}

/** Writes Artist (IART) and Title (INAM) as RIFF INFO into the WAV at
 * `filePath`. Never throws: every outcome is a WavTagResult. On any problem
 * the file is left exactly as it was. Empty artist/title values are not
 * written (nothing is ever invented or inferred). */
export function writeWavInfoTags(filePath: string, tags: WavTags): WavTagResult {
  const artist = tags.artist.trim()
  const title = tags.title.trim()
  if (!artist && !title) return { status: 'skipped', reason: 'no_tags' }

  let fd: number | null = null
  let tmpPath: string | null = null
  try {
    fd = openSync(filePath, 'r+')
    const layout = parseWavLayout(fd)
    const existingInfo = layout.chunks.filter((c) => c.id === 'LIST' && c.listType === 'INFO')

    // New INFO field list: keep every existing field except the ones we set.
    const fields: Array<[string, string]> = []
    for (const c of existingInfo) for (const f of readInfoFields(fd, c)) if (!(artist && f[0] === 'IART') && !(title && f[0] === 'INAM')) fields.push(f)
    if (title) fields.unshift(['INAM', title])
    if (artist) fields.unshift(['IART', artist])
    const infoChunk = buildInfoChunk(fields)

    let layoutKind: 'appended' | 'rewritten'
    if (existingInfo.length === 0) {
      layoutKind = 'appended'
      const pad = layout.missingTailPad ? 1 : 0
      const newRiffSize = layout.riffSize + pad + infoChunk.length
      if (newRiffSize >= MAX_RIFF_SIZE) throw new Error('file would exceed the 4 GB RIFF limit')
      // Append first, patch the size second: if we are interrupted in between,
      // the RIFF size still describes a valid file (trailing bytes are ignored).
      const tail = Buffer.concat([Buffer.alloc(pad), infoChunk])
      writeSync(fd, tail, 0, tail.length, layout.fileSize)
      const size = Buffer.alloc(4)
      size.writeUInt32LE(newRiffSize, 0)
      writeSync(fd, size, 0, 4, 4)
      fsyncSync(fd)
    } else {
      layoutKind = 'rewritten'
      tmpPath = `${filePath}.pha-tmp`
      const out = openSync(tmpPath, 'w')
      try {
        writeSync(out, Buffer.from('RIFF\0\0\0\0WAVE', 'latin1'))
        let written = 4 // "WAVE"
        for (const c of layout.chunks) {
          if (c.id === 'LIST' && c.listType === 'INFO') continue
          const payload = c.size + 8
          copyRange(fd, out, c.offset, payload)
          written += payload
          if (c.size & 1) {
            writeSync(out, Buffer.from([0]))
            written += 1
          }
        }
        writeSync(out, infoChunk)
        written += infoChunk.length
        if (written >= MAX_RIFF_SIZE) throw new Error('file would exceed the 4 GB RIFF limit')
        const size = Buffer.alloc(4)
        size.writeUInt32LE(written, 0)
        writeSync(out, size, 0, 4, 4)
        fsyncSync(out)
      } finally {
        closeSync(out)
      }
      closeSync(fd)
      fd = null
      renameSync(tmpPath, filePath)
      tmpPath = null
    }

    // Read it back: only report success if the tags are really in the file.
    if (fd != null) {
      closeSync(fd)
      fd = null
    }
    const verify = readWavInfo(filePath)
    if ((artist && verify.info.IART !== artist) || (title && verify.info.INAM !== title)) throw new Error('tags were written but could not be read back')
    return { status: 'written', layout: layoutKind, artist, title }
  } catch (err) {
    if (err instanceof WavParseError && (err.code === 'not_wav' || err.code === 'unsupported_container')) return { status: 'skipped', reason: err.code }
    return { status: 'error', error: err instanceof Error ? err.message : String(err) }
  } finally {
    if (fd != null) {
      try {
        closeSync(fd)
      } catch {
        // already closed
      }
    }
    if (tmpPath && existsSync(tmpPath)) {
      try {
        rmSync(tmpPath, { force: true })
      } catch {
        // best-effort cleanup of our own temp file
      }
    }
  }
}
