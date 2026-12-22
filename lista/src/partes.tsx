import { type ReactNode, useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'

/** Un número que rueda al cambiar, como el cartel de un turnero. */
export function Numero({ valor, className = '' }: { valor: number | string; className?: string }) {
  const [par, setPar] = useState({ actual: valor, viejo: null as number | string | null })
  if (par.actual !== valor) setPar({ actual: valor, viejo: par.actual })
  return (
    <span className={`numero ${className}`}>
      <span key={`a${par.actual}`} className={par.viejo === null ? '' : 'entra-numero'}>{par.actual}</span>
      {par.viejo !== null && <span key={`v${par.viejo}`} className="sale-numero se-va" aria-hidden="true" onAnimationEnd={() => setPar((p) => ({ ...p, viejo: null }))}>{par.viejo}</span>}
    </span>
  )
}

export function Dialogo({ abierto, alCerrar, children }: { abierto: boolean; alCerrar: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current!
    if (abierto && !d.open) {
      d.showModal()
      // Si se abrió con Enter, el foco va al aviso: en el botón, un Enter de más lo confirmaría sin leer.
      d.querySelector<HTMLElement>('[data-foco]')?.focus()
    }
    if (!abierto && d.open) d.close()
  }, [abierto])
  return (
    <dialog ref={ref} onClose={alCerrar} onClick={(e) => e.target === e.currentTarget && alCerrar()}>
      {abierto && <div className="pila">{children}</div>}
    </dialog>
  )
}

/** Un número que se elige con menos y más. */
export function Pasos({ id, rotulo, valor, desde, hasta, cambiar }: {
  id: string; rotulo: string; valor: number; desde: number; hasta: number; cambiar: (n: number) => void
}) {
  const poner = (n: number) => cambiar(Math.min(Math.max(n, desde), hasta))
  return (
    <div className="campo">
      <label htmlFor={id}>{rotulo}</label>
      <div className="pasos">
        <button type="button" aria-label={`Uno menos, ${rotulo.toLowerCase()}`} disabled={valor <= desde} onClick={() => poner(valor - 1)}>−</button>
        <input id={id} type="number" inputMode="numeric" min={desde} max={hasta} value={valor} onChange={(e) => poner(Math.trunc(Number(e.target.value)) || 0)} />
        <button type="button" aria-label={`Uno más, ${rotulo.toLowerCase()}`} disabled={valor >= hasta} onClick={() => poner(valor + 1)}>+</button>
      </div>
    </div>
  )
}

/** Mueve lo que cambió de lugar en vez de hacerlo saltar. Si el navegador no puede, cambia y listo. */
export function conMovimiento(cambio: () => void): void {
  if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return cambio()
  document.startViewTransition(() => flushSync(cambio))
}

const nombreDia = new Intl.DateTimeFormat('es-AR', { weekday: 'long', day: 'numeric', timeZone: 'UTC' })
/** «jueves 24» */
export const decirDia = (fecha: string) => nombreDia.format(new Date(`${fecha}T12:00:00Z`)).replace(',', '')

export const cuantos = (n: number, uno: string, varios: string) => `${n} ${n === 1 ? uno : varios}`
export const mayuscula = (t: string) => t.charAt(0).toUpperCase() + t.slice(1)
