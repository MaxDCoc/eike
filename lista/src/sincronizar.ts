import { type Almacen, type Guardado, uuid } from './almacen'
import { type Api, ErrorDeApi } from './api'
import * as cola from './cola'
import type { Aviso, Foto, Operacion, Resultado, SinJornada, TurnoFoto } from './tipos'

export type Conexion = 'bien' | 'sin_internet' | 'sesion_vencida' | 'falla'

export interface Estado {
  cargada: boolean
  /** Ya se habló con el servidor al menos una vez desde que se abrió la página. */
  consultada: boolean
  conexion: Conexion
  vista: Foto | null
  sinJornada: SinJornada | null
  /** Personas anotadas que el servidor todavía no tiene. */
  sinEnviar: number
  hayPendientes: boolean
  avisos: Aviso[]
  /** El navegador no deja guardar: si se cierra la página se pierde lo no enviado. */
  sinGuardar: boolean
}

const CADA = 5_000
const REINTENTOS = [5_000, 10_000, 20_000, 30_000]
const POR_ENVIO = 100
const dia = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/Cordoba' })

/**
 * La lista de hoy en este equipo.
 *
 * Cada acción se guarda primero, se muestra enseguida y se envía después. Con internet y sin internet
 * es el mismo camino, así el corte no estrena código.
 */
export class Lista {
  estado: Estado = {
    cargada: false, consultada: false, conexion: 'bien', vista: null, sinJornada: null,
    sinEnviar: 0, hayPendientes: false, avisos: [], sinGuardar: false,
  }
  proximaEspera = CADA

  private base: Foto | null = null
  private sinJornada: SinJornada | null = null
  private pendientes: Guardado[] = []
  private avisos: Aviso[] = []
  private equipo = ''
  private desfase = 0
  private orden = 0
  private fallas = 0
  private enCurso: Promise<void> | null = null
  private otraVez = false
  private corriendo = false
  private reloj: ReturnType<typeof setTimeout> | undefined
  private oyentes = new Set<() => void>()

  constructor(
    private agendaId: number,
    private api: Api,
    private almacen: Almacen,
  ) {}

  suscribir = (oyente: () => void) => {
    this.oyentes.add(oyente)
    return () => void this.oyentes.delete(oyente)
  }
  leer = () => this.estado

  /** La lista es de un solo día. Si quedó abierta desde ayer, se va: anotar ahí sería en el día equivocado. */
  private soltarSiEsDeAyer(): void {
    const mostrada = this.base ?? this.sinJornada
    if (!mostrada || mostrada.fecha === this.hoy()) return
    this.base = this.sinJornada = null
    this.mostrar()
    void this.almacen.guardarFoto(this.agendaId, null).catch(() => {})
  }

  private mostrar(cambios: Partial<Estado> = {}) {
    const deHoy = this.pendientes.filter((p) => p.jornada_id === this.base?.jornada_id)
    this.estado = {
      ...this.estado,
      vista: this.base && cola.aplicarLocal(this.base, deHoy.map((p) => p.op)),
      sinJornada: this.sinJornada,
      sinEnviar: this.pendientes.filter((p) => p.op.tipo === 'anotar').length,
      hayPendientes: this.pendientes.length > 0,
      avisos: this.avisos,
      ...cambios,
    }
    for (const oyente of this.oyentes) oyente()
  }

  // El reloj del equipo puede estar mal: se usa el del servidor, que se conoce por la última respuesta.
  private ahora = () => new Date(Date.now() + this.desfase)
  private hoy = () => dia.format(this.ahora())
  private sello = (): cola.Sello => ({ id: uuid(), hecha_en: this.ahora().toISOString() })

  async cargar(): Promise<void> {
    try {
      this.equipo = await this.almacen.equipo()
      this.desfase = await this.almacen.desfase()
      this.pendientes = await this.almacen.pendientes(this.agendaId)
      this.orden = this.pendientes.at(-1)?.orden ?? 0
      const foto = await this.almacen.foto(this.agendaId)
      if (foto?.fecha === this.hoy()) this.base = foto
      else if (foto) await this.almacen.guardarFoto(this.agendaId, null)
      await this.limpiarAvisosViejos()
    } catch {
      this.equipo ||= uuid()
      this.mostrar({ sinGuardar: true })
    }
    this.mostrar({ cargada: true })
  }

  private async limpiarAvisosViejos() {
    const todos = await this.almacen.avisos(this.agendaId)
    this.avisos = todos.filter((a) => a.fecha === this.hoy())
    const viejos = todos.filter((a) => a.fecha !== this.hoy())
    if (viejos.length) await this.almacen.quitarAvisos(viejos.map((a) => a.id))
  }

  empezar(): void {
    this.corriendo = true
    void this.sincronizar()
  }

  cerrar(): void {
    this.corriendo = false
    clearTimeout(this.reloj)
  }

  // --- Lo que hace la secretaria ---

  async anotar(nombre: string, sumar = false): Promise<{ numero: number; nombre: string } | 'sin_nombre' | 'sin_lugar'> {
    this.soltarSiEsDeAyer()
    if (!this.estado.vista) return 'sin_lugar'
    const op = cola.anotar(this.estado.vista, nombre, this.sello(), sumar)
    if (typeof op === 'string') return op
    await this.registrar(op)
    return op
  }

  async siguiente(): Promise<void> {
    this.soltarSiEsDeAyer()
    const op = this.estado.vista && cola.pasarSiguiente(this.estado.vista, this.sello())
    if (op) await this.registrar(op)
  }

  async volver(): Promise<void> {
    this.soltarSiEsDeAyer()
    const op = this.estado.vista && cola.volver(this.estado.vista, this.sello())
    if (op) await this.registrar(op)
  }

  async cancelar(turno: TurnoFoto): Promise<void> {
    this.soltarSiEsDeAyer()
    await this.registrar(cola.cancelar(turno, this.sello()))
  }

  private async registrar(op: Operacion): Promise<void> {
    const base = this.base
    if (!base) return
    this.orden = Math.max(this.orden + 1, Date.now())
    const p: Guardado = { orden: this.orden, agenda_id: this.agendaId, jornada_id: base.jornada_id, fecha: base.fecha, op }
    this.pendientes = [...this.pendientes, p]
    this.mostrar()
    try {
      await this.almacen.agregar(p)
    } catch {
      this.mostrar({ sinGuardar: true })
    }
    if (this.estado.conexion === 'bien') void this.sincronizar()
  }

  async descartarAviso(id: string): Promise<void> {
    this.avisos = this.avisos.filter((a) => a.id !== id)
    this.mostrar()
    await this.almacen.quitarAvisos([id]).catch(() => {})
  }

  async seguirAca(): Promise<void> {
    if (this.base) await this.recibir((await this.api.tomar(this.base.jornada_id, this.equipo, true)).foto)
  }

  async responder(respuesta: 'atiende' | 'no_atiende' | 'no_se'): Promise<void> {
    if (this.base) await this.recibir((await this.api.responder(this.base.jornada_id, this.equipo, respuesta)).foto)
  }

  /** Cuántos de los números que quedan se ofrecen en la app. Antes manda lo anotado: así se cuenta bien cuántos quedan. */
  async ofrecer(cuantos: number): Promise<void> {
    if (this.enCurso || this.pendientes.length) await this.sincronizar()
    if (this.pendientes.length) throw new TypeError('Falta enviar lo anotado')
    if (this.base) await this.recibir((await this.api.cupos(this.base.jornada_id, this.equipo, cuantos)).foto)
  }

  verDia = (fecha: string) => this.api.foto(this.agendaId, this.equipo, fecha)

  /** Borra los nombres de este equipo. No lo hace si queda algo sin enviar, de este médico o de otro. */
  async olvidarTodo(): Promise<boolean> {
    if (this.pendientes.length) return false
    if (!(await this.almacen.vaciar().catch(() => true))) return false
    this.cerrar()
    this.base = null
    this.avisos = []
    this.mostrar()
    return true
  }

  // --- Ida y vuelta con el servidor ---

  /** Nunca hay dos pedidos a la vez: una respuesta vieja no puede pisar a una nueva. */
  sincronizar(): Promise<void> {
    if (this.enCurso) {
      this.otraVez = true
      return this.enCurso
    }
    clearTimeout(this.reloj)
    this.enCurso = this.vueltas()
    return this.enCurso
  }

  private async vueltas(): Promise<void> {
    do {
      this.otraVez = false
      await this.unaVuelta()
    } while (this.otraVez || (this.pendientes.length > 0 && this.estado.conexion === 'bien'))
    // En el mismo paso que la condición de arriba: si no, un pedido que llegue en el medio se pierde.
    this.enCurso = null
    if (this.corriendo) this.reloj = setTimeout(() => void this.sincronizar(), this.proximaEspera)
  }

  private async unaVuelta(): Promise<void> {
    this.soltarSiEsDeAyer()
    const jornada = this.pendientes[0]?.jornada_id
    try {
      if (jornada !== undefined) {
        const lote = this.pendientes.filter((p) => p.jornada_id === jornada).slice(0, POR_ENVIO)
        const { resultados, foto } = await this.api.aplicar(jornada, this.equipo, lote.map((p) => p.op))
        await this.confirmar(lote, resultados, foto)
        if (foto.fecha !== this.hoy()) this.otraVez = true
      } else {
        const foto = await this.api.foto(this.agendaId, this.equipo)
        await this.recibir(foto)
        if (foto.jornada_id !== null && foto.lleva === 'nadie') await this.tomarSiNadieLaLleva(foto.jornada_id)
      }
      this.fallas = 0
      this.proximaEspera = CADA
      this.mostrar({ conexion: 'bien', consultada: true })
    } catch (e) {
      // Solo si lo dice Eike: un 404 del hosting en medio de un cambio de versión no puede borrar a nadie.
      const noExiste = e instanceof ErrorDeApi && e.codigo === 'no_existe'
      if (noExiste && jornada !== undefined) {
        await this.descartar(jornada)
        this.otraVez = true
        return
      }
      this.proximaEspera = REINTENTOS[Math.min(this.fallas, REINTENTOS.length - 1)]!
      this.fallas++
      const conexion = !(e instanceof ErrorDeApi) ? 'sin_internet' : e.status === 401 || noExiste ? 'sesion_vencida' : 'falla'
      this.mostrar({ conexion })
    }
  }

  /** Lo anotado en un día que ya no existe no tiene a dónde ir. Se saca de la cola y se dice de quiénes era. */
  private async descartar(jornadaId: number): Promise<void> {
    const suyos = this.pendientes.filter((p) => p.jornada_id === jornadaId)
    const canceladas = new Set(suyos.flatMap(({ op }) => (op.tipo === 'cancelar' ? [op.turno_id] : [])))
    const nuevos = suyos.flatMap(({ op }): Aviso[] =>
      op.tipo !== 'anotar' || canceladas.has(op.id) ? [] : [{
        id: op.id, agenda_id: this.agendaId, fecha: this.hoy(), tipo: 'dia_borrado',
        nombre: op.nombre, antes: op.numero, ahora: null,
      }],
    )
    this.pendientes = this.pendientes.filter((p) => p.jornada_id !== jornadaId)
    if (this.base?.jornada_id === jornadaId) this.base = null
    this.avisos = [...this.avisos, ...nuevos]
    this.mostrar()
    try {
      await this.almacen.confirmar(this.agendaId, suyos.map((p) => p.orden), null, nuevos)
      if (!this.base) await this.almacen.guardarFoto(this.agendaId, null)
    } catch {
      this.mostrar({ sinGuardar: true })
    }
  }

  private async tomarSiNadieLaLleva(jornadaId: number) {
    try {
      await this.recibir((await this.api.tomar(jornadaId, this.equipo, false)).foto)
    } catch (e) {
      // Otro equipo llegó primero: la próxima foto ya lo dice.
      if (!(e instanceof ErrorDeApi && e.status === 409)) throw e
    }
  }

  private async recibir(foto: Foto | SinJornada): Promise<void> {
    this.desfase = Date.parse(foto.ahora) - Date.now()
    if (foto.jornada_id === null) {
      this.base = null
      this.sinJornada = foto
    } else {
      this.base = foto
      this.sinJornada = null
    }
    this.mostrar()
    try {
      await this.almacen.guardarDesfase(this.desfase)
      await this.almacen.guardarFoto(this.agendaId, this.base)
      await this.limpiarAvisosViejos()
    } catch {
      this.mostrar({ sinGuardar: true })
    }
  }

  private async confirmar(lote: Guardado[], resultados: Resultado[], foto: Foto): Promise<void> {
    this.desfase = Date.parse(foto.ahora) - Date.now()
    const ordenes = lote.map((p) => p.orden)
    const canceladas = new Set(this.pendientes.flatMap(({ op }) => (op.tipo === 'cancelar' ? [op.turno_id] : [])))
    const nuevos = resultados.flatMap((r, i): Aviso[] => {
      const p = lote[i]
      if (!p || p.op.tipo !== 'anotar' || r.estado === 'ok' || canceladas.has(p.op.id)) return []
      return [{
        id: p.op.id, agenda_id: this.agendaId, fecha: p.fecha, tipo: r.estado,
        nombre: p.op.nombre, antes: p.op.numero, ahora: r.estado === 'ya_paso' ? foto.numero_actual : r.numero ?? null,
      }]
    })
    const esDeHoy = foto.fecha === this.hoy()
    this.pendientes = this.pendientes.filter((p) => !ordenes.includes(p.orden))
    if (esDeHoy) this.base = foto
    this.avisos = [...this.avisos, ...nuevos]
    this.mostrar()
    try {
      await this.almacen.confirmar(this.agendaId, ordenes, esDeHoy ? foto : null, nuevos)
    } catch {
      this.mostrar({ sinGuardar: true })
    }
  }
}
