// Preloaded (node --require) into every `npm test` process, children included (NODE_OPTIONS): nothing a test runs may
// write, rename or delete anything of the real project data. The Python side of the same rule is tools/pyguard/
// sitecustomize.py, for the Python processes a test starts. A refused write also fails the process at exit, so code
// that swallows the error cannot hide it.
const fs = require('node:fs')
const path = require('node:path')

const roots = JSON.parse(process.env.PHA_PROTECTED_ROOTS || '[]').map((r) => path.resolve(r).toLowerCase() + path.sep)
const refused = []

function check(target, op) {
  if (typeof target !== 'string' && !Buffer.isBuffer(target) && !(target instanceof URL)) return // a file descriptor
  const raw = target instanceof URL ? require('node:url').fileURLToPath(target) : String(target)
  const full = path.resolve(raw).toLowerCase() + path.sep
  if (!roots.some((r) => full.startsWith(r))) return
  const message = `guard-real-data: a test tried to ${op} ${raw}`
  refused.push(message)
  throw new Error(message)
}

const writes = (flags) => typeof flags === 'number' ? (flags & (fs.constants.O_WRONLY | fs.constants.O_RDWR | fs.constants.O_CREAT)) !== 0 : /[wa+]/.test(flags || 'r')

// name -> which arguments are paths that get changed
const OPS = {
  writeFile: [0], appendFile: [0], truncate: [0], unlink: [0], rm: [0], rmdir: [0], mkdir: [0], chmod: [0], utimes: [0],
  rename: [0, 1], copyFile: [1], cp: [1], link: [1], symlink: [1],
}

function wrap(owner, name, positions, label) {
  const real = owner[name]
  if (typeof real !== 'function') return
  owner[name] = function guarded(...args) {
    for (const i of positions) check(args[i], label)
    return real.apply(this, args)
  }
}

for (const [name, positions] of Object.entries(OPS)) {
  wrap(fs, name, positions, name)
  wrap(fs, `${name}Sync`, positions, `${name}Sync`)
  wrap(fs.promises, name, positions, `promises.${name}`)
}
wrap(fs, 'createWriteStream', [0], 'createWriteStream')
for (const [owner, name] of [[fs, 'open'], [fs, 'openSync'], [fs.promises, 'open']]) {
  const real = owner[name]
  owner[name] = function guarded(file, flags, ...rest) {
    if (writes(typeof flags === 'function' ? 'r' : flags)) check(file, name)
    return real.call(this, file, flags, ...rest)
  }
}

process.on('exit', () => {
  if (!refused.length) return
  process.stderr.write(refused.join('\n') + '\n')
  process.exitCode = 1
})
