import { createRoot } from 'react-dom/client'
import { Almacen } from './almacen'
import { api } from './api'
import { Pantalla } from './Lista'
import { registrarTrabajador } from './trabajador'
import { salirConLasDemas } from './salida'
import { Lista } from './sincronizar'
import './lista.css'

const raiz = document.getElementById('lista')!
const { agenda, medico, consultorio, marca, prueba } = raiz.dataset as Record<string, string>
const otras = JSON.parse(document.getElementById('otras-agendas')?.textContent ?? '[]') as { id: number; medico: string }[]
const agendaId = Number(agenda)
const lista = new Lista(agendaId, api, new Almacen())

const mostrar = (otraPestana: boolean) =>
  pagina.render(<Pantalla lista={lista} calendario={`/agenda/${agendaId}/calendario`} medico={medico!} consultorio={consultorio!} marca={marca!} otras={otras} prueba={prueba} otraPestana={otraPestana} />)
const pagina = createRoot(raiz)

salirConLasDemas()

async function llevar() {
  await lista.cargar()
  mostrar(false)
  lista.empezar()
  window.addEventListener('online', () => void lista.sincronizar())
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) void lista.sincronizar()
  })
  void navigator.storage?.persist?.()
  registrarTrabajador(lista)
}

// Una sola pestaña lleva la lista. Si se cierra la otra, esta sigue sola.
if (navigator.locks) {
  const nombre = `eike-lista-${agendaId}`
  void navigator.locks.request(nombre, { ifAvailable: true }, async (llave) => {
    if (llave) {
      await llevar()
      return new Promise(() => {})
    }
    mostrar(true)
    void navigator.locks.request(nombre, async () => {
      await llevar()
      return new Promise(() => {})
    })
  })
} else {
  void llevar()
}
