// Lint gate (2026-11-13). Typed rules need the TS JS API, so this folder carries its own TypeScript 6.0
// (see package.json); the app itself still compiles with TypeScript 7.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import tseslint from 'typescript-eslint'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')

export default tseslint.config(
  { ignores: ['**/dist/**', '**/dist-server/**', '**/node_modules/**', '**/.qg/**', 'tools/**', 'e2e/**', '**/*.cjs', '**/*.js', 'vite.config.ts'] },
  {
    files: ['src/**/*.{ts,tsx}', 'devserver/**/*.ts', 'server/**/*.ts'],
    languageOptions: {
      parser: tseslint.parser,
      parserOptions: {
        projectService: false,
        project: [path.join(root, 'tsconfig.app.json'), path.join(root, 'tsconfig.node.json')],
        tsconfigRootDir: root,
      },
    },
    // Existing source has eslint-disable comments for react-hooks; stub the rule so they resolve (the plugin itself is not installed).
    linterOptions: { reportUnusedDisableDirectives: 'off' },
    plugins: { '@typescript-eslint': tseslint.plugin, 'react-hooks': { rules: { 'exhaustive-deps': { create: () => ({}) } } } },
    rules: {
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-unsafe-member-access': 'error',
      '@typescript-eslint/no-unsafe-assignment': 'error',
      '@typescript-eslint/no-unsafe-return': 'error',
      '@typescript-eslint/no-floating-promises': 'error',
    },
  },
)
