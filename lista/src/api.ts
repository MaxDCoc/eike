import type { Foto, Operacion, Resultado, SinJornada } from './tipos'

export class ErrorDeApi extends Error {
  constructor(
    readonly status: number,
    readonly codigo: string,
    mensaje: string,
  ) {
    super(mensaje)
  }
}

export interface Api {
  foto(agendaId: number, equipo: string, fecha?: string): Promise<Foto | SinJornada>
  aplicar(jornadaId: number, equipo: string, ops: Operacion[]): Promise<{ resultados: Resultado[]; foto: Foto }>
  tomar(jornadaId: number, equipo: string, forzar: boolean): Promise<{ foto: Foto }>
  responder(jornadaId: number, equipo: string, respuesta: string): Promise<{ foto: Foto }>
  cupos(jornadaId: number, equipo: string, app: number): Promise<{ foto: Foto }>
}

const PACIENCIA = 15_000

const token = () => document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] ?? ''

async function pedir<T>(ruta: string, opciones: RequestInit = {}): Promise<T> {
  const corte = new AbortController()
  const reloj = setTimeout(() => corte.abort(), PACIENCIA)
  try {
    const r = await fetch(ruta, { credentials: 'same-origin', redirect: 'manual', ...opciones, signal: corte.signal })
    const esJson = r.headers.get('Content-Type')?.includes('application/json')
    const cuerpo = esJson ? await r.json() : null
    if (!r.ok || !esJson) {
      // Un wifi con portal de ingreso contesta cualquier cosa: para la lista es como no tener internet.
      if (r.ok || r.type === 'opaqueredirect') throw new TypeError('respuesta ajena')
      throw new ErrorDeApi(r.status, cuerpo?.codigo ?? '', cuerpo?.mensaje ?? 'No se pudo. Probá de nuevo.')
    }
    return cuerpo as T
  } finally {
    clearTimeout(reloj)
  }
}

const enviar = <T>(ruta: string, cuerpo: unknown) =>
  pedir<T>(ruta, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token() },
    body: JSON.stringify(cuerpo),
  })

export const api: Api = {
  foto: (agendaId, equipo, fecha) => {
    const q = new URLSearchParams({ equipo, ...(fecha ? { fecha } : {}) })
    return pedir(`/agenda/${agendaId}/lista/foto?${q}`, { headers: { 'X-Actualizar': '1' } })
  },
  aplicar: (jornadaId, equipo, operaciones) =>
    enviar(`/jornada/${jornadaId}/lista/aplicar`, { equipo, operaciones }),
  tomar: (jornadaId, equipo, forzar) => enviar(`/jornada/${jornadaId}/lista/tomar`, { equipo, forzar }),
  responder: (jornadaId, equipo, respuesta) => enviar(`/jornada/${jornadaId}/respuesta`, { equipo, respuesta }),
  cupos: (jornadaId, equipo, app) => enviar(`/jornada/${jornadaId}/lista/cupos`, { equipo, app }),
}
