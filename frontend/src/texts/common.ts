// Words that change with a number or a choice (singular / plural), shared by every screen.

export const commonTexts = {
  elegir: {
    archivoArchivos: (si: boolean) => (si ? 'archivo' : 'archivos'),
    temaTemas: (si: boolean) => (si ? 'track' : 'tracks'),
    beatBeats: (si: boolean) => (si ? 'beat' : 'beats'),
    cueCues: (si: boolean) => (si ? 'cue' : 'cues'),
    preguntaPreguntas: (si: boolean) => (si ? 'pregunta' : 'preguntas'),
    unoTodos: (si: boolean) => (si ? 'uno' : 'todos'),
  },
}
