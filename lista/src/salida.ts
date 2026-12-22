/**
 * Salir en una pestaña es salir en todas: si la lista quedó abierta en otra, los nombres seguirían a la vista.
 * `eike.js` avisa por el mismo canal cuando se sale desde cualquier otra página.
 */
const CANAL = 'eike-salir'

export function avisarQueSale(): void {
  if (!('BroadcastChannel' in window)) return
  const canal = new BroadcastChannel(CANAL)
  canal.postMessage('')
  canal.close()
}

export function salirConLasDemas(): void {
  if (!('BroadcastChannel' in window)) return
  new BroadcastChannel(CANAL).onmessage = () => location.replace('/')
}
