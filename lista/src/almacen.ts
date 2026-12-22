import { type DBSchema, type IDBPDatabase, openDB } from 'idb'
import type { Aviso, Foto, Pendiente } from './tipos'

export type Guardado = Pendiente & { orden: number }

interface Esquema extends DBSchema {
  ajustes: { key: string; value: string | number }
  fotos: { key: number; value: Foto }
  pendientes: { key: number; value: Guardado }
  avisos: { key: string; value: Aviso }
}

/** Todo lo que la lista recuerda en este equipo. Cada cambio es una sola transacción. */
export class Almacen {
  private db: Promise<IDBPDatabase<Esquema>>

  constructor(nombre = 'eike') {
    this.db = openDB<Esquema>(nombre, 1, {
      upgrade(db) {
        db.createObjectStore('ajustes')
        db.createObjectStore('fotos')
        db.createObjectStore('pendientes', { keyPath: 'orden' })
        db.createObjectStore('avisos', { keyPath: 'id' })
      },
      blocking: (_a, _b, evento) => (evento.target as IDBDatabase).close(),
    })
  }

  async equipo(): Promise<string> {
    const db = await this.db
    const guardado = await db.get('ajustes', 'equipo')
    if (typeof guardado === 'string') return guardado
    const nuevo = uuid()
    await db.put('ajustes', nuevo, 'equipo')
    return nuevo
  }

  async desfase(): Promise<number> {
    const valor = await (await this.db).get('ajustes', 'desfase')
    return typeof valor === 'number' ? valor : 0
  }

  async guardarDesfase(ms: number): Promise<void> {
    await (await this.db).put('ajustes', ms, 'desfase')
  }

  async foto(agendaId: number): Promise<Foto | undefined> {
    return (await this.db).get('fotos', agendaId)
  }

  async guardarFoto(agendaId: number, foto: Foto | null): Promise<void> {
    const db = await this.db
    if (foto) await db.put('fotos', foto, agendaId)
    else await db.delete('fotos', agendaId)
  }

  async pendientes(agendaId: number): Promise<Guardado[]> {
    return (await (await this.db).getAll('pendientes')).filter((p) => p.agenda_id === agendaId)
  }

  async agregar(pendiente: Guardado): Promise<void> {
    await (await this.db).add('pendientes', pendiente)
  }

  /** Saca solo lo que el servidor confirmó y guarda, a la vez, lo que respondió. */
  async confirmar(agendaId: number, ordenes: number[], foto: Foto | null, avisos: Aviso[]): Promise<void> {
    const tx = (await this.db).transaction(['pendientes', 'fotos', 'avisos'], 'readwrite')
    for (const orden of ordenes) void tx.objectStore('pendientes').delete(orden)
    if (foto) void tx.objectStore('fotos').put(foto, agendaId)
    for (const aviso of avisos) void tx.objectStore('avisos').put(aviso)
    await tx.done
  }

  async avisos(agendaId: number): Promise<Aviso[]> {
    return (await (await this.db).getAll('avisos')).filter((a) => a.agenda_id === agendaId)
  }

  async quitarAvisos(ids: string[]): Promise<void> {
    const tx = (await this.db).transaction('avisos', 'readwrite')
    for (const id of ids) void tx.store.delete(id)
    await tx.done
  }

  /**
   * Borra los nombres de todos los médicos. Queda solo la identidad del equipo.
   * Si hay algo sin enviar no toca nada y devuelve `false`.
   */
  async vaciar(): Promise<boolean> {
    const tx = (await this.db).transaction(['pendientes', 'fotos', 'avisos'], 'readwrite')
    const vacio = (await tx.objectStore('pendientes').count()) === 0
    if (vacio) {
      void tx.objectStore('fotos').clear()
      void tx.objectStore('avisos').clear()
    }
    await tx.done
    return vacio
  }

  async todo(): Promise<unknown> {
    const db = await this.db
    return Promise.all((['ajustes', 'fotos', 'pendientes', 'avisos'] as const).map((t) => db.getAll(t)))
  }
}

/** `crypto.randomUUID` no existe si la página se abre por http desde otro equipo de la red. */
export function uuid(): string {
  const b = crypto.getRandomValues(new Uint8Array(16))
  b[6] = (b[6]! & 0x0f) | 0x40
  b[8] = (b[8]! & 0x3f) | 0x80
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}
