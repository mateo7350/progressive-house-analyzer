// The logic of «Encastrar fragmentos» is delivered as a .js module, which is not compiled with the tests: this sends the
// screen's imports of it to the real file. Import it before any module of the game.
import { join } from 'node:path'

const Module = require('node:module') as { _resolveFilename: (request: string, ...rest: unknown[]) => string }
const resolve = Module._resolveFilename
const logicFile = join(process.cwd(), 'src', 'mix-trainer', 'games', 'game9', 'encastre.js')
Module._resolveFilename = function (this: unknown, request: string, ...rest: unknown[]) {
  return request === './encastre' || request.endsWith('/game9/encastre') ? logicFile : resolve.call(this, request, ...rest)
}
