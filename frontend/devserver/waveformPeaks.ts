/** Converts a raw little-endian 16-bit PCM Buffer/Uint8Array into the Int16Array the waveform code reads. */
export function pcm16LEToSamples(buf: Uint8Array): Int16Array {
  // Buffer.byteOffset/byteLength matter when buf is a Node Buffer view over a larger pool - slice to be exact.
  const evenLength = buf.length - (buf.length % 2)
  return new Int16Array(buf.buffer, buf.byteOffset, evenLength / 2)
}
