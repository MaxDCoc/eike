/* Lo que hace que la página se sienta viva. Sin este archivo todo sigue funcionando. */
(() => {
  'use strict'
  const quieto = matchMedia('(prefers-reduced-motion: reduce)')

  // --- El número que cambia: el viejo sube y se va, el nuevo entra desde abajo. ---
  const numeros = () => new Map([...document.querySelectorAll('[data-numero-de]')].map((n) => [n.dataset.numeroDe, n.textContent.trim()]))

  function rodar(nodo, anterior) {
    if (quieto.matches || !nodo.animate) return
    const viejo = document.createElement('span')
    viejo.className = 'sale-numero'
    viejo.setAttribute('aria-hidden', 'true')
    viejo.textContent = anterior
    const nuevo = document.createElement('span')
    nuevo.style.display = 'inline-block'
    nuevo.append(...nodo.childNodes)
    nodo.append(nuevo, viejo)
    const opciones = { duration: 620, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'both' }
    nuevo.animate([{ transform: 'translateY(70%)', opacity: 0 }, { transform: 'none', opacity: 1 }], opciones)
    viejo.animate([{ transform: 'none', opacity: 1 }, { transform: 'translateY(-70%)', opacity: 0 }], opciones).finished.then(
      () => nodo.replaceChildren(...nuevo.childNodes),
      () => {},
    )
  }

  // Un lector de pantalla avisa solo cuando el número cambió, no en cada actualización.
  const anunciar = (numero) => {
    const n = document.querySelector('[data-anuncio]')
    if (n) n.textContent = `Van por el número ${numero}`
  }

  let antes = new Map()
  document.addEventListener('htmx:beforeSwap', (e) => {
    antes = numeros()
    // Si justo abrió "No puedo ir", se espera a que decida: reemplazar la página se lo cerraría.
    if (e.target.matches('[data-vivo]') && e.target.querySelector('details[open]')) e.detail.shouldSwap = false
  })
  document.addEventListener('htmx:afterSwap', () => {
    for (const nodo of document.querySelectorAll('[data-numero-de]')) {
      const anterior = antes.get(nodo.dataset.numeroDe)
      if (anterior !== undefined && anterior !== nodo.textContent.trim()) {
        anunciar(nodo.textContent.trim())
        rodar(nodo, anterior)
      }
    }
  })

  // --- Si se corta internet, queda lo último y se dice de qué hora es. ---
  const sinConexion = (hay) => {
    for (const n of document.querySelectorAll('[data-sin-conexion]')) n.hidden = !hay
  }
  for (const e of ['htmx:sendError', 'htmx:timeout', 'htmx:responseError']) document.addEventListener(e, () => sinConexion(true))
  document.addEventListener('htmx:afterOnLoad', (e) => { if (e.detail.xhr.status < 400) sinConexion(false) })
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && window.htmx) for (const n of document.querySelectorAll('[data-vivo]')) htmx.trigger(n, 'volvio')
  })

  // --- Salir también borra los nombres que la lista de la secretaria guarda en este equipo. ---
  function abrirLaLista() {
    return new Promise((listo) => {
      if (!window.indexedDB) return listo(null)
      const pedido = indexedDB.open('eike')
      // Si la base recién se crea, en este equipo nunca hubo lista: no se deja nada.
      pedido.onupgradeneeded = () => pedido.transaction.abort()
      pedido.onerror = () => listo(null)
      pedido.onsuccess = () => listo(pedido.result)
    })
  }

  /** Falso si quedan anotados sin enviar: en ese caso no toca nada. */
  async function borrarNombres() {
    const db = await abrirLaLista()
    if (!db) return true
    return new Promise((listo) => {
      let sePuede = true
      const tx = db.transaction(['pendientes', 'fotos', 'avisos'], 'readwrite')
      const faltan = tx.objectStore('pendientes').count()
      faltan.onsuccess = () => {
        sePuede = faltan.result === 0
        if (sePuede) for (const t of ['fotos', 'avisos']) tx.objectStore(t).clear()
      }
      tx.oncomplete = tx.onabort = () => { db.close(); listo(sePuede) }
    }).catch(() => true)
  }

  document.addEventListener('submit', async (e) => {
    const form = e.target
    if (!form.matches('[data-salir-de-la-lista]')) return
    e.preventDefault()
    if (!(await borrarNombres())) return document.getElementById('falta-enviar').showModal()
    if ('BroadcastChannel' in window) new BroadcastChannel('eike-salir').postMessage('')
    form.removeAttribute('data-salir-de-la-lista')
    form.requestSubmit()
  }, true)

  // --- Formularios: un solo envío, con señal de que está trabajando. ---
  document.addEventListener('submit', (e) => {
    if (e.defaultPrevented) return
    const form = e.target
    if (form.dataset.enviado) return e.preventDefault()
    const boton = e.submitter || form.querySelector('button:not([type=button])')
    if (form.method === 'dialog') return
    form.dataset.enviado = '1'
    if (boton && !boton.closest('.menu')) setTimeout(() => boton.setAttribute('aria-busy', 'true'), 120)
  })
  // Al volver con la flecha del navegador la página reaparece como quedó: hay que soltar los botones.
  window.addEventListener('pageshow', (e) => {
    if (!e.persisted) return
    for (const f of document.querySelectorAll('[data-enviado]')) delete f.dataset.enviado
    for (const b of document.querySelectorAll('[aria-busy]')) b.removeAttribute('aria-busy')
  })

  // --- Diálogos y menú ---
  document.addEventListener('click', (e) => {
    const abre = e.target.closest('[data-abre]')
    if (abre) {
      const d = document.getElementById(abre.dataset.abre)
      if (d && d.showModal) { e.preventDefault(); d.showModal() }
    }
    const cierra = e.target.closest('[data-cierra]')
    if (cierra) { e.preventDefault(); cierra.closest('dialog').close() }
    if (e.target.tagName === 'DIALOG') e.target.close()
    for (const m of document.querySelectorAll('.menu[open]')) if (!m.contains(e.target)) m.open = false
  })
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return
    for (const m of document.querySelectorAll('.menu[open]')) { m.open = false; m.querySelector('summary').focus() }
  })

  // --- La clave se envía sola al completar los 6 números. ---
  for (const campo of document.querySelectorAll('[data-completa]')) {
    campo.addEventListener('input', () => {
      const limpio = campo.value.replace(/\D/g, '').slice(0, Number(campo.dataset.completa))
      if (campo.value !== limpio) campo.value = limpio
      if (limpio.length === Number(campo.dataset.completa) && !campo.form.dataset.enviado) campo.form.requestSubmit()
    })
  }

  // --- Aparece recién cuando pasó un rato (para no apurar a quien espera el mensaje). ---
  for (const n of document.querySelectorAll('[data-aparece-en]')) {
    n.hidden = true
    setTimeout(() => { n.hidden = false }, Number(n.dataset.apareceEn) * 1000)
  }

  // --- Cupos: los botones de más y menos, y cómo queda repartido. ---
  for (const caja of document.querySelectorAll('[data-cupos]')) {
    const total = caja.querySelector('[data-total]'), app = caja.querySelector('[data-app]')
    const decir = () => {
      const t = Number(total.value), a = Number(app.value)
      const bien = total.value !== '' && app.value !== '' && a <= t
      caja.querySelector('[data-reparto]').textContent = bien ? `${t - a} para la fila y ${a} para la app` : ''
      for (const campo of [total, app])
        for (const boton of campo.parentElement.querySelectorAll('[data-paso]'))
          boton.disabled = boton.dataset.paso < 0 ? Number(campo.value) <= Number(campo.min) : Number(campo.value) >= Number(campo.max)
    }
    caja.addEventListener('input', decir)
    caja.addEventListener('click', (e) => {
      const boton = e.target.closest('[data-paso]')
      if (!boton) return
      const campo = boton.parentElement.querySelector('input')
      campo.value = Math.min(Math.max((Number(campo.value) || 0) + Number(boton.dataset.paso), campo.min), campo.max)
      decir()
    })
    window.addEventListener('pageshow', decir)
    decir()
  }

  // --- Calendario: el botón dice cuántos días se van a marcar. ---
  const calendario = document.querySelector('[data-calendario]')
  if (calendario) {
    const contar = () => {
      const n = calendario.querySelectorAll('input[name=fechas]:checked').length
      const boton = calendario.querySelector('[data-marcar]')
      boton.disabled = n === 0
      boton.textContent = n === 0 ? 'Elegí días en el calendario' : n === 1 ? 'Marcar 1 día' : `Marcar ${n} días`
    }
    calendario.addEventListener('change', contar)
    window.addEventListener('pageshow', contar)
    contar()
  }
})()
