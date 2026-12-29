// MOTOR DE SONIDO de los juegos «¿Que cambio?» y «¿Que suena?».
// Inventa loops de dos compases de progressive house con Web Audio, sin samples, sin internet y sin librerias.
// Todo sale de un numero: el mismo numero da siempre el mismo loop. Los numeros de este archivo estan calibrados con
// mediciones: no se redondean ni se «ordenan» sin volver a pasar control.mjs.
const SR = 44100,
  PAS = 32,
  PARTES = ['kick', 'clap', 'hihat', 'shaker', 'perc', 'bajo', 'pluck', 'pad']
const dados = (s) => {
  let a = Math.imul(s | 0, 2654435761) ^ 0x9e3779b9
  return () => {
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const hz = (n) => 440 * Math.pow(2, (n - 69) / 12),
  CORTE = (x) => 110 * Math.pow(70, x / 100)
const T = {
  va: (x) => 0.004 + 0.42 * Math.pow(x / 100, 1.4),
  vr: (x) => 0.02 + 1.1 * Math.pow(x / 100, 1.6),
  fd: (x) => 0.05 + 0.75 * Math.pow(x / 100, 1.4),
  fa: (x) => 0.003 + 0.4 * Math.pow(x / 100, 1.4),
}
const SAW = 'sawtooth',
  SQR = 'square',
  TRI = 'triangle',
  SIN = 'sine'
// --- tipos de sonido. o: ondas · P: perillas (0 a 100) · k: filtro doble · fm: [razon, indice, caida, largo] · mod: golpes de [parcial, volumen, largo] · ks: cuerda pulsada [brillo, largo]
const BAJOS = [
  { n: 'moog', o: [SAW, SQR], sub: 0.8, P: { cut: 15, res: 22, amt: 36, fd: 26, vr: 8, det: 8 } },
  { n: 'reese', o: [SAW, SAW], sub: 0.9, P: { cut: 24, res: 8, amt: 14, fd: 60, vr: 10, det: 34 } },
  { n: 'goma', o: [SQR, TRI], sub: 0.6, P: { cut: 11, res: 36, amt: 46, fd: 14, vr: 6, det: 4 } },
  { n: 'redondo', o: [TRI, SIN], sub: 0.5, P: { cut: 36, res: 6, amt: 16, fd: 34, vr: 12, det: 6 } },
  { n: 'acido', o: [SAW, SAW], sub: 0.7, P: { cut: 14, res: 50, amt: 40, fd: 24, vr: 6, det: 6 } },
  { n: 'cuadrado', o: [SQR, SQR], sub: 0.7, P: { cut: 20, res: 14, amt: 26, fd: 40, vr: 9, det: 14 } },
  { n: 'pulso', o: ['P25', 'P25'], sub: 0.7, P: { cut: 20, res: 18, amt: 38, fd: 30, vr: 8, det: 10 } },
  { n: 'aguja', o: ['P12', SAW], sub: 0.8, P: { cut: 17, res: 28, amt: 44, fd: 18, vr: 6, det: 6 } },
  { n: 'organo', o: ['ORG', 'ORG'], sub: 0.3, P: { cut: 34, res: 6, amt: 10, fd: 40, vr: 8, det: 4 } },
  { n: 'hueco', o: ['HUE', SQR], sub: 0.6, P: { cut: 26, res: 20, amt: 24, fd: 34, vr: 8, det: 12 } },
  { n: 'doble', o: [SAW, SAW], k: 1, sub: 0.7, P: { cut: 25, res: 14, amt: 42, fd: 30, vr: 8, det: 16 } },
  { n: 'octava', o: [SAW, SQR], oct: 12, sub: 0.9, P: { cut: 17, res: 16, amt: 34, fd: 28, vr: 8, det: 5 } },
  { n: 'grunon', o: [SAW, SAW], sub: 0.8, bar: 26, P: { cut: 22, res: 34, amt: 16, fd: 50, vr: 10, det: 46 } },
  { n: 'seco', o: [SQR, SAW], sub: 0.9, P: { cut: 10, res: 20, amt: 58, fd: 8, vr: 3, det: 6 } },
  { n: 'pulso doble', o: ['P25', SQR], k: 1, sub: 0.6, P: { cut: 28, res: 20, amt: 34, fd: 36, vr: 8, det: 12 } },
  { n: 'triangulo', o: [TRI, TRI], sub: 0.4, P: { cut: 40, res: 4, amt: 20, fd: 30, vr: 8, det: 18 } },
  { n: 'quinta', o: [SAW, SQR], oct: 7, sub: 1, P: { cut: 17, res: 16, amt: 30, fd: 26, vr: 8, det: 4 } },
  { n: 'silbante', o: [SQR, SQR], k: 1, sub: 0.8, P: { cut: 22, res: 58, amt: 36, fd: 28, vr: 6, det: 6 } },
  { n: 'banda', o: [SAW, SQR], fil: 'bandpass', sub: 1.1, P: { cut: 26, res: 24, amt: 34, fd: 28, vr: 8, det: 14 } },
  { n: 'coro', o: [SAW, 'P25'], ens: 0.8, sub: 0.9, P: { cut: 26, res: 10, amt: 24, fd: 40, vr: 10, det: 28 } },
  { n: 'latido', o: [SIN, TRI], sub: 0.3, P: { cut: 30, res: 2, amt: 30, fd: 12, vr: 10, det: 2 } },
  { n: 'fm goma', fm: [1, 4.2, 0.05, 0.3], sub: 0.6 },
  { n: 'fm largo', fm: [1, 1.2, 0.3, 0.6], sub: 0.5 },
  { n: 'fm nasal', fm: [4, 0.8, 0.12, 0.4], sub: 0.8 },
  {
    n: 'tubo',
    mod: [
      [1, 1, 0.4],
      [3, 0.4, 0.2],
      [5, 0.2, 0.12],
      [7, 0.1, 0.07],
    ],
    sub: 0.6,
  },
  { n: 'fm metal', fm: [1, 2.4, 0.12, 0.4], sub: 0.7 },
  { n: 'fm hueco', fm: [2, 1.5, 0.1, 0.4], sub: 0.7 },
  { n: 'fm vidrio', fm: [3, 0.9, 0.07, 0.35], sub: 0.8 },
  { n: 'cuerda', ks: [0.25, 0.5], sub: 0.6 },
  { n: 'cuerda clara', ks: [0.6, 0.35], sub: 0.6 },
]
const PLUCKS = [
  { n: 'sierra', o: [SAW, SAW], P: { cut: 24, res: 22, amt: 56, fd: 30, vr: 24, det: 26 } },
  { n: 'cuadrada', o: [SQR, SAW], P: { cut: 28, res: 14, amt: 48, fd: 38, vr: 30, det: 20 } },
  { n: 'nasal', o: [SQR, SQR], P: { cut: 20, res: 34, amt: 58, fd: 22, vr: 18, det: 12 } },
  { n: 'ancha', o: [SAW, TRI], P: { cut: 34, res: 10, amt: 34, fd: 48, vr: 38, det: 36 } },
  { n: 'pulso', o: ['P25', 'P25'], P: { cut: 26, res: 18, amt: 50, fd: 30, vr: 24, det: 18 } },
  { n: 'aguja', o: ['P12', 'P12'], P: { cut: 30, res: 12, amt: 44, fd: 26, vr: 20, det: 14 } },
  { n: 'doble', o: [SAW, SAW], k: 1, P: { cut: 32, res: 18, amt: 52, fd: 34, vr: 26, det: 24 } },
  { n: 'doble pulso', o: ['P25', SAW], k: 1, P: { cut: 34, res: 24, amt: 46, fd: 26, vr: 20, det: 20 } },
  { n: 'banda', o: [SAW, SQR], fil: 'bandpass', P: { cut: 34, res: 18, amt: 40, fd: 32, vr: 26, det: 20 } },
  { n: 'octava', o: [SAW, SQR], oct: 12, P: { cut: 24, res: 18, amt: 52, fd: 30, vr: 24, det: 12 } },
  { n: 'quinta', o: [SAW, SAW], oct: 7, P: { cut: 24, res: 18, amt: 48, fd: 30, vr: 24, det: 8 } },
  { n: 'organo', o: ['ORG', 'ORG'], P: { cut: 46, res: 6, amt: 26, fd: 30, vr: 18, det: 10 } },
  { n: 'hueca', o: ['HUE', 'HUE'], P: { cut: 34, res: 16, amt: 44, fd: 34, vr: 26, det: 16 } },
  { n: 'campana', fm: [3.5, 2.2, 0.1, 0.42] },
  { n: 'tubular', fm: [2, 1.6, 0.16, 0.5] },
  { n: 'cristal', fm: [7, 0.9, 0.05, 0.32] },
  { n: 'palo', fm: [3.93, 0.8, 0.035, 0.24] },
  { n: 'suave', fm: [1, 2.4, 0.2, 0.36] },
  { n: 'piano electrico', fm: [14, 0.35, 0.03, 0.5] },
  { n: 'vidrio fino', fm: [4, 1.2, 0.08, 0.4] },
  { n: 'juguete', fm: [5, 0.7, 0.06, 0.4] },
  { n: 'coro corto', o: [SAW, 'P25'], fil: 'bandpass', P: { cut: 44, res: 30, amt: 14, fd: 40, vr: 30, det: 26 } },
  { n: 'triangulo', o: [TRI, 'P12'], P: { cut: 40, res: 8, amt: 30, fd: 34, vr: 28, det: 16 } },
  {
    n: 'agua',
    mod: [
      [1, 1, 0.22],
      [1.02, 0.5, 0.3],
      [3, 0.12, 0.06],
    ],
  },
  {
    n: 'caja de musica',
    mod: [
      [1, 1, 0.5],
      [3, 0.35, 0.3],
      [6.2, 0.2, 0.1],
      [9.1, 0.06, 0.05],
    ],
  },
  {
    n: 'handpan',
    mod: [
      [1, 1, 0.5],
      [2, 0.55, 0.36],
      [3, 0.3, 0.2],
      [4.1, 0.08, 0.08],
    ],
  },
  {
    n: 'kalimba',
    mod: [
      [1, 1, 0.36],
      [2.02, 0.12, 0.16],
      [5.4, 0.2, 0.04],
    ],
  },
  {
    n: 'marimba',
    mod: [
      [1, 1, 0.24],
      [3.93, 0.3, 0.06],
      [9.2, 0.08, 0.02],
    ],
  },
  {
    n: 'vibrafono',
    mod: [
      [1, 1, 0.7],
      [4, 0.25, 0.22],
      [10, 0.05, 0.04],
    ],
  },
  {
    n: 'copa',
    mod: [
      [1, 1, 0.5],
      [2.76, 0.4, 0.28],
      [5.4, 0.25, 0.16],
    ],
  },
  {
    n: 'celesta',
    mod: [
      [1, 1, 0.4],
      [2, 0.4, 0.25],
      [4, 0.25, 0.12],
      [6, 0.1, 0.06],
    ],
  },
  {
    n: 'cuenco',
    mod: [
      [1, 1, 0.4],
      [1.5, 0.3, 0.3],
      [2.98, 0.3, 0.2],
      [4.2, 0.15, 0.12],
    ],
  },
  { n: 'arpa', ks: [0.7, 0.9] },
  { n: 'guitarra tapada', ks: [0.28, 0.28] },
  { n: 'koto', ks: [0.95, 0.5] },
  { n: 'laud', ks: [0.5, 0.4] },
]
const PADS = [
  { n: 'calido', o: [SAW, SAW], P: { cut: 36, res: 6, amt: 10, fa: 50, fd: 80, va: 52, vr: 66, det: 42 } },
  { n: 'pulso', o: [SQR, SAW], P: { cut: 32, res: 10, amt: 14, fa: 60, fd: 80, va: 56, vr: 70, det: 30 } },
  { n: 'aire', o: [TRI, SAW], aire: 0.5, P: { cut: 46, res: 4, amt: 6, fa: 40, fd: 80, va: 62, vr: 74, det: 36 } },
  { n: 'cuerdas', o: [SAW, SAW], alto: 1, P: { cut: 52, res: 4, amt: 8, fa: 50, fd: 80, va: 60, vr: 70, det: 50 } },
  { n: 'resonante', o: [SQR, SQR], P: { cut: 28, res: 22, amt: 20, fa: 70, fd: 90, va: 50, vr: 62, det: 26 } },
  {
    n: 'coro a',
    o: [SAW, SAW],
    form: [
      [720, 7],
      [1180, 8],
      [2600, 9],
    ],
    P: { cut: 66, res: 2, amt: 0, fa: 30, fd: 80, va: 58, vr: 66, det: 30 },
  },
  {
    n: 'coro o',
    o: [SAW, 'P25'],
    form: [
      [420, 7],
      [820, 8],
      [2500, 10],
    ],
    P: { cut: 60, res: 2, amt: 0, fa: 30, fd: 80, va: 60, vr: 68, det: 26 },
  },
  { n: 'ensamble', o: [SAW, SAW], ens: 1, P: { cut: 44, res: 4, amt: 6, fa: 50, fd: 80, va: 54, vr: 66, det: 24 } },
  { n: 'ensamble pulso', o: ['P25', 'P25'], ens: 1, P: { cut: 40, res: 8, amt: 8, fa: 50, fd: 80, va: 52, vr: 64, det: 18 } },
  { n: 'organo', o: ['ORG', 'ORG'], ens: 0.6, P: { cut: 58, res: 2, amt: 0, fa: 30, fd: 80, va: 40, vr: 50, det: 10 } },
  { n: 'oscuro', o: [SAW, SQR], k: 1, P: { cut: 34, res: 6, amt: 8, fa: 60, fd: 80, va: 58, vr: 70, det: 34 } },
  { n: 'respira', o: [SAW, SAW], bar: 34, P: { cut: 34, res: 16, amt: 6, fa: 50, fd: 80, va: 50, vr: 66, det: 30 } },
  { n: 'flauta', o: [TRI, SIN], aire: 1, P: { cut: 50, res: 2, amt: 0, fa: 30, fd: 80, va: 48, vr: 56, det: 14 } },
  { n: 'hueco', o: ['HUE', 'HUE'], ens: 0.8, P: { cut: 44, res: 6, amt: 6, fa: 50, fd: 80, va: 54, vr: 66, det: 20 } },
  { n: 'quintas', o: [SAW, TRI], oct: 7, P: { cut: 36, res: 6, amt: 8, fa: 50, fd: 80, va: 56, vr: 68, det: 12 } },
  { n: 'triangulo', o: [TRI, 'P25'], ens: 0.6, P: { cut: 48, res: 4, amt: 0, fa: 40, fd: 80, va: 52, vr: 64, det: 34 } },
  { n: 'octavas', o: [SAW, SQR], oct: 12, P: { cut: 34, res: 8, amt: 8, fa: 50, fd: 80, va: 56, vr: 66, det: 10 } },
  { n: 'niebla', o: [SIN, TRI], aire: 1.6, ens: 0.8, P: { cut: 42, res: 2, amt: 0, fa: 40, fd: 80, va: 64, vr: 76, det: 20 } },
  {
    n: 'fm lento',
    mod: [
      [1, 1, 2],
      [1.003, 0.8, 2],
      [3, 0.25, 2],
      [5, 0.12, 2],
    ],
    ens: 0.4,
  },
  {
    n: 'coro i',
    o: [SAW, SQR],
    form: [
      [340, 8],
      [2100, 9],
      [2900, 10],
    ],
    P: { cut: 64, res: 2, amt: 0, fa: 30, fd: 80, va: 58, vr: 66, det: 30 },
  },
  { n: 'marea', o: ['P25', SAW], k: 1, bar: 44, P: { cut: 38, res: 14, amt: 4, fa: 50, fd: 80, va: 54, vr: 68, det: 30 } },
  {
    n: 'copas',
    mod: [
      [1, 1, 2],
      [2, 0.35, 2],
      [3.01, 0.2, 2],
      [4.02, 0.1, 2],
    ],
    ens: 0.5,
  },
  {
    n: 'vidrio',
    mod: [
      [1, 1, 2],
      [2.76, 0.16, 2],
      [2, 0.3, 2],
      [5.4, 0.05, 2],
    ],
    ens: 0.8,
  },
  {
    n: 'banda',
    o: [SAW, SAW],
    fil: 'bandpass',
    bar: 22,
    P: { cut: 46, res: 12, amt: 0, fa: 50, fd: 80, va: 54, vr: 66, det: 36 },
  },
]
// los de percusion: cada numero es [desde, hasta]
const KICKS = [
  { n: 'redondo', de: [105, 160], dp: [0.022, 0.034], c: [0.075, 0.1], tic: [0.02, 0.06], tf: [1800, 3000], dr: [1, 1.5] },
  { n: 'seco', de: [190, 260], dp: [0.012, 0.018], c: [0.055, 0.07], tic: [0.08, 0.2], tf: [2500, 4500], dr: [1.3, 2] },
  {
    n: 'con cuerpo',
    de: [130, 200],
    dp: [0.018, 0.028],
    c: [0.065, 0.09],
    tic: [0.04, 0.1],
    tf: [2000, 3500],
    dr: [1.6, 2.6],
    cu: [0.12, 0.26],
  },
  { n: 'con clic', de: [150, 230], dp: [0.014, 0.022], c: [0.06, 0.085], tic: [0.24, 0.4], tf: [3800, 6500], dr: [1, 1.8] },
  { n: 'largo', de: [110, 160], dp: [0.024, 0.036], c: [0.11, 0.15], tic: [0.03, 0.08], tf: [1800, 3000], dr: [1, 1.8] },
  { n: 'suave', de: [85, 120], dp: [0.03, 0.046], c: [0.065, 0.095], tic: [0.005, 0.02], tf: [1200, 2000], dr: [0.8, 1.1] },
  { n: 'saturado', de: [180, 260], dp: [0.018, 0.03], c: [0.06, 0.085], tic: [0.05, 0.15], tf: [2000, 4000], dr: [2.8, 4.2] },
  {
    n: 'con madera',
    de: [130, 190],
    dp: [0.016, 0.024],
    c: [0.06, 0.085],
    tic: [0.03, 0.08],
    tf: [2000, 3500],
    dr: [1, 1.8],
    ma: [700, 1300],
  },
  {
    n: 'corto grave',
    de: [95, 130],
    dp: [0.016, 0.026],
    c: [0.05, 0.064],
    tic: [0.05, 0.12],
    tf: [1500, 2600],
    dr: [1.4, 2.4],
    cu: [0.1, 0.25],
  },
  { n: 'nota', de: [70, 95], dp: [0.02, 0.03], c: [0.09, 0.13], tic: [0.1, 0.2], tf: [1600, 2800], dr: [1.4, 2.6] },
  {
    n: 'doble capa',
    de: [160, 240],
    dp: [0.01, 0.016],
    c: [0.05, 0.07],
    tic: [0.06, 0.14],
    tf: [2600, 4600],
    dr: [1.6, 3],
    cu: [0.18, 0.32],
    ma: [240, 420],
  },
  { n: 'cuero', de: [120, 180], dp: [0.012, 0.02], c: [0.05, 0.075], tic: [0.3, 0.5], tf: [900, 1700], dr: [1, 1.8] },
  { n: 'profundo', de: [90, 130], dp: [0.04, 0.06], c: [0.1, 0.14], tic: [0.01, 0.04], tf: [1400, 2400], dr: [1.2, 2] },
  { n: 'goma', de: [190, 270], dp: [0.022, 0.034], c: [0.055, 0.08], tic: [0.01, 0.05], tf: [1800, 3000], dr: [1, 1.6] },
  {
    n: 'papel',
    de: [140, 210],
    dp: [0.012, 0.02],
    c: [0.05, 0.07],
    tic: [0.2, 0.35],
    tf: [5000, 7500],
    dr: [0.8, 1.4],
    ma: [1500, 2600],
  },
  {
    n: 'pecho',
    de: [170, 230],
    dp: [0.02, 0.03],
    c: [0.06, 0.08],
    tic: [0.03, 0.08],
    tf: [2200, 3600],
    dr: [1.2, 2.2],
    cu: [0.15, 0.28],
  },
]
const CLAPS = [
  { n: 'clasico', lo: [800, 1300], hi: [5000, 7500], m: [3, 3], sep: [0.009, 0.012], cola: [0.04, 0.06], rev: [0.3, 0.6] },
  {
    n: 'ancho',
    lo: [900, 1500],
    hi: [5500, 8500],
    m: [3, 4],
    sep: [0.008, 0.012],
    cola: [0.04, 0.07],
    rev: [0.4, 0.8],
    anc: [0.01, 0.022],
  },
  { n: 'corto', lo: [900, 1600], hi: [5000, 8000], m: [2, 3], sep: [0.006, 0.009], cola: [0.014, 0.026], rev: [0.12, 0.35] },
  { n: 'sala', lo: [600, 1100], hi: [4000, 6500], m: [3, 4], sep: [0.009, 0.014], cola: [0.05, 0.09], rev: [0.9, 1.6] },
  {
    n: 'chasquido',
    lo: [1700, 2600],
    hi: [6500, 10000],
    m: [1, 2],
    sep: [0.005, 0.008],
    cola: [0.02, 0.035],
    rev: [0.3, 0.8],
    to: [1500, 2300],
    tg: 0.4,
  },
  {
    n: 'con caja',
    lo: [900, 1500],
    hi: [6000, 9000],
    m: [2, 3],
    sep: [0.007, 0.01],
    cola: [0.05, 0.08],
    rev: [0.2, 0.5],
    to: [520, 700],
    tg: 0.14,
  },
  { n: 'apagado', lo: [450, 800], hi: [2600, 3800], m: [3, 3], sep: [0.009, 0.012], cola: [0.035, 0.06], rev: [0.3, 0.7] },
  {
    n: 'grupo',
    lo: [700, 1200],
    hi: [5000, 8000],
    m: [5, 7],
    sep: [0.006, 0.01],
    cola: [0.03, 0.06],
    rev: [0.3, 0.8],
    anc: [0.006, 0.014],
  },
  {
    n: 'aplauso y palo',
    lo: [900, 1500],
    hi: [5000, 8000],
    m: [2, 3],
    sep: [0.007, 0.011],
    cola: [0.03, 0.05],
    rev: [0.2, 0.5],
    to: [650, 950],
    tg: 0.16,
  },
  { n: 'flam', lo: [900, 1500], hi: [5000, 8000], m: [2, 2], sep: [0.022, 0.034], cola: [0.035, 0.06], rev: [0.3, 0.7] },
  { n: 'cueva', lo: [500, 900], hi: [3000, 5000], m: [2, 3], sep: [0.008, 0.013], cola: [0.03, 0.05], rev: [1.4, 2.4] },
  { n: 'lija', lo: [2600, 4000], hi: [7000, 9500], m: [3, 5], sep: [0.01, 0.016], cola: [0.07, 0.11], rev: [0.1, 0.3] },
  {
    n: 'dedos',
    lo: [1300, 2100],
    hi: [4200, 6200],
    m: [1, 1],
    sep: [0.004, 0.006],
    cola: [0.012, 0.022],
    rev: [0.4, 1],
    to: [900, 1400],
    tg: 0.5,
  },
  { n: 'papel', lo: [2200, 3400], hi: [8000, 11500], m: [3, 5], sep: [0.007, 0.012], cola: [0.025, 0.05], rev: [0.2, 0.6] },
]
const HATS = [
  { n: 'abierto', met: [0.3, 0.6], ru: [0.4, 0.7], d: [0.06, 0.11], hp: [5200, 7000], lp: [11000, 14000] },
  { n: 'cerrado', met: [0.2, 0.5], ru: [0.5, 0.8], d: [0.016, 0.03], hp: [5800, 7800], lp: [11000, 14500] },
  { n: 'ruido', met: [0, 0.05], ru: [0.8, 1], d: [0.03, 0.08], hp: [5000, 7600], lp: [10000, 14000] },
  { n: 'ride', met: [0.25, 0.5], ru: [0.1, 0.25], d: [0.09, 0.14], hp: [4600, 6000], lp: [9500, 12500], ca: [4400, 6000] },
  { n: 'chapa', met: [0.7, 1], ru: [0.05, 0.2], d: [0.03, 0.08], hp: [4600, 6400], lp: [8500, 12000] },
  { n: 'barrido', met: [0.1, 0.3], ru: [0.7, 1], d: [0.05, 0.1], hp: [4800, 6800], lp: [10000, 13000], at: [0.012, 0.03] },
  { n: 'crujiente', met: [0.1, 0.3], ru: [0.7, 1], d: [0.02, 0.05], hp: [7600, 9200], lp: [13000, 16000] },
  { n: 'oscuro', met: [0.2, 0.5], ru: [0.4, 0.7], d: [0.04, 0.09], hp: [4600, 5600], lp: [8000, 10000] },
  { n: 'platillo', met: [0.3, 0.5], ru: [0.5, 0.8], d: [0.1, 0.15], hp: [4600, 6400], lp: [10500, 14000] },
  { n: 'vapor', met: [0, 0.05], ru: [0.9, 1], d: [0.09, 0.16], hp: [4200, 6000], lp: [8000, 10500], at: [0.006, 0.016] },
  { n: 'moneda', met: [0.05, 0.15], ru: [0.1, 0.25], d: [0.04, 0.09], hp: [5200, 7000], lp: [11000, 15000], ca: [4200, 6800] },
  { n: 'lata', met: [0.8, 1], ru: [0, 0.1], d: [0.02, 0.05], hp: [5000, 6200], lp: [8500, 11500] },
  { n: 'seda', met: [0.05, 0.2], ru: [0.8, 1], d: [0.03, 0.07], hp: [8000, 9800], lp: [14000, 16000], at: [0.004, 0.01] },
  { n: 'viejo', met: [0.3, 0.6], ru: [0.5, 0.8], d: [0.03, 0.08], hp: [4800, 5800], lp: [7600, 9200] },
  { n: 'campanita', met: [0, 0.1], ru: [0.15, 0.35], d: [0.08, 0.15], hp: [4400, 6200], lp: [10000, 14000], ca: [4600, 6200] },
  { n: 'chispa', met: [0.2, 0.4], ru: [0.3, 0.5], d: [0.02, 0.05], hp: [6200, 8000], lp: [12000, 15000], ca: [6500, 9500] },
]
const SHAKERS = [
  { n: 'shaker', lo: [3000, 5200], hi: [7000, 10500], at: [0.35, 0.55], l: [0.8, 0.98] },
  { n: 'maraca', lo: [4200, 6500], hi: [9000, 12500], at: [0.08, 0.2], l: [0.35, 0.55] },
  { n: 'cabasa', lo: [3200, 5200], hi: [8000, 11500], at: [0.1, 0.3], l: [0.6, 0.85], gr: [55, 95] },
  { n: 'pandereta', lo: [4500, 6500], hi: [9000, 12500], at: [0.15, 0.35], l: [0.5, 0.8], ji: [0.2, 0.5] },
  { n: 'arena', lo: [2800, 3900], hi: [6200, 8600], at: [0.45, 0.6], l: [0.95, 1] },
  { n: 'caxixi', lo: [2800, 4000], hi: [6600, 9600], at: [0.2, 0.4], l: [0.6, 0.9], alt: [1.35, 1.8] },
  { n: 'huevo', lo: [5600, 7600], hi: [10500, 14000], at: [0.2, 0.4], l: [0.4, 0.65] },
  { n: 'semillas', lo: [2900, 4100], hi: [6400, 8800], at: [0.1, 0.3], l: [0.7, 0.95], gr: [28, 50] },
  { n: 'papel', lo: [6500, 8500], hi: [12000, 15500], at: [0.4, 0.6], l: [0.6, 0.9] },
  { n: 'guiro', lo: [2600, 4400], hi: [5800, 8600], at: [0.3, 0.5], l: [0.8, 1], gr: [100, 170] },
  { n: 'llaves', lo: [4200, 6000], hi: [8000, 11000], at: [0.06, 0.15], l: [0.3, 0.5], ji: [0.6, 1] },
  { n: 'lluvia', lo: [3600, 5600], hi: [6800, 9800], at: [0.1, 0.2], l: [0.9, 1], alt: [0.7, 0.85] },
  { n: 'soplo', lo: [2700, 3600], hi: [5200, 7200], at: [0.5, 0.7], l: [0.9, 1] },
  { n: 'grillo', lo: [6000, 8000], hi: [9000, 12000], at: [0.2, 0.4], l: [0.4, 0.7], gr: [60, 120] },
  { n: 'escobilla', lo: [2700, 3900], hi: [6800, 10000], at: [0.5, 0.7], l: [0.9, 1] },
  { n: 'cascabeles', lo: [5000, 7000], hi: [9500, 13000], at: [0.1, 0.25], l: [0.5, 0.7], ji: [0.5, 0.9] },
]
const PERCS = [
  { n: 'conga', f: [175, 260], d: [0.05, 0.09], par: 1.52, pa: 0.28, ru: 0.25 },
  { n: 'conga alta', f: [260, 350], d: [0.035, 0.065], par: 1.56, pa: 0.32, ru: 0.4 },
  { n: 'bongo', f: [330, 470], d: [0.035, 0.07], par: 1.58, pa: 0.28, ru: 0.3 },
  { n: 'tom', f: [112, 168], d: [0.08, 0.14], par: 1.5, pa: 0.25, ru: 0.08 },
  { n: 'tom seco', f: [140, 210], d: [0.035, 0.06], par: 1.6, pa: 0.2, ru: 0.15 },
  { n: 'madera', f: [780, 1500], d: [0.012, 0.032], par: 2.7, pa: 0.28, ru: 0.1 },
  { n: 'udu', f: [150, 215], d: [0.07, 0.12], par: 1.02, pa: 0.2, ru: 0.05, su: 1.5 },
  { n: 'djembe', f: [200, 320], d: [0.04, 0.075], par: 2.1, pa: 0.4, ru: 0.5 },
  { n: 'tabla', f: [240, 380], d: [0.08, 0.14], par: 2, pa: 0.3, ru: 0.12, de: 0.72 },
  { n: 'clave', f: [1700, 2500], d: [0.014, 0.028], par: 1.01, pa: 0.2, ru: 0.03 },
  { n: 'cencerro', f: [500, 680], d: [0.03, 0.07], par: 1.505, pa: 0.8, ru: 0.05, w: TRI },
  { n: 'gota', f: [700, 1300], d: [0.03, 0.06], par: 1.5, pa: 0.1, ru: 0.02, de: 0.45 },
  { n: 'aro', f: [420, 560], d: [0.012, 0.022], par: 3.9, pa: 0.7, ru: 0.35 },
  { n: 'timbal', f: [280, 420], d: [0.06, 0.11], par: 1.83, pa: 0.5, ru: 0.2 },
  { n: 'cajon', f: [120, 190], d: [0.03, 0.055], par: 2.4, pa: 0.3, ru: 0.7 },
  { n: 'bombo de mano', f: [95, 140], d: [0.06, 0.1], par: 1.9, pa: 0.35, ru: 0.35 },
  { n: 'coco', f: [900, 1400], d: [0.02, 0.04], par: 1.45, pa: 0.5, ru: 0.2 },
  { n: 'triangulo suave', f: [1500, 2200], d: [0.04, 0.08], par: 1.42, pa: 0.5, ru: 0.02 },
  { n: 'botella', f: [500, 900], d: [0.05, 0.09], par: 2.02, pa: 0.12, ru: 0.3 },
  { n: 'lata', f: [600, 1000], d: [0.03, 0.06], par: 1.79, pa: 0.7, ru: 0.15 },
]
// la zona de cada elemento en Hz: las perillas cambian el brillo y la forma, pero el sonido tiene que seguir viviendo aca
const ZONA = {
  kick: [35, 150],
  bajo: [35, 300],
  pad: [130, 2500],
  pluck: [180, 5000],
  perc: [90, 3500],
  clap: [500, 9000],
  shaker: [2500, 16000],
  hihat: [4000, 18000],
}
const CUIDA = {
  kick: [28, 9000],
  bajo: [30, 1800],
  pad: [150, 5000],
  pluck: [170, 7500],
  perc: [95, 5000],
  clap: [480, 10000],
  shaker: [2500, 16000],
  hihat: [4000, 17000],
}
const TIPOS = { kick: KICKS, clap: CLAPS, hihat: HATS, shaker: SHAKERS, perc: PERCS, bajo: BAJOS, pluck: PLUCKS, pad: PADS }
// cuanto se puede correr cada perilla sin que un pluck deje de ser un pluck
const JUEGO = {
    bajo: { cut: 15, res: 26, amt: 26, fd: 24, vr: 8, det: 28 },
    pluck: { cut: 15, res: 22, amt: 20, fd: 20, vr: 18, det: 26, va: 0 },
    pad: { cut: 14, res: 14, amt: 12, fa: 28, fd: 16, va: 14, vr: 18, det: 26 },
  },
  TOPE = {
    bajo: { cut: [5, 50], vr: [2, 24], fd: [5, 90], amt: [0, 75], res: [0, 72] },
    pluck: { cut: [12, 58], fd: [10, 62], vr: [6, 52] },
    pad: { va: [34, 74], vr: [34, 90], cut: [22, 72] },
  }
const ESC = {
  menor: [0, 2, 3, 5, 7, 8, 10],
  dorica: [0, 2, 3, 5, 7, 9, 10],
  mixo: [0, 2, 4, 5, 7, 9, 10],
  lidia: [0, 2, 4, 6, 7, 9, 11],
}
const ACO = {
  menor: [[0], [0, 5], [0, 6], [0, 3], [0, 4], [5, 6], [5, 0], [0, 2], [3, 5]],
  dorica: [[0], [0, 3], [0, 6], [0, 4], [3, 0], [0, 1]],
  mixo: [[0], [0, 6], [0, 3], [3, 0], [0, 4]],
  lidia: [[0], [0, 1], [0, 5], [0, 4], [5, 1]],
}
const VOCES = [
  [0, 4, 6, 8],
  [0, 2, 4, 8],
  [0, 3, 4, 8],
  [0, 4, 9, 13],
  [0, 4, 6, 9],
  [0, 2, 6, 11],
]
const euc = (k, n, g) => Array.from({ length: n }, (_, i) => ((i + g) * k) % n < k)
// --- un loop: tempo, tono, acordes, ritmos y timbres, todo sale de un numero
function tema(sem, evita = {}) {
  const r = dados(sem * 7919 + 13),
    uno = (l) => l[(r() * l.length) | 0],
    si = (p) => r() < p,
    en = (a, b) => a + r() * (b - a)
  const elige = (L, k, n = 1) => {
    const q = L.filter((x) => !(evita[k] || []).includes(x.n)),
      l = (q.length >= n ? q : L)
        .map((x) => [r(), x])
        .sort((a, b) => a[0] - b[0])
        .slice(0, n)
        .map((x) => x[1])
    M.tip[k] = l.map((x) => x.n)
    return n === 1 ? l[0] : l
  }
  const abre = (t) => Object.fromEntries(Object.entries(t).map(([k, v]) => [k, Array.isArray(v) ? en(v[0], v[1]) : v])),
    mm = (x, a, b) => Math.max(a, Math.min(b, x))
  // el mismo tipo de sonido nunca sale igual: se le corren todas las perillas
  const mueve = (t, q) => {
    const X = {
      ...t,
      sub: t.sub && t.sub * en(0.35, 1.4),
      dr: en(0.5, 3.6),
      ens: t.ens ? t.ens * en(0.6, 1.3) : si(0.25) ? en(0.2, 0.7) : 0,
    }
    if (t.fm)
      X.fm = [
        t.fm[0] *
          (si(0.3)
            ? uno([0.5, 2].filter((x) => t.fm[0] * x >= 1 && t.fm[0] * x < 9 && Number.isInteger(t.fm[0] * x)).concat(1))
            : 1),
        t.fm[1] * en(0.45, 1.9),
        t.fm[2] * en(0.6, 1.8),
        t.fm[3] * en(0.65, 1.5),
      ]
    else if (t.mod) {
      const br = en(0.4, 2.1),
        es = en(0.985, 1.02),
        la = en(0.6, 1.6)
      X.mod = t.mod.map(([p, v, d], i) => [i ? p * es : p, i ? v * br * en(0.7, 1.4) : v, d * la])
      X.golpe = en(0, 0.3)
    } else if (t.ks) X.ks = [mm(t.ks[0] * en(0.5, 1.6), 0.1, 1), t.ks[1] * en(0.55, 1.7)]
    else {
      X.P = {}
      for (const k of ['cut', 'res', 'amt', 'fa', 'fd', 'va', 'vr', 'det', 'la']) {
        const [a, b] = TOPE[q][k] || [0, 100]
        X.P[k] = t.P[k] || JUEGO[q][k] ? mm((t.P[k] || 0) + en(-1, 1) * (JUEGO[q][k] || 0), a, b) : 0
      }
      if (si(q === 'bajo' ? 0.2 : 0.3)) X.P.la = en(12, 55)
      X.bar = (t.bar || (q === 'bajo' ? 0 : 8)) * en(0.4, 1.7)
    }
    return X
  }
  const M = {
    sem,
    bpm: 119 + ((r() * 7) | 0),
    esc: uno(['menor', 'menor', 'menor', 'dorica', 'dorica', 'mixo', 'lidia']),
    raiz: 29 + ((r() * 12) | 0),
    tip: {},
    lfo: uno([2, 3, 4, 5, 6, 8, 12]),
  }
  M.nf = Math.round((60 / M.bpm) * 8 * SR)
  M.lt = M.nf / SR
  M.s = M.lt / PAS
  M.sw = uno([0, 0, 0.06, 0.1, 0.14, 0.18])
  const E = ESC[M.esc]
  M.nota = (g, o) => M.raiz + E[((g % 7) + 7) % 7] + 12 * Math.floor(g / 7) + 12 * o
  M.ac = uno(ACO[M.esc])
  M.giro = uno([16, 16, 16, 24, 20])
  M.acorde = (p) => (M.ac.length > 1 && p >= M.giro ? M.ac[1] : M.ac[0])
  M.kick = {
    ...abre(elige(KICKS, 'kick')),
    f: uno(
      [0, 0, 0, 4, 3].map((g) => {
        let f = hz(M.nota(g, 0))
        while (f > 63) f /= 2
        while (f < 40) f *= 1.5
        return f
      }),
    ),
  }
  for (const [k, a] of [
    ['de', 0.3],
    ['dp', 0.4],
    ['c', 0.3],
    ['dr', 0.3],
    ['tf', 0.4],
  ])
    M.kick[k] *= en(1 - a, 1 + a)
  M.kick.tic *= en(0.2, 1.8)
  M.kick.c = Math.max(0.046, M.kick.c)
  if (!M.kick.cu && si(0.3)) M.kick.cu = en(0.08, 0.3)
  M.clap = { ...abre(elige(CLAPS, 'clap')), sombra: uno([0, 0, 0, 7, 15, 11, 14, 6]), sg: en(0.2, 0.45), pan: en(-0.15, 0.15) }
  M.clap.m = Math.round(M.clap.m)
  const hx = si(0.6) ? Array.from({ length: 1 + ((r() * 4) | 0) }, () => uno([0, 1, 3, 4, 5, 7, 8, 9, 11, 12, 13, 15])) : null,
    sx = si(0.5) ? Array.from({ length: 1 + ((r() * 3) | 0) }, () => 1 + ((r() * 31) | 0)) : []
  const ah = uno([[], [], [3], [0, 3], [1, 3], [0], [1], [0, 1, 3]]),
    hv = en(0.14, 0.42),
    hc = uno([0, 0, 13, 15, 29, 31, 27])
  M.hat = {
    ...abre(elige(HATS, 'hihat')),
    base: en(230, 520),
    mt: uno([
      [1, 1.342, 1.791, 2.117, 2.601, 3.173],
      [1, 1.52, 2.14, 2.73, 3.41, 4.33],
      [1, 1.183, 1.457, 1.88, 2.29, 2.93],
      [1, 1.414, 1.95, 2.45, 3.6, 5.1],
    ]).map((x) => x * en(0.95, 1.05)),
    pat: Array.from({ length: PAS }, (_, p) =>
      p % 4 === 2 ? 1 : (hx ? hx.includes(p % 16) : ah.includes(p % 4)) ? hv * en(0.8, 1.2) : hc && p === hc ? 0.5 : 0,
    ),
  }
  const ac = uno([
      [1, 0.5, 0.8, 0.5],
      [0.65, 0.4, 1, 0.5],
      [0.9, 0.55, 0.7, 0.95],
      [0.5, 0.3, 1, 0.75],
      [1, 0.35, 0.55, 0.8],
      [0.45, 0.8, 1, 0.6],
      [1, 0.7, 0.4, 0.7],
    ]).map((x) => x * en(0.8, 1.15)),
    hu = uno([[], [], [], [1], [13], [5, 13], [9], [15], [3, 11]])
  M.sha = {
    ...abre(elige(SHAKERS, 'shaker')),
    pat: Array.from({ length: PAS }, (_, p) => (hu.includes(p % 16) || sx.includes(p) ? 0 : ac[p % 4])),
  }
  M.per = elige(PERCS, 'perc', uno([2, 2, 3])).map((x, k) => {
    const e = euc(uno([3, 4, 5, 5, 7]), 16, (r() * 16) | 0),
      fin = si(0.6) ? 12 + ((r() * 4) | 0) : -1
    return {
      ...abre(x),
      par: x.par * en(0.94, 1.07),
      pa: x.pa * en(0.6, 1.5),
      ru: x.ru * en(0.5, 1.6),
      pan: [-0.45, 0.45, 0.1][k] * en(0.4, 1.3) * (si(0.5) ? 1 : -1),
      g: [1, 0.75, 0.6][k],
      pat: Array.from({ length: PAS }, (_, p) => {
        const b = p % 16
        if (b % 4 === 0 && !si(0.25)) return 0
        if (p >= 16 && b === fin) return 1
        return e[b] ? en(0.45, 1) : 0
      }),
    }
  })
  M.perev = en(0.15, 0.6)
  M.hat.d *= en(0.65, 1.5)
  M.hat.hp *= en(0.85, 1.15)
  M.hat.lp *= en(0.85, 1.12)
  M.hat.ru *= en(0.5, 1.5)
  M.sha.lo *= en(0.8, 1.25)
  M.sha.hi *= en(0.82, 1.2)
  M.clap.cola *= en(0.7, 1.4)
  // cada parte pasa ademas por su propia ecualizacion y su propia sala, como si viniera de otro sample
  const ZO = {
    kick: [90, 5000],
    clap: [700, 8000],
    hihat: [4500, 13000],
    shaker: [2500, 12000],
    perc: [180, 5000],
    bajo: [90, 1800],
    pluck: [260, 6000],
    pad: [230, 4500],
  }
  M.col = {}
  M.sala = {}
  for (const p of PARTES) {
    const [a, b] = ZO[p]
    M.col[p] = [0, 1].map(() => [
      a * Math.pow(b / a, r()),
      en(3, 8) * (si(0.5) ? 1 : -1) * (p === 'kick' ? 0.7 : 1),
      en(0.5, 1.6),
    ])
    M.sala[p] = (r() * 5) | 0
  }
  // bajo: un ritmo de un compas que se repite, con la cola del segundo cambiada
  const rit = uno(['rueda', 'rueda', 'contra', 'galope', 'sincopa', 'sincopa', 'largo', 'arpegio']),
    RB = {
      rueda: () => [2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15].filter((x) => (x % 4 ? !si(0.12) : si(0.2))),
      contra: () => [2, 6, 10, 14].concat(si(0.6) ? [uno([3, 7, 11, 15])] : []),
      galope: () => [2, 3, 6, 7, 10, 11, 14, 15].filter(() => !si(0.08)),
      sincopa: () =>
        uno([
          [3, 6, 10, 11, 14],
          [2, 5, 7, 10, 14],
          [0, 3, 6, 10, 13],
          [3, 6, 9, 11, 14],
          [2, 3, 7, 10, 13],
          [0, 3, 7, 10, 11, 14],
        ]),
      largo: () =>
        uno([
          [2, 10, 15],
          [1, 7, 10],
          [2, 7, 11],
          [3, 10, 14],
        ]),
      arpegio: () => [0, 2, 4, 6, 8, 10, 12, 14].map((x) => x + (si(0.2) ? 1 : 0)),
    }
  const hb = [...new Set(RB[rit]())].sort((a, b) => a - b),
    gb = hb.map((_, i) => (rit === 'arpegio' ? uno([0, 0, 4, 7, 7, 2]) : i && si(0.26) ? uno([7, 7, 4, -1, 2]) : 0)),
    cola = si(0.75)
      ? uno([
          [4, 6],
          [2, 4],
          [7, 6],
          [-1, 2],
          [7, 4],
        ])
      : null,
    lb = rit === 'largo' ? en(2, 4) : en(0.55, 1.05)
  M.rit = rit
  M.b = []
  for (const c of [0, 1])
    hb.forEach((b, i) => {
      const f = c && cola ? i - (hb.length - 2) : -1
      M.b.push({ p: c * 16 + b, g: f >= 0 ? cola[f] : gb[i], l: lb, v: b % 4 === 2 ? 1 : en(0.7, 0.95) })
    })
  M.bt = mueve(elige(BAJOS, 'bajo'), 'bajo')
  M.bsc = en(0.55, 0.9)
  // pluck: un dibujo de notas del acorde sobre un ritmo que no cae siempre igual
  const rp = uno(['tres', 'tres', 'puntillo', 'corrido', 'motivo', 'motivo', 'llamada']),
    giro = (r() * 16) | 0,
    kp = uno([5, 6, 7, 9]),
    eu = euc(kp, 16, giro),
    HP = {
      tres: () => Array.from({ length: PAS }, (_, p) => p).filter((p) => p % 3 === 0 && p < 31),
      puntillo: () => [0, 3, 6, 9, 12, 14, 16, 19, 22, 25, 28, 30],
      corrido: () => Array.from({ length: PAS }, (_, p) => p).filter((p) => p % 4 === 0 || !si(0.3)),
      motivo: () => Array.from({ length: PAS }, (_, p) => p).filter((p) => eu[p % 16] && !(p > 26 && si(0.4))),
      llamada: () => [0, 3, 6, 10, uno([12, 13, 14]), 16 + uno([2, 3, 6]), 16 + uno([10, 11, 14])],
    }
  const hp = HP[rp](),
    fig = uno([
      [0, 2, 4, 7],
      [0, 4, 7, 9],
      [7, 4, 2, 0],
      [0, 4, 2, 7, 4],
      [0, 7, 4, 8],
      [4, 7, 8, 11],
      [0, 2, 4, 6, 8],
    ]),
    ped = si(0.3)
  M.rp = rp
  M.p = hp.map((p, i) => ({
    p,
    g: ped && i % 2 ? 0 : si(0.14) ? uno([1, 3, 6, 9]) : fig[i % fig.length],
    v: p % 4 === 0 ? 1 : en(0.5, 0.95),
    pan: ((i % 3) - 1) * 0.35,
  }))
  M.po = uno([2, 2, 3])
  M.pt = mueve(elige(PLUCKS, 'pluck'), 'pluck')
  M.eco = { t: uno([3, 3, 3, 4, 2]), f: en(0.28, 0.52), w: en(0.25, 0.6), lp: en(1500, 4200) }
  M.prev = en(0.25, 0.8)
  const v1 = uno(VOCES),
    v2 = uno([v1, uno(VOCES)])
  M.d = {
    t: mueve(elige(PADS, 'pad'), 'pad'),
    v: [v1, v2],
    sube: si(0.5) ? 1 : 0,
    bar: en(6, 20),
    rev: en(0.6, 1.1),
    sc: en(0.25, 0.6),
  }
  // frases cortas para la ronda de perillas
  const fr = uno([
      [0, 3, 6, 8, 11, 14],
      [0, 3, 6, 10, 12],
      [0, 4, 7, 10, 14],
      [2, 5, 8, 11, 14],
      [0, 6, 8, 11],
      [0, 3, 8, 11, 14],
      [0, 2, 6, 8, 12],
    ]),
    f1 = uno([
      [0, 2, 4, 7, 4, 2],
      [0, 4, 7, 9, 7, 4],
      [7, 4, 2, 0, 2, 4],
      [4, 0, 7, 2, 8, 4],
    ])
  M.f = [0, 1].flatMap((c) =>
    fr.map((b, i) => ({ p: c * 16 + b, g: c && i === fr.length - 1 ? uno([2, 4, 8]) : f1[i % f1.length] })),
  )
  const fb = uno([
    [0, 3, 6, 10, 12],
    [2, 6, 10, 14],
    [0, 3, 8, 11],
    [0, 6, 10, 14],
    [2, 5, 10, 13],
  ])
  M.fb = [0, 1].flatMap((c) => fb.map((b, i) => ({ p: c * 16 + b, g: i === 3 ? uno([7, 4, 0]) : 0 })))
  M.fd = uno([
    [0, 8, 16, 24],
    [0, 16],
    [0, 12, 16, 28],
    [0, 10, 16, 26],
  ])
  return M
}
// --- piezas de sonido
function ruido(A, sem) {
  const b = A.createBuffer(1, SR * 2, SR),
    d = b.getChannelData(0),
    r = dados(sem)
  for (let i = 0; i < d.length; i++) d[i] = r() * 2 - 1
  return b
}
const SALAS = [
    [2.6, 5.2, 0.5, 0.06],
    [1.1, 5.5, 0.8, 0.2],
    [0.55, 5.5, 0.9, 0.35],
    [3.2, 5, 0.22, 0.03],
    [1.8, 5.5, 1, 0.5],
  ],
  IR = [] // [segundos, caida, brillo al empezar, brillo al final]: grande, placa, cuarto, oscura, brillante
function sala(A, q = 0) {
  if (!IR[q]) {
    const [se, ca, b0, b1] = SALAS[q],
      n = (SR * se) | 0,
      I = new AudioBuffer({ length: n, numberOfChannels: 2, sampleRate: SR })
    for (let c = 0; c < 2; c++) {
      const d = I.getChannelData(c),
        r = dados(77 + c + q * 9)
      let y = 0,
        z = 0,
        e = 0
      for (let i = 0; i < n; i++) {
        const x = i / n,
          k = b0 * Math.pow(1 - x, 2) + b1 * 0.5
        y += Math.min(1, k) * (r() * 2 - 1 - y)
        z += 0.012 * (y - z)
        d[i] = (y - z) * Math.exp(-ca * x) * Math.min(1, i / (q === 2 ? 200 : 900))
        e += d[i] * d[i]
      }
      e = Math.sqrt(e) / 9
      for (let i = 0; i < n; i++) d[i] /= e
    }
    IR[q] = I
  }
  const v = A.createConvolver()
  v.normalize = true
  v.buffer = IR[q]
  return v
}
const cinta = (A, k) => {
  const w = A.createWaveShaper(),
    c = new Float32Array(1025)
  for (let i = 0; i < 1025; i++) c[i] = Math.tanh((i / 512 - 1) * k) / Math.tanh(k)
  w.curve = c
  w.oversample = '2x'
  return w
}
// una nota de synth: dos ondas, filtro con su envolvente y su LFO, volumen con la suya
const ONDAS = {
  P25: (n) => (2 / (n * Math.PI)) * Math.sin(n * Math.PI * 0.25),
  P12: (n) => (2 / (n * Math.PI)) * Math.sin(n * Math.PI * 0.125) * 1.4,
  ORG: (n) => [0, 1, 0.8, 0.6, 0.5, 0, 0.3, 0, 0.25][n] || 0,
  HUE: (n) => (n % 2 ? (1 / n) * (n > 2 && n < 8 ? 1.5 : 1) : 0.04 / n),
}
const onda = (A, s, w) => {
  if (!ONDAS[w]) {
    s.type = w
    return
  }
  A.ond = A.ond || {}
  if (!A.ond[w]) {
    const a = new Float32Array(48),
      b = new Float32Array(48)
    for (let n = 1; n < 48; n++) b[n] = ONDAS[w](n)
    A.ond[w] = A.createPeriodicWave(a, b, { disableNormalization: true })
  }
  s.setPeriodicWave(A.ond[w])
}
function subo(A, sal, t, f, fin, g) {
  const s = A.createOscillator(),
    e = A.createGain()
  s.frequency.value = f
  e.gain.value = 0
  e.gain.setValueAtTime(0, t)
  e.gain.linearRampToValueAtTime(g, t + 0.008)
  e.gain.setValueAtTime(g, fin)
  e.gain.setTargetAtTime(0, fin, 0.02)
  s.connect(e)
  e.connect(sal)
  s.start(t)
  s.stop(fin + 0.2)
}
function voz(A, sal, t, f, dur, P, g, o = {}) {
  const Fs = Array.from({ length: o.k ? 2 : 1 }, () => A.createBiquadFilter()),
    F = Fs[0],
    G = A.createGain(),
    c = CORTE(P.cut),
    pic = Math.min(15000, c * Math.pow(2, (P.amt / 100) * 5 * (o.v || 1))),
    fa = T.fa(P.fa),
    va = T.va(P.va),
    vr = T.vr(P.vr),
    fin = t + Math.max(dur, va + 0.01),
    lar = fin + vr * 1.6
  Fs.forEach((F, i) => {
    F.type = o.fil || 'lowpass'
    F.Q.value = o.fil ? 0.7 + P.res / 25 : i ? 0 : (P.res / 100) * 17
    F.frequency.setValueAtTime(c, t)
    F.frequency.exponentialRampToValueAtTime(pic, t + fa)
    F.frequency.setTargetAtTime(c, t + fa, T.fd(P.fd) / 3)
  })
  if (o.k) F.connect(Fs[1])
  if (P.la > 0) {
    const K = A.createGain()
    if (!A.lfo) {
      A.lfo = A.createOscillator()
      A.lfo.frequency.value = (A.vlfo || 6) / A.lt
      A.lfo.start(0)
    }
    K.gain.value = P.la * 28
    A.lfo.connect(K)
    Fs.forEach((F) => K.connect(F.detune))
  }
  if (o.bar) {
    if (!A.bar) {
      A.bar = A.createOscillator()
      A.bar.frequency.value = 1 / A.lt
      A.bar.start(0)
      A.bk = A.createGain()
      A.bk.gain.value = o.bar * 60
      A.bar.connect(A.bk)
    }
    Fs.forEach((F) => A.bk.connect(F.detune))
  }
  G.gain.setValueAtTime(0, t)
  G.gain.linearRampToValueAtTime(g, t + va)
  G.gain.setValueAtTime(g, fin)
  G.gain.setTargetAtTime(0, fin, vr / 4)
  Fs[Fs.length - 1].connect(G)
  let x = G
  if (o.pan) {
    x = A.createStereoPanner()
    x.pan.value = o.pan
    G.connect(x)
  }
  x.connect(sal)
  const w = o.o || [SAW, SAW]
  ;[-1, 1].forEach((d, i) => {
    const s = A.createOscillator()
    onda(A, s, w[i])
    s.frequency.value = f * (o.oct && i ? Math.pow(2, o.oct / 12) : 1)
    s.detune.value = d * P.det * 0.34
    s.connect(F)
    s.start(t)
    s.stop(lar)
  })
  if (o.sub) {
    const z = A.createOscillator(),
      y = A.createGain()
    z.frequency.value = f
    y.gain.value = o.sub
    z.connect(y)
    y.connect(G)
    z.start(t)
    z.stop(lar)
  }
}
function golpe(A, sal, t, f, de, dp, d, g, pan, w) {
  const o = A.createOscillator(),
    e = A.createGain()
  if (w) o.type = w
  o.frequency.setValueAtTime(de, t)
  o.frequency.setTargetAtTime(f, t, dp)
  e.gain.setValueAtTime(0, t)
  e.gain.linearRampToValueAtTime(g, t + 0.002)
  e.gain.setTargetAtTime(0, t + 0.004, d)
  o.connect(e)
  let x = e
  if (pan) {
    x = A.createStereoPanner()
    x.pan.value = pan
    e.connect(x)
  }
  x.connect(sal)
  o.start(t)
  o.stop(t + d * 7 + 0.03)
}
function fm(A, sal, t, f, [ra, ind, di, da], g, pan) {
  const c = A.createOscillator(),
    m = A.createOscillator(),
    i = A.createGain(),
    e = A.createGain(),
    p = A.createStereoPanner()
  c.frequency.value = f
  m.frequency.value = f * ra
  i.gain.setValueAtTime(f * ra * ind, t)
  i.gain.setTargetAtTime(0, t, di)
  m.connect(i)
  i.connect(c.frequency)
  e.gain.setValueAtTime(0, t)
  e.gain.linearRampToValueAtTime(g, t + 0.003)
  e.gain.setTargetAtTime(0, t + 0.003, da / 2.6)
  c.connect(e)
  p.pan.value = pan || 0
  e.connect(p)
  p.connect(sal)
  for (const o of [c, m]) {
    o.start(t)
    o.stop(t + da * 2.4)
  }
}
// golpes con parciales (kalimba, handpan, marimba...) y cuerda pulsada (Karplus-Strong)
function modos(A, sal, t, f, L, g, pan, tac = 0, va = 0, dur = 0) {
  const p = A.createStereoPanner()
  p.pan.value = pan || 0
  p.connect(sal)
  for (const [k, v, d] of L) {
    const fr = f * k
    if (fr > 15000) continue
    const o = A.createOscillator(),
      e = A.createGain()
    o.frequency.value = fr
    e.gain.value = 0
    e.gain.setValueAtTime(0, t)
    if (va) {
      e.gain.linearRampToValueAtTime(g * v, t + va)
      e.gain.setValueAtTime(g * v, t + dur)
      e.gain.setTargetAtTime(0, t + dur, 0.25)
    } else {
      e.gain.linearRampToValueAtTime(g * v, t + 0.002)
      e.gain.setTargetAtTime(0, t + 0.002, d / 2.6)
    }
    o.connect(e)
    e.connect(p)
    o.start(t)
    o.stop(t + (va ? dur + 1.4 : d * 2.4 + 0.02))
  }
  if (tac) golpe(A, p, t, f * 6, f * 7, 0.002, 0.004, g * tac)
}
function pulsa(A, sal, t, f, [br, du], g, pan) {
  const k = Math.round(f * 100)
  A.cu = A.cu || {}
  if (!A.cu[k]) {
    const N = Math.max(8, Math.round(SR / f - 0.5)),
      n = (SR * Math.min(1.8, du * 1.6 + 0.1)) | 0,
      b = A.createBuffer(1, n, SR),
      d = b.getChannelData(0),
      r = dados(k),
      q = Math.pow(0.001, N / SR / du)
    let y = 0,
      m = 0
    for (let i = 0; i < N; i++) {
      y += br * (r() * 2 - 1 - y)
      d[i] = y
      m += y
    }
    let p = 0
    for (let i = 0; i < N; i++) {
      d[i] -= m / N
      p = Math.max(p, Math.abs(d[i]))
    }
    for (let i = 0; i < N; i++) d[i] /= p
    for (let i = N; i < n; i++) d[i] = q * 0.5 * (d[i - N] + (i > N ? d[i - N - 1] : 0))
    for (let i = 0; i < 400; i++) d[n - 1 - i] *= i / 400
    A.cu[k] = [b, (f * (N + 0.5)) / SR]
  }
  const s = A.createBufferSource(),
    e = A.createGain(),
    p = A.createStereoPanner()
  s.buffer = A.cu[k][0]
  s.playbackRate.value = A.cu[k][1]
  e.gain.value = g
  p.pan.value = pan || 0
  s.connect(e)
  e.connect(p)
  p.connect(sal)
  s.start(t)
}
// --- arma una parte sola (o el sonido de la ronda de perillas) y devuelve un loop de 2 compases que empalma justo
async function arma(M, parte, solo) {
  const A = new OfflineAudioContext(2, M.nf * 2, SR),
    out = A.createGain()
  A.lt = M.lt
  A.vlfo = solo ? 6 : M.lfo
  out.gain.value = 0.5
  let fi = A.destination
  if (!solo)
    for (const [f, g, q] of M.col[parte]) {
      const b = A.createBiquadFilter()
      b.type = 'peaking'
      b.frequency.value = f
      b.gain.value = g
      b.Q.value = q
      b.connect(fi)
      fi = b
    }
  {
    const [lo, hi] = CUIDA[solo ? solo.son : parte],
      L = [
        ['highpass', lo],
        ['lowpass', hi],
      ]
    if (!solo && lo > 400) L.push(['highpass', lo])
    for (const [t, f] of L) {
      const b = A.createBiquadFilter()
      b.type = t
      b.frequency.value = f
      b.Q.value = 0
      b.connect(fi)
      fi = b
    }
  }
  out.connect(fi)
  const S = M.s,
    t0 = (i) => i * S + (i % 2 ? M.sw * S : 0),
    bus = (rev, sc, dr) => {
      const g = A.createGain(),
        d = A.createGain()
      let x = g
      if (dr) {
        x = cinta(A, dr)
        g.connect(x)
      }
      x.connect(d)
      d.connect(out)
      if (rev) {
        const v = sala(A, solo ? 0 : M.sala[parte]),
          s = A.createGain()
        s.gain.value = rev
        d.connect(s)
        s.connect(v)
        v.connect(out)
      }
      if (sc)
        for (let i = 0; i < PAS / 2; i++) {
          const t = i * 4 * S
          if (i) d.gain.linearRampToValueAtTime(1 - sc, t)
          else d.gain.setValueAtTime(1 - sc, 0)
          d.gain.linearRampToValueAtTime(1 - sc * 0.45, t + S * 1.1)
          d.gain.linearRampToValueAtTime(1, t + S * 2.8)
          d.gain.setValueAtTime(1, t + S * 4 - 0.012)
        }
      return g
    }
  const eco = (g, E) => {
    const n = A.createGain()
    n.connect(g)
    let a = n
    for (const pan of [-0.6, 0.6]) {
      const d = A.createDelay(2),
        f = A.createGain(),
        l = A.createBiquadFilter(),
        w = A.createGain(),
        p = A.createStereoPanner()
      d.delayTime.value = S * E.t
      l.type = 'lowpass'
      l.frequency.value = E.lp
      w.gain.value = E.w
      f.gain.value = E.f * E.f
      a.connect(d)
      d.connect(l)
      l.connect(w)
      w.connect(p)
      p.pan.value = pan
      p.connect(g)
      if (pan < 0) {
        a = A.createGain()
        a.gain.value = E.f
        l.connect(a)
        const d2 = A.createDelay(2)
        d2.delayTime.value = S * E.t
        l.connect(f)
        f.connect(d2)
        d2.connect(d)
      }
    }
    return n
  }
  const N = ruido(A, M.sem + 5),
    az = dados(M.sem + 31),
    nd = Array.from({ length: PAS }, () => az() * 1.5)
  const soplo = (sal, t, lo, hi, forma, d, at) => {
    const s = A.createBufferSource(),
      h = A.createBiquadFilter(),
      l = A.createBiquadFilter(),
      e = A.createGain()
    s.buffer = N
    h.type = 'highpass'
    h.frequency.value = lo
    l.type = 'lowpass'
    l.frequency.value = hi
    s.connect(h)
    h.connect(l)
    l.connect(e)
    e.connect(sal)
    forma(e.gain, t)
    s.start(t, at, d)
  }
  // ensamble: dos copias con demora que se mueve despacio (vueltas enteras por loop, para que empalme)
  const ensamble = (sal, q) => {
    const n = A.createGain()
    n.connect(sal)
    ;[
      [2, 0.011, -0.8],
      [3, 0.016, 0.8],
    ].forEach(([w, d0, pan]) => {
      const d = A.createDelay(0.1),
        o = A.createOscillator(),
        k = A.createGain(),
        g = A.createGain(),
        p = A.createStereoPanner()
      d.delayTime.value = d0
      o.frequency.value = w / M.lt
      k.gain.value = 0.0028
      g.gain.value = q * 0.8
      p.pan.value = pan
      o.connect(k)
      k.connect(d.delayTime)
      o.start(0)
      n.connect(d)
      d.connect(g)
      g.connect(p)
      p.connect(sal)
    })
    return n
  }
  const cada = (fn) => {
      for (let i = 0; i < PAS * 2; i++) fn(i % PAS, t0(i))
    },
    veces = (l, fn) => {
      for (const v of [0, 1]) l.forEach((n, k) => fn(n, t0(n.p + v * PAS), k))
    }
  if (solo) {
    const { son, P, o } = solo,
      g = bus(0.05)
    if (son === 'pad')
      veces(
        M.fd.map((p, k) => ({ p, l: (M.fd[k + 1] ?? PAS) - p })),
        (n, t) => {
          const c = M.acorde(n.p)
          ;[0, 2, 4].forEach((x, k) => voz(A, g, t, hz(M.nota(c + x, 2)), S * (n.l - 2.2), P, 0.13, { ...o, pan: (k - 1) * 0.5 }))
        },
      )
    else if (son === 'bajo')
      veces(M.fb, (n, t) => voz(A, g, t, hz(M.nota(M.acorde(n.p) + n.g, 0) + (M.raiz < 34 ? 12 : 0)), S * 2, P, 0.3, o))
    else
      veces(M.f, (n, t, k) =>
        voz(A, g, t, hz(M.nota(M.acorde(n.p) + n.g, M.po)), S * 1.6, P, 0.3, { ...o, pan: ((k % 3) - 1) * 0.3 }),
      )
  } else if (parte === 'kick') {
    const K = M.kick,
      g = bus(0, 0, K.dr)
    cada((p, t) => {
      if (p % 4) return
      golpe(A, g, t, K.f, K.de, K.dp, K.c, 0.9)
      if (K.cu) golpe(A, g, t, K.f * 2, K.de * 1.2, K.dp * 0.8, K.c * 0.3, K.cu)
      if (K.ma) golpe(A, g, t, K.ma, K.ma * 1.2, 0.002, 0.006, 0.25)
      soplo(
        g,
        t,
        K.tf,
        9000,
        (q, t) => {
          q.setValueAtTime(K.tic, t)
          q.setTargetAtTime(0, t, 0.0025)
        },
        0.03,
        p * 0.01,
      )
    })
  } else if (parte === 'clap') {
    const C = M.clap,
      g = bus(C.rev),
      lado = (x) => {
        const p = A.createStereoPanner()
        p.pan.value = x
        p.connect(g)
        return p
      },
      pl = C.anc
        ? [
            [lado(-0.8), 0],
            [lado(0.8), C.anc],
          ]
        : [[lado(C.pan), 0]]
    const h = (t, v, at) => {
      pl.forEach(([d, x], i) =>
        soplo(
          d,
          t + x,
          C.lo,
          C.hi,
          (q, t) => {
            q.setValueAtTime(0, t)
            for (let i = 0; i < C.m; i++) {
              q.setValueAtTime(v * (0.7 + (0.3 * i) / C.m), t + i * C.sep)
              q.setTargetAtTime(0, t + i * C.sep, C.sep * 0.4)
            }
            q.setValueAtTime(v * 0.9, t + C.m * C.sep)
            q.setTargetAtTime(0, t + C.m * C.sep, C.cola)
          },
          0.6,
          at + i * 0.4,
        ),
      )
      if (C.to) golpe(A, g, t, C.to, C.to * 1.25, 0.008, C.to > 1000 ? 0.012 : 0.05, v * C.tg)
    }
    cada((p, t) => {
      if (p % 8 === 4) h(t, 1, 0.3)
      else if (C.sombra && p === 16 + C.sombra) h(t, C.sg, 0.7)
    })
  } else if (parte === 'hihat') {
    const H = M.hat,
      g = bus(0),
      l = A.createBiquadFilter(),
      h = A.createBiquadFilter(),
      m = A.createGain()
    l.type = 'lowpass'
    l.frequency.value = H.lp
    l.connect(g)
    h.type = 'highpass'
    h.frequency.value = H.hp
    h.Q.value = 0.8
    m.gain.value = H.met * 0.22
    for (const k of H.mt) {
      const o = A.createOscillator()
      o.type = SQR
      o.frequency.value = Math.round(H.base * k * M.lt) / M.lt
      o.connect(m)
      o.start(0)
    }
    m.connect(h)
    const at = H.at || 0.001
    cada((p, t) => {
      const v = H.pat[p]
      if (!v) return
      const d = v === 1 ? H.d : Math.min(H.d, 0.016),
        e = A.createGain()
      e.gain.value = 0
      e.gain.setValueAtTime(0, t)
      e.gain.linearRampToValueAtTime(v, t + at)
      e.gain.setTargetAtTime(0, t + at, d)
      h.connect(e)
      e.connect(l)
      soplo(
        l,
        t,
        H.hp + 400,
        15000,
        (q, t) => {
          q.setValueAtTime(0, t)
          q.linearRampToValueAtTime(v * H.ru, t + at)
          q.setTargetAtTime(0, t + at, d * 0.8)
        },
        Math.min(1.4, d * 7 + 0.05),
        0.2,
      )
      if (H.ca) for (const k of [1, 1.48, 2.05]) golpe(A, l, t, H.ca * k, H.ca * k, 0.01, Math.min(d, 0.05), v * 0.07)
    })
  } else if (parte === 'shaker') {
    const H = M.sha,
      g = bus(0)
    let sal = g
    if (H.gr) {
      const m = A.createGain(),
        o = A.createOscillator(),
        k = A.createGain()
      m.gain.value = 0.5
      o.type = SQR
      o.frequency.value = Math.round(H.gr * M.lt) / M.lt
      k.gain.value = 0.45
      o.connect(k)
      k.connect(m.gain)
      o.start(0)
      m.connect(g)
      sal = m
    }
    cada((p, t) => {
      const v = H.pat[p],
        d = S * H.l,
        x = H.alt && p % 2 ? H.alt : 1
      if (!v) return
      soplo(
        sal,
        t,
        H.lo * x,
        H.hi * x,
        (q, t) => {
          q.setValueAtTime(0, t)
          q.linearRampToValueAtTime(v, t + d * H.at)
          q.linearRampToValueAtTime(0, t + d)
        },
        d + 0.01,
        nd[p],
      )
      if (H.ji && v > 0.6)
        for (const f of [5200, 6900, 8300, 9700])
          golpe(A, g, t + d * 0.1, f * (H.lo / 5500), f * (H.lo / 5500), 0.01, 0.03, H.ji * v * 0.12)
    })
  } else if (parte === 'perc') {
    const g = bus(M.perev, 0, 1.3),
      n = eco(g, { t: 3, f: 0.25, w: 0.16, lp: 2600 })
    M.per.forEach((V, k) =>
      cada((p, t) => {
        const v = V.pat[p] * V.g
        if (!v) return
        golpe(A, n, t, V.f * (V.su || 1), V.f * (V.de || 1.28), V.de ? 0.03 : 0.012, V.d, v * 0.6, V.pan, V.w)
        golpe(A, n, t, V.f * V.par, V.f * V.par * 1.1, 0.008, V.d * (V.pa > 0.5 ? 0.9 : 0.4), v * V.pa, V.pan, V.w)
        soplo(
          n,
          t,
          900,
          5000,
          (q, t) => {
            q.setValueAtTime(v * V.ru, t)
            q.setTargetAtTime(0, t, 0.004)
          },
          0.05,
          0.2 + k * 0.3,
        )
      }),
    )
  } else if (parte === 'bajo') {
    const X = M.bt,
      g0 = bus(0, M.bsc, X.dr),
      g = X.ens ? ensamble(g0, X.ens) : g0,
      baja = M.raiz > 38 ? -12 : 0
    veces(M.b, (n, t) => {
      let f = M.nota(M.acorde(n.p) + n.g, 0) + baja
      while (f < 29) f += 12
      while (f > 48) f -= 12
      f = hz(f)
      const d = S * n.l,
        v = 0.3 * n.v
      if (X.P) {
        voz(A, g, t, f, d, X.P, v, { ...X, sub: 0, v: n.v })
        subo(A, g0, t, f, t + d, v * X.sub * 1.5)
      } else {
        if (X.fm) fm(A, g, t, f, [X.fm[0], X.fm[1], X.fm[2], Math.min(X.fm[3], d * 2.4)], v)
        else if (X.mod) modos(A, g, t, f, X.mod, v * 0.8, 0, 0)
        else pulsa(A, g, t, f * 2, X.ks, v * 1.4)
        subo(A, g0, t, f, t + d, v * X.sub * 1.3)
      }
    })
  } else if (parte === 'pluck') {
    const g = bus(M.prev, 0.2, M.pt.dr > 1.4 ? M.pt.dr - 0.6 : 0),
      e = eco(g, M.eco),
      n = A.createBiquadFilter(),
      X = M.pt
    n.type = 'highpass'
    n.frequency.value = 150
    n.connect(X.ens ? ensamble(e, X.ens) : e)
    veces(M.p, (q, t) => {
      let mi = M.nota(M.acorde(q.p) + q.g, M.po)
      while (mi < 57) mi += 12
      const f = hz(mi)
      if (X.fm) fm(A, n, t, f, X.fm, 0.4 * q.v, q.pan)
      else if (X.mod) modos(A, n, t, f, X.mod, 0.3 * q.v, q.pan, X.golpe)
      else if (X.ks) pulsa(A, n, t, f, X.ks, 0.4 * q.v, q.pan)
      else voz(A, n, t, f, S * 0.7, X.P, 0.2 * q.v, { ...X, v: 0.7 + 0.3 * q.v, pan: q.pan })
    })
  } else if (parte === 'pad') {
    const D = M.d,
      g = bus(D.rev, D.sc),
      X = D.t,
      h = A.createBiquadFilter()
    h.type = 'highpass'
    h.frequency.value = 170
    let sal = X.ens ? ensamble(g, X.ens) : g
    if (X.form) {
      const z = A.createGain(),
        seco = A.createGain()
      seco.gain.value = 0.12
      z.connect(seco)
      seco.connect(sal)
      for (const [f, q] of X.form) {
        const b = A.createBiquadFilter(),
          k = A.createGain()
        b.type = 'bandpass'
        b.frequency.value = f
        b.Q.value = q
        k.gain.value = 1.6
        z.connect(b)
        b.connect(k)
        k.connect(sal)
      }
      h.connect(z)
    } else h.connect(sal)
    const L =
        M.ac.length > 1
          ? [
              { p: 0, l: M.giro, c: M.ac[0], v: D.v[0] },
              { p: M.giro, l: PAS - M.giro, c: M.ac[1], v: D.v[1] },
            ]
          : [{ p: 0, l: PAS, c: M.ac[0], v: D.v[0] }],
      te = X.alto ? 81 : 73
    veces(L, (n, t) =>
      n.v.forEach((x, k) => {
        let f = M.nota(n.c + x, 2) + (X.alto && k > 1 ? 12 : 0)
        while (f > te) f -= 12
        while (f < 51) f += 12
        const d = S * (n.l - 0.5),
          pan = (k - 1.5) * 0.45
        if (X.mod) modos(A, h, t, hz(f), X.mod, 0.12, pan, 0, 0.28, d)
        else voz(A, h, t, hz(f), d, X.P, 0.12, { ...X, bar: X.bar + D.bar * 0.5, pan })
        if (X.aire) {
          const s = A.createBufferSource(),
            b = A.createBiquadFilter(),
            e = A.createGain()
          s.buffer = N
          s.loop = true
          b.type = 'bandpass'
          b.frequency.value = hz(f) * 2
          b.Q.value = 28
          e.gain.value = 0
          e.gain.setValueAtTime(0, t)
          e.gain.linearRampToValueAtTime(X.aire, t + 0.5)
          e.gain.setTargetAtTime(0, t + d, 0.2)
          s.connect(b)
          b.connect(e)
          e.connect(h)
          s.start(t, 0.1 * k)
          s.stop(t + d + 1.5)
        }
      }),
    )
  }
  const R = await A.startRendering(),
    B = new AudioBuffer({ length: M.nf, numberOfChannels: 2, sampleRate: SR })
  for (let c = 0; c < 2; c++) B.copyToChannel(R.getChannelData(c).subarray(M.nf, M.nf * 2), c)
  return B
}
// que tan fuerte se oye (ITU-R BS.1770, el tramo de 400 ms mas fuerte) y el pico
function fuerza(b) {
  const n = b.length,
    q = (SR / 10) | 0,
    m = Math.ceil(n / q),
    E = new Float64Array(m)
  let pico = 0
  for (let c = 0; c < 2; c++) {
    const d = b.getChannelData(c)
    let a1 = 0,
      a2 = 0,
      x1 = 0,
      x2 = 0,
      y1 = 0,
      y2 = 0
    for (let i = -9000; i < n; i++) {
      const x = d[(i + n) % n],
        s = x - -1.69065929318241 * a1 - 0.73248077421585 * a2,
        u = 1.53512485958697 * s - 2.69169618940638 * a1 + 1.19839281085285 * a2
      a2 = a1
      a1 = s
      const y = u - 2 * x1 + x2 + 1.99004745483398 * y1 - 0.99007225036621 * y2
      x2 = x1
      x1 = u
      y2 = y1
      y1 = y
      if (i >= 0) {
        E[(i / q) | 0] += y * y
        if (Math.abs(x) > pico) pico = Math.abs(x)
      }
    }
  }
  let w = 0
  for (let i = 0; i < m; i++) w = Math.max(w, E[i] + E[(i + 1) % m] + E[(i + 2) % m] + E[(i + 3) % m])
  return [pico, -0.691 + 10 * Math.log10(w / (4 * q) + 1e-12)]
}
// volumen de cada parte en la mezcla: asi todas se oyen, sea cual sea el timbre que toco
const NIVEL = { kick: -18.5, clap: -23, hihat: -27, shaker: -28, perc: -22.5, bajo: -20.5, pluck: -23.5, pad: -25.5 }
const nivela = (b, L, tope) => {
  const [p, l] = fuerza(b)
  return Math.min(Math.pow(10, (L - l) / 20), tope / (p + 1e-6))
}
// --- cuanto cambia lo que se oye entre A y B, por bandas y en el tiempo. Si no se nota, la ronda no se juega asi
const VEN = 2048,
  HAN = Float64Array.from({ length: VEN }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / VEN)),
  BAN = (() => {
    const e = Array.from({ length: 25 }, (_, i) => ((40 * Math.pow(400, i / 24)) / SR) * VEN),
      b = new Int8Array(VEN / 2).fill(-1)
    for (let i = 1; i < VEN / 2; i++) for (let k = 0; k < 24; k++) if (i >= e[k] && i < e[k + 1]) b[i] = k
    return b
  })()
const GIRO = {}
function fft(re, im) {
  const n = re.length,
    G =
      GIRO[n] ||
      (GIRO[n] = [
        Float64Array.from({ length: n / 2 }, (_, k) => Math.cos((2 * Math.PI * k) / n)),
        Float64Array.from({ length: n / 2 }, (_, k) => -Math.sin((2 * Math.PI * k) / n)),
      ]),
    C = G[0],
    Z = G[1]
  for (let i = 1, j = 0; i < n; i++) {
    let b = n >> 1
    for (; j & b; b >>= 1) j ^= b
    j ^= b
    if (i < j) {
      let t = re[i]
      re[i] = re[j]
      re[j] = t
      t = im[i]
      im[i] = im[j]
      im[j] = t
    }
  }
  for (let l = 2; l <= n; l <<= 1) {
    const h = l >> 1,
      q = n / l
    for (let i = 0; i < n; i += l)
      for (let k = 0; k < h; k++) {
        const c = C[k * q],
          s = Z[k * q],
          u = i + k,
          v = u + h,
          x = re[v] * c - im[v] * s,
          y = re[v] * s + im[v] * c
        re[v] = re[u] - x
        im[v] = im[u] - y
        re[u] += x
        im[u] += y
      }
  }
}
function cambio(xa, xb) {
  const n = xa.length,
    A = [],
    B = [],
    re = new Float64Array(VEN),
    im = new Float64Array(VEN)
  let mx = -99
  for (let o = 0; o + VEN <= n; o += 1024) {
    for (let i = 0; i < VEN; i++) {
      re[i] = xa[o + i] * HAN[i]
      im[i] = xb[o + i] * HAN[i]
    }
    fft(re, im)
    const a = new Float64Array(24),
      b = new Float64Array(24)
    for (let i = 1; i < VEN / 2; i++) {
      const k = BAN[i]
      if (k < 0) continue
      const j = VEN - i,
        r1 = (re[i] + re[j]) / 2,
        i1 = (im[i] - im[j]) / 2,
        r2 = (im[i] + im[j]) / 2,
        i2 = (re[j] - re[i]) / 2
      a[k] += r1 * r1 + i1 * i1
      b[k] += r2 * r2 + i2 * i2
    }
    for (let k = 0; k < 24; k++) {
      a[k] = 10 * Math.log10(a[k] + 1e-7)
      b[k] = 10 * Math.log10(b[k] + 1e-7)
      mx = Math.max(mx, a[k], b[k])
    }
    A.push(a)
    B.push(b)
  }
  let s = 0
  const pi = mx - 55
  A.forEach((a, i) => {
    for (let k = 0; k < 24; k++) {
      const d = Math.max(a[k], pi) - Math.max(B[i][k], pi)
      s += d * d
    }
  })
  return Math.sqrt(s / A.length / 24)
}
// que parte de la energia cae en la zona del elemento
function enZona(p, b) {
  const x = suma([[b, 1]]),
    re = new Float64Array(8192),
    im = new Float64Array(8192),
    [lo, hi] = ZONA[p],
    q = SR / 8192
  let a = 0,
    t = 0
  for (let o = 0; o + 8192 <= x.length; o += 6144) {
    for (let i = 0; i < 8192; i++) {
      re[i] = x[o + i] * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / 8192))
      im[i] = 0
    }
    fft(re, im)
    for (let i = 1; i < 4096; i++) {
      const e = re[i] * re[i] + im[i] * im[i],
        f = i * q
      t += e
      if (f >= lo && f <= hi) a += e
    }
  }
  return a / (t + 1e-12)
}
const suma = (L) => {
  const x = new Float32Array(L[0][0].length)
  for (const [b, g] of L)
    for (let c = 0; c < 2; c++) {
      const d = b.getChannelData(c)
      for (let i = 0; i < x.length; i++) x[i] += d[i] * g * 0.5
    }
  return x
}
// --- la ronda de perillas: sonidos de base y hasta donde va la perilla que cambia
const BASE = {
  pluck: [
    { o: { o: [SAW, SAW] }, P: { cut: 26, res: 24, amt: 60, fa: 0, fd: 40, va: 0, vr: 34, det: 26, la: 0 } },
    { o: { o: [SQR, SAW] }, P: { cut: 24, res: 20, amt: 54, fa: 0, fd: 46, va: 0, vr: 40, det: 22, la: 0 } },
    { o: { o: [SQR, SQR] }, P: { cut: 22, res: 28, amt: 62, fa: 0, fd: 36, va: 0, vr: 30, det: 18, la: 0 } },
    { o: { o: [SAW, TRI] }, P: { cut: 30, res: 22, amt: 56, fa: 0, fd: 44, va: 0, vr: 36, det: 28, la: 0 } },
    { o: { o: ['P25', 'P25'] }, P: { cut: 26, res: 22, amt: 56, fa: 0, fd: 40, va: 0, vr: 34, det: 20, la: 0 } },
    { o: { o: ['P12', SAW] }, P: { cut: 28, res: 20, amt: 54, fa: 0, fd: 38, va: 0, vr: 32, det: 22, la: 0 } },
    { o: { o: [SAW, SAW], k: 1 }, P: { cut: 32, res: 24, amt: 58, fa: 0, fd: 42, va: 0, vr: 36, det: 26, la: 0 } },
    { o: { o: ['HUE', SQR] }, P: { cut: 28, res: 22, amt: 56, fa: 0, fd: 42, va: 0, vr: 34, det: 22, la: 0 } },
  ],
  bajo: [
    { o: { o: [SAW, SAW], sub: 1.6 }, P: { cut: 22, res: 24, amt: 52, fa: 0, fd: 40, va: 0, vr: 22, det: 20, la: 0 } },
    { o: { o: [SAW, SQR], sub: 1.6 }, P: { cut: 20, res: 28, amt: 54, fa: 0, fd: 36, va: 0, vr: 20, det: 16, la: 0 } },
    { o: { o: [SQR, SQR], sub: 1.6 }, P: { cut: 24, res: 22, amt: 48, fa: 0, fd: 44, va: 0, vr: 24, det: 18, la: 0 } },
    { o: { o: ['P25', SAW], sub: 1.6 }, P: { cut: 22, res: 24, amt: 52, fa: 0, fd: 38, va: 0, vr: 22, det: 18, la: 0 } },
    { o: { o: [SAW, SAW], k: 1, sub: 1.6 }, P: { cut: 28, res: 26, amt: 54, fa: 0, fd: 40, va: 0, vr: 22, det: 20, la: 0 } },
    { o: { o: ['P12', SQR], sub: 1.6 }, P: { cut: 24, res: 22, amt: 50, fa: 0, fd: 36, va: 0, vr: 20, det: 16, la: 0 } },
  ],
  pad: [
    { o: { o: [SAW, SAW] }, P: { cut: 34, res: 20, amt: 40, fa: 30, fd: 60, va: 30, vr: 40, det: 30, la: 0 } },
    { o: { o: [SQR, SAW] }, P: { cut: 32, res: 22, amt: 42, fa: 28, fd: 56, va: 28, vr: 38, det: 26, la: 0 } },
    { o: { o: [SQR, SQR] }, P: { cut: 34, res: 18, amt: 40, fa: 30, fd: 60, va: 30, vr: 42, det: 24, la: 0 } },
    { o: { o: ['P25', SAW] }, P: { cut: 34, res: 20, amt: 40, fa: 28, fd: 58, va: 28, vr: 40, det: 26, la: 0 } },
    { o: { o: [SAW, SAW], k: 1 }, P: { cut: 40, res: 20, amt: 42, fa: 30, fd: 60, va: 28, vr: 40, det: 28, la: 0 } },
  ],
}
const PUNTAS = { cut: [14, 50], det: [0, 96], va: [0, 60], vr: [2, 94], res: [2, 94], fd: [10, 88], fa: [0, 64], la: [0, 76] }
// el resto de las perillas se corre bastante, y la que cambia no va siempre de punta a punta
const CORRE = { cut: 9, res: 14, amt: 12, fa: 14, fd: 16, va: 12, vr: 16, det: 16 }
const parche = (son, r) => {
  const B = BASE[son][(r() * BASE[son].length) | 0],
    P = {}
  for (const k in B.P) P[k] = B.P[k] ? Math.max(2, B.P[k] + Math.round((r() * 2 - 1) * CORRE[k])) : 0
  return { o: B.o, P }
}
const puntas = (k, r) => {
  const [a, b] = PUNTAS[k],
    l = b - a
  const c = k === 'res' || k === 'det' ? 0.1 : 0.22
  return [Math.round(a + r() * l * c), Math.round(b - r() * l * c)]
}

export { SR, PAS, PARTES, TIPOS, NIVEL, ZONA, PUNTAS, BASE, tema, arma, parche, puntas, fuerza, nivela, cambio, enZona, suma }
