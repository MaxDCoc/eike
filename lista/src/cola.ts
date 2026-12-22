import type { Foto, Operacion, TurnoFoto } from './tipos'

export interface Sello {
  id: string
  hecha_en: string
}

type Anotar = Extract<Operacion, { tipo: 'anotar' }>
type PasarA = Extract<Operacion, { tipo: 'pasar_a' }>
type Cancelar = Extract<Operacion, { tipo: 'cancelar' }>

const conEstado = (turnos: TurnoFoto[], actual: number): TurnoFoto[] =>
  turnos
    .map((t): TurnoFoto => ({
      ...t,
      estado: t.numero < actual ? 'paso' : t.numero === actual ? 'adentro' : 'espera',
    }))
    .sort((a, b) => a.numero - b.numero)

/** Lo que se ve: la última foto del servidor más todo lo que todavía no se envió. */
export function aplicarLocal(foto: Foto, operaciones: readonly Operacion[]): Foto {
  let turnos = foto.turnos
  let libres = foto.libres_fila
  let actual = foto.numero_actual
  for (const op of operaciones) {
    if (op.tipo === 'anotar') {
      if (turnos.some((t) => t.clave === op.id)) continue
      turnos = [
        ...turnos,
        { id: op.id, clave: op.id, numero: op.numero, nombre: op.nombre, origen: 'fila', estado: 'espera', sinEnviar: true },
      ]
      libres = libres.filter((n) => n !== op.numero)
    } else if (op.tipo === 'pasar_a') {
      actual = op.numero
    } else {
      const turno = turnos.find((t) => t.clave === op.turno_id)
      if (!turno) continue
      turnos = turnos.filter((t) => t !== turno)
      if (!libres.includes(turno.numero)) libres = [...libres, turno.numero].sort((a, b) => a - b)
    }
  }
  return { ...foto, numero_actual: actual, turnos: conEstado(turnos, actual), libres_fila: libres }
}

/** El número que le toca al próximo que se anote. */
export const proximoLibre = (foto: Foto): number | undefined =>
  foto.libres_fila.find((n) => n > foto.numero_actual)

/** El que le toca a quien se suma cuando ya no quedan: uno más, al final. */
export const numeroAlFinal = (foto: Foto): number =>
  Math.max(foto.ultimo ?? 0, foto.numero_actual, ...foto.libres_fila, ...foto.turnos.map((t) => t.numero)) + 1

/** Con `sumar`, si no quedan números agrega uno. Solo después de que la secretaria lo confirme. */
export function anotar(foto: Foto, nombre: string, sello: Sello, sumar = false): Anotar | 'sin_nombre' | 'sin_lugar' {
  const limpio = nombre.trim().replace(/\s+/g, ' ').slice(0, 80)
  if (!limpio) return 'sin_nombre'
  const numero = proximoLibre(foto) ?? (sumar ? numeroAlFinal(foto) : undefined)
  if (numero === undefined) return 'sin_lugar'
  return { ...sello, tipo: 'anotar', numero, nombre: limpio }
}

export const quienSigue = (foto: Foto): TurnoFoto | undefined =>
  foto.turnos.find((t) => t.numero > foto.numero_actual)

export function pasarSiguiente(foto: Foto, sello: Sello): PasarA | null {
  const turno = quienSigue(foto)
  return turno ? { ...sello, tipo: 'pasar_a', numero: turno.numero } : null
}

export function volver(foto: Foto, sello: Sello): PasarA | null {
  if (foto.numero_actual === 0) return null
  const previo = foto.turnos.filter((t) => t.numero < foto.numero_actual).at(-1)
  return { ...sello, tipo: 'pasar_a', numero: previo?.numero ?? 0 }
}

export const cancelar = (turno: TurnoFoto, sello: Sello): Cancelar => ({
  ...sello,
  tipo: 'cancelar',
  turno_id: turno.clave,
})
