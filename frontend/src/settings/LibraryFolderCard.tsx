// Ajustes · «Carpeta de la biblioteca»: «Guardar» is only on when the folder changed, and «Guardada» is only said when
// the server answered with that folder.
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { apiTry } from '../api/client'
import { ConfigSaveSchema, LocalConfigSchema } from '../api/settingsSchemas'
import { FOLDER_SAVED } from '../app/coveredScreen'
import { Notice } from '../app/Notice'
import { inputStyle } from '../app/theme'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'
import { T } from '../texts'
import SettingsCard from './SettingsCard'

export default function LibraryFolderCard() {
  const t = T.settings.libraryFolder
  // null until what was saved arrives or the person types: whatever they typed wins over what arrives later
  const [typed, setTyped] = useState<string | null>(null)
  const [stored, setStored] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<{ what: string; detail: string; retry: () => void } | null>(null)

  const load = useCallback((): void => {
    setError(null)
    void apiTry('/api/bandcamp-proxy/config', LocalConfigSchema).then((r) => {
      if (r.ok) setStored(r.data.newOfficialLibraryPath)
      else setError({ what: T.settings.libraryFolder.noSePudoLeer, detail: r.error.message, retry: load })
    })
  }, [])
  useEffect(load, [load])

  const value = typed ?? stored ?? ''
  const changed = stored !== null && typed !== null && typed !== stored

  async function save(folder: string): Promise<void> {
    setSaving(true)
    setError(null)
    const r = await apiTry('/api/bandcamp-proxy/config', ConfigSaveSchema.extend(LocalConfigSchema.shape), { method: 'POST', body: { newOfficialLibraryPath: folder } })
    setSaving(false)
    if (!r.ok || r.data.newOfficialLibraryPath !== folder) {
      setError({ what: t.noSePudoGuardar, detail: r.ok ? JSON.stringify(r.data) : r.error.message, retry: () => void save(folder) })
      return
    }
    setStored(folder)
    setSaved(true)
    window.dispatchEvent(new Event(FOLDER_SAVED))
  }

  function submit(e: FormEvent): void {
    e.preventDefault()
    if (changed && !saving) void save(value)
  }

  return (
    <SettingsCard data-settings="folder" title={t.carpetaDeLaBiblioteca} hint={t.acaSeGuarda}>
      <form onSubmit={submit} style={{ display: 'flex', gap: 10, marginTop: 12 }}>
        <input aria-label={t.carpetaDeLaBiblioteca} value={value} onChange={(e) => { setSaved(false); setTyped(e.target.value) }} placeholder={t.dDjLibrary} style={{ ...inputStyle, flex: 1, minWidth: 0 }} />
        <Button type="submit" disabled={!changed || saving} kind="primary">{t.guardar}</Button>
      </form>
      <div role="status">{saved && !changed && <Notice kind="ok" style={{ fontSize: 12.5, marginTop: 8 }}>{t.guardada}</Notice>}</div>
      {error && <ErrorBox what={error.what} still={t.quedoComoEstaba} detail={error.detail} onRetry={error.retry} style={{ marginTop: 10 }} />}
    </SettingsCard>
  )
}
