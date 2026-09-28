// frontend/package.json says "type": "module"; the compiled server in dist-server/ is CommonJS. This marker tells Node
// so (npm run build:server writes it after tsc).
const { writeFileSync } = require('node:fs')
const { join } = require('node:path')
writeFileSync(join(__dirname, '..', 'dist-server', 'package.json'), JSON.stringify({ type: 'commonjs' }) + '\n')
