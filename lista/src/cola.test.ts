import { describe, expect, it } from 'vitest'
import { anotar, aplicarLocal, cancelar, pasarSiguiente, volver } from './cola'
import type { Foto, Operacion, TurnoFoto } from './tipos'

let n = 0
const sello = () => ({ id: `op-${++n}`, hecha_en: '2027-01-12T17:00:00-03:00' })

function turno(numero: number, nombre: string, origen: TurnoFoto['origen'] = 'fila'): TurnoFoto {
  return { id: String(numero), clave: `c-${numero}`, numero, nombre, origen, estado: 'espera' }
}

function foto(cambios: Partial<Foto> = {}): Foto {
  return {
    jornada_id: 1, agenda_id: 1, medico: 'Dr. Raúl Benítez', ahora: '2027-01-12T17:00:00-03:00',
    fecha: '2027-01-12', dias: [], hora_anotan: '16:00', hora_inicio: '17:00', habilitada: true,
    estado: 'confirmado', numero_actual: 0, llego_en: null, lleva: 'este', codigo_mostrador: '1234',
    turnos: [turno(1, 'Uno'), turno(2, 'Dos'), turno(3, 'App', 'app'), turno(6, 'App 2', 'app')],
    libres_fila: [4, 5, 7, 8], ...cambios,
  }
}

function anotarVarios(base: Foto, nombres: string[]): Operacion[] {
  const ops: Operacion[] = []
  for (const nombre of nombres) {
    const r = anotar(aplicarLocal(base, ops), nombre, sello())
    if (typeof r === 'string') throw new Error(r)
    ops.push(r)
  }
  return ops
}

const numeros = (f: Foto) => f.turnos.map((t) => t.numero)

describe('anotar', () => {
  it('da los lugares libres de la fila en orden', () => {
    const base = foto()
    const ops = anotarVarios(base, ['Ana', 'Beto', 'Ciro'])
    expect(ops.map((o) => o.tipo === 'anotar' && o.numero)).toEqual([4, 5, 7])
    const f = aplicarLocal(base, ops)
    expect(numeros(f)).toEqual([1, 2, 3, 4, 5, 6, 7])
    expect(f.turnos.find((t) => t.numero === 4)).toMatchObject({ nombre: 'Ana', sinEnviar: true, estado: 'espera' })
    expect(f.libres_fila).toEqual([8])
  })
  it('no da un número que ya pasó', () => {
    expect(anotar(foto({ numero_actual: 6 }), 'Ana', sello())).toMatchObject({ numero: 7 })
  })
  it('limpia el nombre y no acepta uno vacío', () => {
    expect(anotar(foto(), '  Ñandú   Pérez ', sello())).toMatchObject({ nombre: 'Ñandú Pérez' })
    expect(anotar(foto(), '   ', sello())).toBe('sin_nombre')
  })
  it('avisa cuando no queda lugar', () => {
    expect(anotar(foto({ libres_fila: [] }), 'Ana', sello())).toBe('sin_lugar')
  })
  it('sin lugares, solo si ella lo confirma suma a alguien al final', () => {
    const llena = foto({ libres_fila: [], ultimo: 12 })
    const ana = anotar(llena, 'Ana', sello(), true)
    expect(ana).toMatchObject({ numero: 13 })
    const conAna = aplicarLocal(llena, [ana as Operacion])
    expect(anotar(conAna, 'Beto', sello())).toBe('sin_lugar')
    expect(anotar(conAna, 'Beto', sello(), true)).toMatchObject({ numero: 14 })
  })
  it('una lista guardada por la versión anterior no trae el último número', () => {
    expect(anotar(foto({ libres_fila: [] }), 'Ana', sello(), true)).toMatchObject({ numero: 7 })
  })
  it('si hay lugar, confirmar no cambia nada', () => {
    expect(anotar(foto({ ultimo: 12 }), 'Ana', sello(), true)).toMatchObject({ numero: 4 })
  })
})

describe('siguiente y volver', () => {
  it('siguiente saltea cancelados y volver los respeta', () => {
    const base = foto()
    const ops: Operacion[] = [cancelar(base.turnos[1]!, sello())]
    const pasar = () => {
      const op = pasarSiguiente(aplicarLocal(base, ops), sello())
      if (op) ops.push(op)
      return op
    }
    expect(pasar()).toMatchObject({ numero: 1 })
    expect(pasar()).toMatchObject({ numero: 3 })
    expect(volver(aplicarLocal(base, ops), sello())).toMatchObject({ numero: 1 })
  })
  it('marca quién pasó, quién está adentro y quién espera', () => {
    const f = aplicarLocal(foto(), [{ ...sello(), tipo: 'pasar_a', numero: 2 }])
    expect(f.turnos.map((t) => t.estado)).toEqual(['paso', 'adentro', 'espera', 'espera'])
  })
  it('volver desde el primero deja a todos esperando', () => {
    expect(volver(foto({ numero_actual: 1 }), sello())).toMatchObject({ numero: 0 })
    expect(volver(foto(), sello())).toBeNull()
  })
  it('sin nadie más no hay siguiente', () => {
    expect(pasarSiguiente(foto({ numero_actual: 6 }), sello())).toBeNull()
  })
})

describe('cancelar', () => {
  it('cancelar algo aún no enviado libera su número', () => {
    const base = foto()
    const ops = anotarVarios(base, ['Ana'])
    const ana = aplicarLocal(base, ops).turnos.find((t) => t.nombre === 'Ana')!
    ops.push(cancelar(ana, sello()))
    expect(anotar(aplicarLocal(base, ops), 'Beto', sello())).toMatchObject({ numero: 4 })
  })
})

it('si el servidor ya tiene lo pendiente, no lo muestra dos veces', () => {
  const [op] = anotarVarios(foto(), ['Ana'])
  const conAna = foto({ turnos: [{ ...turno(4, 'Ana'), clave: op!.id }], libres_fila: [5] })
  expect(aplicarLocal(conAna, [op!]).turnos).toHaveLength(1)
})

it('no modifica la foto que recibe', () => {
  const base = foto()
  const copia = structuredClone(base)
  aplicarLocal(base, [...anotarVarios(base, ['Ana']), { ...sello(), tipo: 'pasar_a', numero: 3 }, cancelar(base.turnos[0]!, sello())])
  expect(base).toEqual(copia)
})
