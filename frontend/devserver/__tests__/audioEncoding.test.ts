// The audio Review and Vocales play is an MP3 written to a pipe (no Xing/LAME header). It must be CONSTANT bitrate:
// a VBR stream without that header made Edge guess durations up to 26 s off and, after a jump, play audio 1-3 s away
// from the reported position (the waveform playhead did not match what was heard). Reads the source, runs nothing.
//
//   npx tsc devserver/__tests__/audioEncoding.test.ts --outDir <tmpdir> --rootDir . --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/audioEncoding.test.js     (from frontend/)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const src = readFileSync(join(process.cwd(), 'devserver', 'rekordboxReviewPlugin.ts'), 'utf8')
const mp3Args = src.split('\n').filter((l) => l.includes("'-f', 'mp3'"))
assert.equal(mp3Args.length, 1, 'one ffmpeg MP3 command shared by /cue-audio and /vocal-audio')
assert.ok(mp3Args[0]!.includes("'-b:a', '192k'"), 'constant bitrate')
assert.ok(!mp3Args[0]!.includes("'-q:a'"), 'never VBR (-q:a) without a Xing header')
assert.ok(mp3Args[0]!.includes("'-vn'"), 'cover art never goes into the stream')
console.log('ok - Review/Vocales audio is CBR MP3 (seekable and correctly timed without a Xing header)\n\n1 passed')
