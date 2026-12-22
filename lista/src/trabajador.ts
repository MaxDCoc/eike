import type { Lista } from './sincronizar'

/** Deja la pantalla guardada para poder abrirla sin internet. */
export function registrarTrabajador(lista: Lista): void {
  if (!('serviceWorker' in navigator)) return
  navigator.serviceWorker
    .register('/agenda/sw.js')
    .then(async (registro) => {
      const listo = await navigator.serviceWorker.ready
      listo.active?.postMessage({ tipo: 'guardar', ruta: location.pathname })
      // Una versión nueva entra solo cuando no queda nada por enviar.
      const renovar = () => {
        if (registro.waiting && !lista.estado.hayPendientes) registro.waiting.postMessage({ tipo: 'activar' })
      }
      renovar()
      lista.suscribir(renovar)
    })
    .catch(() => {})
}
