// The words the screens use, in one place. Started with the playlist destination of an import; the rest of the
// app's texts move here as each screen is reviewed.
export const SECTION_TEXTS = {
  leaveWithUnsavedMarks: 'Tenés marcas de secciones sin guardar. Si seguís se pierden. ¿Seguir igual?',
} as const

export const DESTINATION_TEXTS = {
  label: 'Playlist de destino',
  placeholder: 'Elegí la playlist…',
  phases: 'Tus fases',
  others: 'Otras playlists',
  createNew: 'Crear nueva…',
  later: 'Decidir después (sin playlist)',
  newName: 'Nombre de la playlist nueva',
  newFolder: 'Carpeta de la playlist nueva',
  root: 'Raíz (sin carpeta)',
  badName: 'El nombre no puede llevar «>».',
  unreadable: 'No pude leer las playlists de Rekordbox: podés crear una nueva o decidir después.',
  missingInDiscover: 'Elegí rating, color y playlist antes de importar.',
  missingInAdd: 'Elegí rating, color y playlist antes de continuar.',
  noPlaylist: 'sin playlist',
} as const
