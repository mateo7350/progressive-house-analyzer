// The bar under the list while the order is being changed, and the one that says it was saved. Nothing is written until
// «Guardar en Rekordbox».
import { isDirty, movedCount, removedIds } from './playlistOrderLogic'
import type { Ordered } from './useOrderMode'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { ActionBar } from '../app/ui/ActionBar'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'

export function OrderBar({ mode, repeats, onSave, onDiscard }: { mode: Ordered; repeats: boolean; onSave: () => void; onDiscard: () => void }) {
  const t = T.library.playlistOrderEditor
  const { draft, saving, failure, blocked } = mode
  const dirty = isDirty(draft)
  const empty = draft.order.length === 0
  return (
    <ActionBar data-order-bar data-blocked={blocked || undefined} aria-live="polite">
      {failure && <ErrorBox {...failure} data-order-error style={{ flex: '1 0 100%' }} onRetry={onSave} />}
      <div className="pha-bar-text">
        <div className="pha-bar-title" data-order-summary>{blocked ? t.bloqueado : dirty ? t.cambios(movedCount(draft), removedIds(draft).length) : t.sinCambios}</div>
        <div className="pha-bar-note">{empty ? t.vacia : dirty ? t.quedaCon(mode.name, draft.order.length) : t.notaNada}</div>
      </div>
      <Button onClick={onDiscard} disabled={saving}>{dirty ? t.descartar : t.salir}</Button>
      <Button kind="primary" disabled={!dirty || repeats || empty || saving} onClick={onSave}>{saving ? t.guardando : t.guardar}</Button>
    </ActionBar>
  )
}

export function OrderSavedBar({ name, count, onClose }: { name: string; count: number; onClose: () => void }) {
  const t = T.library.playlistOrderEditor
  return (
    <ActionBar data-order-bar>
      <Notice kind="ok" role="status" data-order-saved className="pha-bar-text">{t.guardado(name, count)}</Notice>
      <Button autoFocus onClick={onClose}>{t.cerrar}</Button>
    </ActionBar>
  )
}
