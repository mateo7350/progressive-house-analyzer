// The one request-handler shape every PHA API uses: Node's (req, res, next), the same shape Vite's dev server
// (connect) and PHA's own server both chain. Kept in its own file so the plugins and phaApi.ts can share it
// without importing each other.
import type { IncomingMessage, ServerResponse } from 'node:http'

export type Next = (err?: unknown) => void
export type Middleware = (req: IncomingMessage, res: ServerResponse, next: Next) => void | Promise<void>
