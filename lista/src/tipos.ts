export type Origen = 'fila' | 'app' | 'mostrador'
export type EstadoTurno = 'paso' | 'adentro' | 'espera'

export interface TurnoFoto {
  id: string
  /** Nace en el equipo y no cambia nunca: identifica a la fila antes y después de enviarla. */
  clave: string
  numero: number
  nombre: string
  origen: Origen
  estado: EstadoTurno
  sinEnviar?: boolean
}

export interface Dia {
  fecha: string
  turnos: number
}

/** Lo que devuelve el servidor cuando ese día no se atiende. */
export interface SinJornada {
  jornada_id: null
  agenda_id: number
  medico: string
  ahora: string
  fecha: string
  dias: Dia[]
  /** Si al médico también se le pregunta. Una lista guardada por una versión anterior no lo trae. */
  medico_confirma?: boolean
  /** Mañana, si falta decir si atiende y es momento de preguntarle al médico. */
  por_confirmar?: string | null
}

export interface Foto extends Omit<SinJornada, 'jornada_id'> {
  jornada_id: number
  hora_anotan: string
  hora_inicio: string
  habilitada: boolean
  estado: 'no_atiende' | 'confirmado' | 'confirmado_vispera' | 'sin_confirmar' | 'no_confirmo'
  numero_actual: number
  llego_en: string | null
  lleva: 'este' | 'otro' | 'nadie'
  codigo_mostrador: string
  turnos: TurnoFoto[]
  libres_fila: number[]
  /** El número más alto del día. Una lista guardada por una versión anterior no lo trae. */
  ultimo?: number
  /** Cuántos de los que quedan se están ofreciendo en la app. */
  libres_app?: number
}

export type Operacion =
  | { id: string; tipo: 'anotar'; numero: number; nombre: string; hecha_en: string }
  | { id: string; tipo: 'pasar_a'; numero: number; hecha_en: string }
  | { id: string; tipo: 'cancelar'; turno_id: string; hecha_en: string }

export interface Resultado {
  id: string
  estado: 'ok' | 'cambio_numero' | 'dia_cancelado' | 'rechazada' | 'ya_paso'
  numero?: number | null
}

/** Algo que la secretaria tiene que decirle a una persona. */
export interface Aviso {
  id: string
  agenda_id: number
  fecha: string
  tipo: 'cambio_numero' | 'dia_cancelado' | 'rechazada' | 'ya_paso' | 'dia_borrado'
  nombre: string
  antes: number
  /** El número nuevo o, si el suyo ya pasó, por cuál van. */
  ahora: number | null
}

/** Una operación guardada en el equipo, con el día al que pertenece. */
export interface Pendiente {
  agenda_id: number
  jornada_id: number
  fecha: string
  op: Operacion
}
