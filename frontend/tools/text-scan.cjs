// The words the screens show, found in the source (2026-12-21). One definition of "a text a person reads", shared by the
// loose-text check (tests) and by the tool that moves them into the catalog (tools/texts-codemod.cjs).
//   node tools/text-scan.cjs            per-file count of texts still outside the catalog
//   node tools/text-scan.cjs --list     every one of them
// Uses the lint toolchain's TypeScript (the app's own, 7.x, has no JS API).
const fs = require('node:fs')
const path = require('node:path')
const ts = require('./lint/node_modules/typescript')

const FRONT = path.resolve(__dirname, '..')
const rel = (f) => path.relative(FRONT, f).replace(/\\/g, '/')

// attributes whose value a person reads (or a screen reader says)
const TEXT_ATTRS = new Set(['title', 'aria-label', 'placeholder', 'alt', 'label', 'aria-description', 'aria-valuetext', 'aria-roledescription'])
// files that are not the app's words: the catalog itself, generated tables, mock data, tests
const SKIP_FILE = /(^|\/)(__tests__|texts|fixtures)\/|\.generated\.tsx?$|\.test\.tsx?$|(^|\/)app\/texts\.ts$|\.d\.ts$/

function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name)
    if (e.isDirectory()) walk(p, out)
    else if (/\.tsx?$/.test(e.name)) out.push(p)
  }
  return out
}
// the server's files (devserver/, server/): a message a person reads vs. what only a developer reads
const isServerFile = (file) => /^(devserver|server)\//.test(rel(file))
// developer-only text, never shown on a screen: protocol errors, parsers, log lines, seed data, shell commands
const DEV_ONLY_FILES = /^(devserver\/(pythonWorker|wavMetadata|discoverRecommendationsPlugin|discoverTasteMemory|trackRegistryStore|registryWriter|analysisProxyPlugin|discoverWaveformCache|requestGuard)\.ts|server\/(envFile|staticFiles)\.ts)$/
const DEV_ONLY_CALLS = /^(console\.|log\b|\(deps\.log|this\.o\.log|this\.fail|res\.setHeader|errors\.push)/
const sourceFiles = () => [...walk(path.join(FRONT, 'src')), ...walk(path.join(FRONT, 'devserver')), ...walk(path.join(FRONT, 'server'))]
  .filter((f) => !SKIP_FILE.test(rel(f)) && !DEV_ONLY_FILES.test(rel(f)))

// one UPPERCASE word is a code (GET, READY, PINK) unless it is one the screens show
const SPANISH_UPPER = new Set(['REINTENTAR', 'PUNTOS', 'EMPEZAR', 'DIFICULTAD', 'TEMA', 'EXTREMA', 'MEDIA', 'SIGUIENTE', 'ENVIAR', 'TIEMPOS', 'RESULTADO', 'RECORDADO', 'COINCIDEN', 'EMPAREJADOS', 'ESTRUCTURA', 'INCORRECTO', 'CORRECTO', 'MAL', 'ACEPTABLE', 'CONFIRMAR', 'RACHA', 'PENDIENTE', 'FÁCIL', 'DIFÍCIL'])
const hasLetters = (s) => /\p{L}/u.test(s)
const isSentence = (s) => /\p{L}{2,}\S* \S*\p{L}{2,}/u.test(s)
const isCapitalWord = (s) => /^\p{Lu}\p{Ll}/u.test(s) && !/^[\p{Lu}\p{Ll}\d]+$/u.test(s.trim()) === false
const CSS_LIKE = /\d+(\.\d+)?(px|em|rem|%|ms|s|vh|vw|fr|deg)\b|\bsolid\b|\bdashed\b|oklch|rgba?\(|hsla?\(|var\(--|sans-serif|monospace|ui-monospace|\binset\b|\bcalc\(|\blinear-gradient|\bease\b|\bflex\b|\bgrid\b|\bauto\b/
const looksLikeCode = (s) => CSS_LIKE.test(s) || /^[A-Z][A-Za-z]*Error$/.test(s) || /^[a-z][A-Za-z0-9]*$/.test(s) || /^[A-Z0-9_]+$/.test(s) || /^[a-z0-9_.:/#@-]+$/.test(s) || /^[#.\[]/.test(s) || /^\d/.test(s)

/** The JSX text as the screen shows it: lines trimmed, joined with one space (React's rule). */
function jsxValue(raw) {
  const lines = raw.split(/\r\n|\n|\r/)
  const out = []
  lines.forEach((line, i) => {
    let l = line.replace(/\t/g, ' ')
    if (i > 0) l = l.replace(/^ +/, '')
    if (i < lines.length - 1) l = l.replace(/ +$/, '')
    if (l) out.push(l)
  })
  return out.join(' ')
}

// an attribute is read when it is one of the usual ones, or when its value is a sentence (a prop like hint="...")
const NOT_TEXT_ATTRS = new Set(['className', 'id', 'key', 'type', 'href', 'src', 'role', 'name', 'value', 'htmlFor', 'target', 'rel', 'style', 'ref', 'kind', 'variant', 'fill', 'stroke', 'd', 'viewBox', 'xmlns', 'accept', 'autoComplete', 'inputMode', 'pattern'])
function attrKind(attr, n) {
  const name = attr.name.getText()
  if (TEXT_ATTRS.has(name)) return 'attr'
  if (NOT_TEXT_ATTRS.has(name) || name.startsWith('data-') || name.startsWith('on')) return 'skip'
  const t = ts.isTemplateExpression(n) ? n.head.text + n.templateSpans.map((s) => ' ' + s.literal.text).join('') : n.text
  return isSentence(t) && !CSS_LIKE.test(t) ? 'attr' : 'skip'
}

/** Where a string sits decides whether a person reads it. */
function context(n) {
  const p = n.parent
  if (!p) return 'other'
  if (ts.isImportDeclaration(p) || ts.isExportDeclaration(p) || ts.isExternalModuleReference(p)) return 'skip'
  if (ts.isLiteralTypeNode(p) || ts.isCaseClause(p) || ts.isEnumMember(p) || ts.isPropertySignature(p)) return 'skip'
  if (ts.isPropertyAssignment(p) && p.name === n) return 'skip'
  if (ts.isElementAccessExpression(p) && p.argumentExpression === n) return 'skip'
  if (ts.isBinaryExpression(p) && ['===', '!==', '==', '!='].includes(p.operatorToken.getText())) return 'skip'
  if (ts.isCallExpression(p) && ts.isIdentifier(p.expression) && ['require'].includes(p.expression.text)) return 'skip'
  // comparisons and lookups with a method: x.includes('a'), s.startsWith('a'), set.has('a'), map.get('a'), .test
  if (ts.isCallExpression(p) && ts.isPropertyAccessExpression(p.expression)
    && ['includes', 'startsWith', 'endsWith', 'has', 'get', 'set', 'delete', 'indexOf', 'split', 'join', 'padStart', 'padEnd', 'getItem', 'setItem', 'removeItem', 'querySelector', 'querySelectorAll', 'closest', 'matches', 'getAttribute', 'setAttribute', 'addEventListener', 'removeEventListener', 'repeat', 'localeCompare', 'toLocaleString', 'toLocaleDateString', 'toLocaleTimeString', 'toFixed', 'fetch', 'postMessage', 'dispatchEvent', 'replace', 'replaceAll', 'match', 'normalize', 'sort', 'then', 'catch'].includes(p.expression.name.text)) return 'skip'
  if (ts.isCallExpression(p) && ts.isIdentifier(p.expression)
    && ['apiGet', 'apiPost', 'apiPut', 'apiDelete', 'fetch', 'useState', 'useRef', 'createContext', 'z', 'cx', 'clsx', 'Symbol', 'String', 'Number', 'RegExp', 'import', 'encodeURIComponent', 'setTimeout', 'useMemo', 'sleep'].includes(p.expression.text)) return 'skip'
  // an attribute: only the ones a person reads
  let a = p
  while (a && (ts.isConditionalExpression(a) || ts.isParenthesizedExpression(a) || ts.isBinaryExpression(a) || ts.isJsxExpression(a) || ts.isTemplateSpan(a) || ts.isTemplateExpression(a) || ts.isAsExpression(a) || ts.isNonNullExpression(a))) {
    if (ts.isJsxExpression(a) && ts.isJsxAttribute(a.parent)) return attrKind(a.parent, n)
    if (ts.isJsxExpression(a) && !ts.isJsxAttribute(a.parent)) return 'child'
    a = a.parent
  }
  if (ts.isJsxAttribute(p)) return attrKind(p, n)
  return 'other'
}

/** Every text in one file that a person can read and that is not in the catalog. */
function scanFile(file, source) {
  const src = source ?? fs.readFileSync(file, 'utf8')
  const sf = ts.createSourceFile(file, src, ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const found = []
  const server = isServerFile(file)
  const add = (node, kind, value, extra = {}) => found.push({ file: rel(file), line: sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1, kind, value, node, sf, ...extra })
  const visit = (n) => {
    if (ts.isJsxText(n)) {
      const v = jsxValue(n.text)
      if (v && hasLetters(v) && !/^[{}()<>&;·•|/\\,.:\-–—…+*=?!¿¡'"«»\s\d]*$/.test(v)) add(n, 'jsx', v)
    } else if (server && (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n) || ts.isTemplateExpression(n))) {
      // server: every sentence that is not developer-only text (a log line, an exception, a list of words, a command)
      const text = ts.isTemplateExpression(n) ? n.head.text + n.templateSpans.map((x) => '\0' + x.literal.text).join('') : n.text
      const plain = text.replace(/\0/g, ' ')
      const p = n.parent
      const call = ts.isCallExpression(p) ? p.expression.getText() : ts.isNewExpression(p) ? 'new ' + p.expression.getText() : ''
      const dev = ts.isImportDeclaration(p) || ts.isLiteralTypeNode(p) || ts.isArrayLiteralExpression(p) || ts.isCaseClause(p) || DEV_ONLY_CALLS.test(call) || /^new \w*Error$/.test(call)
        || ts.isTemplateSpan(p) || (ts.isPropertyAssignment(p) && p.name === n) || (ts.isBinaryExpression(p) && /^(===|!==|==|!=)$/.test(p.operatorToken.getText()))
        || (ts.isPropertyAssignment(p) && /^(artist|userAgent|accept|referer|origin)$/.test(p.name.getText()))
      if (!dev && isSentence(plain) && !CSS_LIKE.test(plain) && !/^(https?:|\/|[a-z-]+\/)/.test(plain) && !/^(GET|POST|HEAD|Mozilla\/)/.test(plain)) add(n, 'server', text)
    } else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n) || ts.isTemplateExpression(n)) {
      if (ts.isTemplateExpression(n) || !(ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n))) {
        const ctx = context(n)
        const text = ts.isTemplateExpression(n) ? n.head.text + n.templateSpans.map((s) => '\0' + s.literal.text).join('') : n.text
        const nested = ts.isTemplateSpan(n.parent) // part of a bigger template: counted with it
        if (ctx !== 'skip' && !nested && hasLetters(text.replace(/\0/g, ''))) {
          const plain = text.replace(/\0/g, '')
          const trimmed = plain.trim()
          const nonAscii = /[áéíóúñüÁÉÍÓÚÑ¿¡«»±→·…]/.test(plain)
          const upperPhrase = /^[\p{Lu}\d ±·→/&.-]+$/u.test(trimmed) && /\p{Lu}{3,}/u.test(trimmed) && (/[ ·→/]/.test(trimmed) || SPANISH_UPPER.has(trimmed))
          const templateWords = ts.isTemplateExpression(n) && /(^|\s)\p{L}{3,}(\s|[.:,;]|$)/u.test(text.replace(/\0/g, ' '))
          const read = !CSS_LIKE.test(plain) && /\p{L}{2,}/u.test(plain) && (ctx === 'attr' || ctx === 'child' ? !looksLikeCode(trimmed) || /\s/.test(plain) || /^\p{Lu}/u.test(plain)
            : (isSentence(plain) || nonAscii || upperPhrase || templateWords || (/^\p{Lu}\p{Ll}+[\p{L} ]*[.:!?…»)]?$/u.test(trimmed) && trimmed.length > 1 && !looksLikeCode(trimmed))))
          if (read) add(n, ctx, text)
        }
      }
    }
    ts.forEachChild(n, visit)
  }
  visit(sf)
  return found
}

function scanAll() {
  return sourceFiles().flatMap((f) => scanFile(f))
}

module.exports = { scanAll, scanFile, sourceFiles, rel, FRONT, jsxValue, ts, SKIP_FILE }

if (require.main === module) {
  const all = scanAll()
  if (process.argv.includes('--list')) for (const f of all) console.log(`${f.file}:${f.line} [${f.kind}] ${JSON.stringify(f.value.replace(/\0/g, '${…}'))}`)
  const by = new Map()
  for (const f of all) by.set(f.file, (by.get(f.file) ?? 0) + 1)
  console.log([...by].sort((a, b) => b[1] - a[1]).map(([f, n]) => `${String(n).padStart(4)}  ${f}`).join('\n'))
  console.log(`${all.length} texts outside the catalog, in ${by.size} files`)
}
