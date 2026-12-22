/// <reference lib="webworker" />
// Django le antepone `self.EIKE = {version, archivos}` con los nombres reales de esta versión.
const sw = self as unknown as ServiceWorkerGlobalScope & { EIKE: { version: string; archivos: string[] } }
const CAJA = `eike-${sw.EIKE.version}`
const PANTALLA = /^\/agenda\/\d+\/lista$/
const PACIENCIA = 4_000

sw.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CAJA).then((c) => c.addAll(sw.EIKE.archivos)))
})

sw.addEventListener('activate', (e) => {
  e.waitUntil(
    (async () => {
      const viejas = (await caches.keys()).filter((k) => k.startsWith('eike-') && k !== CAJA)
      const caja = await caches.open(CAJA)
      // La pantalla ya guardada pasa a la versión nueva: si justo se corta internet, tiene que abrir.
      for (const nombre of viejas) {
        const vieja = await caches.open(nombre)
        for (const pedido of await vieja.keys()) {
          if (!PANTALLA.test(new URL(pedido.url).pathname) || (await caja.match(pedido))) continue
          const r = await vieja.match(pedido)
          if (r) await caja.put(pedido, r)
        }
        await caches.delete(nombre)
      }
      await sw.clients.claim()
    })(),
  )
})

sw.addEventListener('message', (e) => {
  if (e.data?.tipo === 'activar') void sw.skipWaiting()
  if (e.data?.tipo === 'guardar' && PANTALLA.test(e.data.ruta)) e.waitUntil(bajar(e.data.ruta).catch(() => {}))
})

async function bajar(ruta: string, opciones?: RequestInit): Promise<Response> {
  const r = await fetch(ruta, { credentials: 'same-origin', redirect: 'manual', ...opciones })
  if (r.ok && r.type === 'basic') await (await caches.open(CAJA)).put(ruta, r.clone())
  return r
}

async function pantalla(pedido: Request, ruta: string): Promise<Response> {
  const corte = new AbortController()
  const reloj = setTimeout(() => corte.abort(), PACIENCIA)
  try {
    const r = await fetch(pedido, { signal: corte.signal })
    if (r.ok && r.type === 'basic' && !r.redirected) await (await caches.open(CAJA)).put(ruta, r.clone())
    if (r.status < 500) return r
    return (await caches.match(ruta)) ?? r
  } catch {
    return (
      (await caches.match(ruta)) ??
      new Response(
        '<!doctype html><html lang="es-AR"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Sin internet | Eike</title><body style="font:20px system-ui;margin:2rem;color:#231a4d"><h1>Para empezar hace falta internet</h1><p>Mientras tanto, usá el cuaderno.</p>',
        { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } },
      )
    )
  } finally {
    clearTimeout(reloj)
  }
}

sw.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  if (e.request.method !== 'GET' || url.origin !== location.origin) return
  if (e.request.mode === 'navigate') {
    if (PANTALLA.test(url.pathname)) e.respondWith(pantalla(e.request, url.pathname))
    return
  }
  if (sw.EIKE.archivos.includes(url.pathname)) {
    e.respondWith(caches.match(url.pathname, { cacheName: CAJA }).then((r) => r ?? fetch(e.request)))
  }
})
