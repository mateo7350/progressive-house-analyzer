// The audio of a track is asked for once and played from memory: jumping inside it then asks the server for nothing and
// waits for nothing (the browser on its own keeps only pieces of it, and asked again after a far jump). The last few are
// kept, so going back to a track does not fetch it again.
import { useEffect, useState } from 'react'

const KEPT = 3
const files = new Map<string, Promise<string>>()

/** The address in memory of what `url` serves. A failure is not kept: the next one asks again. */
export function fetchWholeAudio(url: string): Promise<string> {
  const kept = files.get(url)
  if (kept) { // the most recently used goes last
    files.delete(url)
    files.set(url, kept)
    return kept
  }
  const file = fetch(url).then(async (res) => {
    if (!res.ok) throw new Error(String(res.status))
    return URL.createObjectURL(await res.blob())
  })
  files.set(url, file)
  file.catch(() => files.delete(url))
  for (const [old, oldFile] of files) {
    if (files.size <= KEPT) break
    files.delete(old)
    void oldFile.then((src) => URL.revokeObjectURL(src), () => {})
  }
  return file
}

/** What the <audio> element plays for `url`: nothing until it has arrived; `url` itself when it could not be fetched, so
 * that the element reports the error as it always did. */
export function useWholeAudio(url: string): string | undefined {
  const [got, setGot] = useState<{ url: string; src: string } | null>(null)
  useEffect(() => {
    let alive = true
    fetchWholeAudio(url).then((src) => { if (alive) setGot({ url, src }) }, () => { if (alive) setGot({ url, src: url }) })
    return () => { alive = false }
  }, [url])
  return got?.url === url ? got.src : undefined
}
