import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Almacen } from './almacen'
import type { Api } from './api'
import { ErrorDeApi } from './api'
import { Lista } from './sincronizar'
import type { Foto, Operacion, Resultado } from './tipos'

/** Un servidor de mentira que guarda de verdad: sirve para cortar justo entre guardar y responder. */
class Servidor {
  foto: Foto = {
    jornada_id: 1, agenda_id: 1, medico: 'Dr. Raúl Benítez', ahora: new Date().toISOString(),
    fecha: '2027-01-12', dias: [], hora_anotan: '16:00', hora_inicio: '17:00', habilitada: true,
    estado: 'confirmado', numero_actual: 0, llego_en: null, lleva: 'este', codigo_mostrador: '1234',
    turnos: [], libres_fila: [1, 2, 4, 5, 7, 8],
  }
  recibidas: string[] = []
  falla: null | 'sin_red' | 'corta_al_responder' | number = null
  forzados: boolean[] = []
  resultado: (op: Operacion) => Partial<Resultado> = () => ({})

  private revisar(etapa: 'antes' | 'despues') {
    if (this.falla === 'sin_red' && etapa === 'antes') throw new TypeError('Failed to fetch')
    if (this.falla === 'corta_al_responder' && etapa === 'despues') throw new TypeError('Failed to fetch')
    if (typeof this.falla === 'number' && etapa === 'antes') throw new ErrorDeApi(this.falla, 'x', 'x')
  }
  api: Api = {
    foto: async () => {
      this.revisar('antes')
      return structuredClone(this.foto)
    },
    aplicar: async (_jornada, _equipo, ops) => {
      this.revisar('antes')
      const resultados: Resultado[] = ops.map((op) => {
        const r = { id: op.id, estado: 'ok', ...this.resultado(op) } as Resultado
        if (op.tipo === 'anotar' && !this.foto.turnos.some((t) => t.clave === op.id)) {
          const numero = r.numero ?? op.numero
          this.foto.turnos.push({ id: `s${numero}`, clave: op.id, numero, nombre: op.nombre, origen: 'fila', estado: 'espera' })
          this.foto.libres_fila = this.foto.libres_fila.filter((x) => x !== numero)
        }
        return r
      })
      this.recibidas.push(...ops.map((o) => o.id))
      this.revisar('despues')
      return { resultados, foto: structuredClone(this.foto) }
    },
    tomar: async (_j, _e, forzar) => {
      this.revisar('antes')
      this.forzados.push(forzar)
      this.foto.lleva = 'este'
      return { foto: structuredClone(this.foto) }
    },
    responder: async () => ({ foto: structuredClone(this.foto) }),
  }
}

let servidor: Servidor
let almacen: Almacen
let base = 0

async function abrir(hoy = '2027-01-12') {
  servidor.foto.ahora = `${hoy}T17:00:00-03:00`
  const lista = new Lista(1, servidor.api, almacen)
  await lista.cargar()
  return lista
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'], now: new Date('2027-01-12T17:00:00-03:00') })
  servidor = new Servidor()
  almacen = new Almacen(`prueba-${++base}`)
})

const nombres = (l: Lista) => l.estado.vista?.turnos.map((t) => `${t.numero} ${t.nombre}`)

describe('sin internet', () => {
  it('anota, sobrevive a cerrar la página y se envía al volver', async () => {
    let lista = await abrir()
    await lista.sincronizar()
    servidor.falla = 'sin_red'
    await Promise.all(['Ana', 'Beto', 'Ciro'].map((x) => lista.anotar(x)))
    await lista.siguiente()
    await lista.sincronizar()
    expect(lista.estado).toMatchObject({ conexion: 'sin_internet', sinEnviar: 3 })
    lista.cerrar()

    lista = await abrir()
    expect(nombres(lista)).toEqual(['1 Ana', '2 Beto', '4 Ciro'])
    expect(lista.estado.vista?.numero_actual).toBe(1)
    servidor.falla = null
    await lista.sincronizar()
    expect(lista.estado).toMatchObject({ conexion: 'bien', sinEnviar: 0 })
    expect(servidor.foto.turnos.map((t) => t.nombre)).toEqual(['Ana', 'Beto', 'Ciro'])
    expect(servidor.recibidas).toHaveLength(4)
  })

  it('si se corta después de guardar, reenvía los mismos ids', async () => {
    const lista = await abrir()
    await lista.sincronizar()
    servidor.falla = 'corta_al_responder'
    await lista.anotar('Ana')
    await lista.sincronizar()
    servidor.falla = null
    await lista.sincronizar()
    expect(new Set(servidor.recibidas).size).toBe(1)
    expect(servidor.recibidas.length).toBeGreaterThan(1)
    expect(nombres(lista)).toEqual(['1 Ana'])
  })

  it('una foto nueva con pendientes no pierde ninguno', async () => {
    const lista = await abrir()
    await lista.sincronizar()
    servidor.falla = 'sin_red'
    await lista.anotar('Ana')
    servidor.falla = null
    servidor.foto.turnos.push({ id: 's3', clave: 'app', numero: 3, nombre: 'Por app', origen: 'app', estado: 'espera' })
    await lista.sincronizar()
    expect(nombres(lista)).toEqual(['1 Ana', '3 Por app'])
  })

  it('lo anotado mientras se está enviando no se pierde', async () => {
    const lista = await abrir()
    await lista.sincronizar()
    await lista.anotar('Ana')
    const envio = lista.sincronizar()
    await lista.anotar('Beto')
    await envio
    await lista.sincronizar()
    expect(nombres(lista)).toEqual(['1 Ana', '2 Beto'])
    expect(servidor.foto.turnos).toHaveLength(2)
  })
})

describe('errores del servidor', () => {
  it('un 401 conserva todo', async () => {
    const lista = await abrir()
    await lista.sincronizar()
    servidor.falla = 401
    await lista.anotar('Ana')
    await lista.sincronizar()
    expect(lista.estado).toMatchObject({ conexion: 'sesion_vencida', sinEnviar: 1 })
    expect(await almacen.pendientes(1)).toHaveLength(1)
  })

  it('un 500 reintenta a los 5, 10, 20 y luego cada 30 segundos', async () => {
    const lista = await abrir()
    servidor.falla = 500
    const esperas: number[] = []
    for (let i = 0; i < 6; i++) {
      await lista.sincronizar()
      esperas.push(lista.proximaEspera / 1000)
    }
    expect(esperas).toEqual([5, 10, 20, 30, 30, 30])
    servidor.falla = null
    await lista.sincronizar()
    expect(lista.proximaEspera).toBe(5000)
  })
})

describe('lo que la secretaria tiene que avisar', () => {
  it('guarda el cambio de número hasta que toca Listo', async () => {
    let lista = await abrir()
    await lista.sincronizar()
    servidor.resultado = () => ({ estado: 'cambio_numero', numero: 8 })
    await lista.anotar('Juan M.')
    await lista.sincronizar()
    lista.cerrar()
    lista = await abrir()
    expect(lista.estado.avisos).toMatchObject([{ tipo: 'cambio_numero', nombre: 'Juan M.', antes: 1, ahora: 8 }])
    await lista.descartarAviso(lista.estado.avisos[0]!.id)
    expect(lista.estado.avisos).toEqual([])
  })

  it('no avisa por algo que ella misma canceló en el mismo envío', async () => {
    const lista = await abrir()
    await lista.sincronizar()
    servidor.falla = 'sin_red'
    await lista.anotar('Ana')
    await lista.cancelar(lista.estado.vista!.turnos[0]!)
    servidor.falla = null
    servidor.resultado = (op) => (op.tipo === 'anotar' ? { estado: 'dia_cancelado', numero: 1 } : {})
    await lista.sincronizar()
    expect(lista.estado.avisos).toEqual([])
  })
})

describe('fin del día', () => {
  it('al día siguiente no quedan nombres si ya se enviaron', async () => {
    const ayer = await abrir()
    await ayer.sincronizar()
    await ayer.anotar('Ana')
    await ayer.sincronizar()
    ayer.cerrar()
    vi.setSystemTime(new Date('2027-01-13T09:00:00-03:00'))
    servidor.falla = 'sin_red'
    const hoy = await abrir('2027-01-13')
    expect(hoy.estado.vista).toBeNull()
    expect(JSON.stringify(await almacen.todo())).not.toContain('Ana')
  })

  it('lo de ayer sin enviar se conserva y se envía a su día', async () => {
    const ayer = await abrir()
    await ayer.sincronizar()
    servidor.falla = 'sin_red'
    await ayer.anotar('Ana')
    ayer.cerrar()
    vi.setSystemTime(new Date('2027-01-13T09:00:00-03:00'))
    const hoy = await abrir('2027-01-13')
    expect(hoy.estado.sinEnviar).toBe(1)
    servidor.falla = null
    await hoy.sincronizar()
    expect(servidor.foto.turnos.map((t) => t.nombre)).toEqual(['Ana'])
    expect(hoy.estado.sinEnviar).toBe(0)
  })
})

describe('salir', () => {
  it('no deja salir con anotados sin enviar', async () => {
    const lista = await abrir()
    await lista.sincronizar()
    servidor.falla = 'sin_red'
    await lista.anotar('Ana')
    expect(await lista.olvidarTodo()).toBe(false)
    servidor.falla = null
    await lista.sincronizar()
    expect(await lista.olvidarTodo()).toBe(true)
    expect(JSON.stringify(await almacen.todo())).not.toContain('Ana')
  })
})

describe('otro equipo', () => {
  it('toma la lista sola si nadie la lleva, y si no espera a que ella lo pida', async () => {
    servidor.foto.lleva = 'nadie'
    let lista = await abrir()
    await lista.sincronizar()
    expect(servidor.forzados).toEqual([false])
    lista.cerrar()
    servidor.foto.lleva = 'otro'
    lista = await abrir()
    await lista.sincronizar()
    expect(servidor.forzados).toEqual([false])
    await lista.seguirAca()
    expect(servidor.forzados).toEqual([false, true])
    expect(lista.estado.vista?.lleva).toBe('este')
  })
})

it('usa la hora del servidor aunque el reloj del equipo esté mal', async () => {
  vi.setSystemTime(new Date('2020-01-01T00:00:00Z'))
  const lista = await abrir()
  await lista.sincronizar()
  servidor.falla = 'sin_red'
  await lista.anotar('Ana')
  const [p] = await almacen.pendientes(1)
  expect(p!.op.hecha_en.slice(0, 10)).toBe('2027-01-12')
})
