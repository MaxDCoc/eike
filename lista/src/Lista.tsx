import { type ReactNode, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { numeroAlFinal, proximoLibre, quienSigue } from './cola'
import { conMovimiento, cuantos, decirDia, Dialogo, mayuscula, Numero, Pasos } from './partes'
import type { Estado, Lista as Modelo } from './sincronizar'
import type { Aviso, Foto, TurnoFoto } from './tipos'
import { avisarQueSale } from './salida'

interface Props {
  lista: Modelo
  calendario: string
  medico: string
  consultorio: string
  marca: string
  otras: { id: number; medico: string }[]
  prueba?: string
  otraPestana: boolean
}

const NO_ATIENDE_SIN_INTERNET =
  'Para avisar que no atiende hace falta internet. Usá el link de WhatsApp desde un celular con datos.'

export function Pantalla({ lista, calendario, medico, consultorio, marca, otras, prueba, otraPestana }: Props) {
  const e = useSyncExternalStore(lista.suscribir, lista.leer)
  // Vive acá arriba para que no se pierda lo escrito si aparece una pregunta en el medio.
  const [nombre, setNombre] = useState('')
  const [dia, setDia] = useState<string | null>(null)
  const [dialogo, setDialogo] = useState<'no_atiende' | 'salir' | 'no_salir' | null>(null)
  const [error, setError] = useState('')
  const f = e.vista
  const sinRed = e.conexion === 'sin_internet' || e.conexion === 'falla'
  // La pregunta espera a que haya internet. Anotar a la gente, no.
  const abierta = f !== null && f.estado !== 'no_atiende' && (f.habilitada || sinRed)

  const responder = async (respuesta: 'atiende' | 'no_atiende' | 'no_se') => {
    setError('')
    try {
      await lista.responder(respuesta)
    } catch (x) {
      setError(x instanceof TypeError ? NO_ATIENDE_SIN_INTERNET : (x as Error).message)
    }
  }

  const salir = async () => {
    if (!(await lista.olvidarTodo())) return setDialogo('no_salir')
    const datos = new FormData()
    datos.set('csrfmiddlewaretoken', document.cookie.match(/csrftoken=([^;]+)/)?.[1] ?? '')
    datos.set('todas', '1')
    await fetch('/salir', { method: 'POST', body: datos, credentials: 'same-origin' }).catch(() => {})
    avisarQueSale()
    location.href = '/'
  }

  let cuerpo: ReactNode
  if (otraPestana) {
    cuerpo = <Mensaje titulo="La lista está abierta en otra pestaña.">Cerrá la otra y esta sigue sola.</Mensaje>
  } else if (dia) {
    cuerpo = <OtroDia lista={lista} fecha={dia} calendario={calendario} />
  } else if (f && !f.habilitada && !sinRed) {
    cuerpo = <Pregunta medico={f.medico_confirma ? medico : null} escribiendo={nombre} responder={responder} error={error} pedirNo={() => setDialogo('no_atiende')} />
  } else if (f?.estado === 'no_atiende') {
    cuerpo = (
      <Mensaje titulo="Hoy no atiende">
        {f.llego_en ? 'Se cancelaron los turnos que faltaban.' : 'Se cancelaron todos los turnos de hoy.'} A quienes sacaron
        turno por la app les llega un WhatsApp. Avisales a quienes están en la fila.
      </Mensaje>
    )
  } else if (f && abierta) {
    cuerpo = <Hoy lista={lista} e={e} f={f} nombre={nombre} setNombre={setNombre} />
  } else if (sinRed && !e.sinJornada) {
    cuerpo = (
      <Mensaje titulo="Para empezar hace falta internet.">
        Mientras tanto, usá el cuaderno. Esta página se abre sola apenas vuelva.
      </Mensaje>
    )
  } else if (e.sinJornada) {
    cuerpo = (
      <Mensaje titulo="Hoy no es día de atención" accion={<a className="boton" href={calendario}>Marcar días</a>}>
        {e.sinJornada.dias.length ? 'Arriba podés ver los próximos días.' : 'Todavía no hay otros días marcados.'}
      </Mensaje>
    )
  } else if (e.conexion === 'sesion_vencida') {
    cuerpo = null
  } else {
    cuerpo = <div className="cargando" role="status"><span className="fila-puntos"><i /><i /><i /></span><span className="solo-lector">Abriendo la lista</span></div>
  }

  const dias = (f ?? e.sinJornada)?.dias ?? []
  const hoy = (f ?? e.sinJornada)?.fecha
  const otrosDias = dias.filter((d) => d.fecha !== hoy)

  return (
    <div className="lista">
      <header className="cabecera">
        <div className="centro">
          <a className="marca" href="/"><img src={marca} width="82" height="37" alt="Eike, inicio" /></a>
          {prueba && <a className="modo-prueba" href="/dev/"><span className="ancho-medio">{prueba.split(' ').slice(0, -1).join(' ')} </span>{prueba.split(' ').at(-1)}</a>}
          <Conexion e={e} />
          <Menu titulo="Opciones">
            <p className="cabecera-menu">{medico}</p>
            {otras.map((o) => <a key={o.id} href={`/agenda/${o.id}/lista`}>Cambiar a {o.medico}</a>)}
            <a href={calendario}>Días y cupos</a>
            <a href={consultorio}>Página del consultorio</a>
            {abierta && (
              <button type="button" onClick={() => setDialogo('no_atiende')}>El doctor no atiende hoy</button>
            )}
            <hr />
            <button type="button" onClick={() => setDialogo(e.hayPendientes ? 'no_salir' : 'salir')}>Salir</button>
          </Menu>
        </div>
      </header>

      <div className="centro">
        <div className="titulo-lista">
          <div className="de-quien">
            <h1>{medico}</h1>
            {!sinRed && <a className="boton chico claro" href={calendario}>Días y cupos</a>}
          </div>
          {otrosDias.length > 0 && !otraPestana && (
            <nav className="pestanas" aria-label="Días">
              <button type="button" className="pestana" aria-pressed={!dia} onClick={() => setDia(null)}>Hoy</button>
              {otrosDias.map((d) => (
                <button key={d.fecha} type="button" className="pestana" aria-pressed={dia === d.fecha} onClick={() => setDia(d.fecha)}>
                  {mayuscula(decirDia(d.fecha))}
                </button>
              ))}
            </nav>
          )}
        </div>
        <Avisos e={e} lista={lista} />
        {!sinRed && !otraPestana && !dia && (f ?? e.sinJornada)?.por_confirmar && (
          <PorManana medico={medico} ruta={`${calendario}?mes=${(f ?? e.sinJornada)!.por_confirmar!.slice(0, 7)}&dia=${(f ?? e.sinJornada)!.por_confirmar}#detalle`} />
        )}
        {cuerpo}
      </div>

      <Dialogo abierto={dialogo === 'no_atiende'} alCerrar={() => setDialogo(null)}>
        {sinRed ? (
          <>
            <h2>Sin internet</h2>
            <p>{NO_ATIENDE_SIN_INTERNET}</p>
            <button type="button" className="boton" onClick={() => setDialogo(null)}>Entendido</button>
          </>
        ) : (
          <>
            <h2>¿Seguro? Se cancelan todos los turnos de hoy.</h2>
            <p>A quienes sacaron turno por la app les llega un WhatsApp. No se puede deshacer.</p>
            <div className="acciones">
              <button type="button" className="boton rojo" onClick={() => { setDialogo(null); void responder('no_atiende') }}>Sí, no atiende</button>
              <button type="button" className="boton claro" onClick={() => setDialogo(null)}>Volver atrás</button>
            </div>
          </>
        )}
      </Dialogo>
      <Dialogo abierto={dialogo === 'salir'} alCerrar={() => setDialogo(null)}>
        <h2>¿Salir de la lista?</h2>
        <p>Los nombres de hoy se borran de este equipo. Siguen guardados en Eike.</p>
        <div className="acciones">
          <button type="button" className="boton" onClick={() => void salir()}>Salir</button>
          <button type="button" className="boton claro" onClick={() => setDialogo(null)}>Quedarme</button>
        </div>
      </Dialogo>
      <Dialogo abierto={dialogo === 'no_salir'} alCerrar={() => setDialogo(null)}>
        <h2>Todavía no se puede salir</h2>
        <p>
          {e.sinEnviar > 0 ? `Hay ${cuantos(e.sinEnviar, 'anotado', 'anotados')} sin enviar.` : 'Hay cambios sin enviar.'} Se
          envían solos cuando vuelva internet. Si salís ahora, se pierden.
        </p>
        <button type="button" className="boton" onClick={() => setDialogo(null)}>Entendido</button>
      </Dialogo>
    </div>
  )
}

function Menu({ titulo, children }: { titulo: string; children: ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null)
  return (
    <details className="menu" ref={ref}>
      <summary>{titulo}</summary>
      <div className="menu-hoja" onClick={() => { ref.current!.open = false }}>{children}</div>
    </details>
  )
}

function Mensaje({ titulo, accion, children }: { titulo: string; accion?: ReactNode; children: ReactNode }) {
  return (
    <div className="hoja mensaje">
      <h2>{titulo}</h2>
      <p>{children}</p>
      {accion}
    </div>
  )
}

function Conexion({ e }: { e: Estado }) {
  if (!e.consultada && e.conexion === 'bien') return <span className="conexion" />
  const [clase, texto] =
    e.conexion === 'sin_internet' ? ['mal', 'Sin internet']
    : e.conexion === 'falla' ? ['mal', 'Sin respuesta']
    : e.conexion === 'sesion_vencida' ? ['mal', 'Sesión vencida']
    : e.hayPendientes ? ['enviando', 'Enviando'] : ['bien', 'Todo guardado']
  return <span className={`conexion ${clase}`} role="status">{texto}</span>
}

function Avisos({ e, lista }: { e: Estado; lista: Modelo }) {
  const cancelados = e.avisos.filter((a) => a.tipo === 'dia_cancelado')
  const borrados = e.avisos.filter((a) => a.tipo === 'dia_borrado')
  const sinRed = e.conexion === 'sin_internet' || e.conexion === 'falla'
  const listo = (avisos: Aviso[]) => avisos.forEach((a) => void lista.descartarAviso(a.id))
  const [tomando, setTomando] = useState(false)
  return (
    <div className="avisos" aria-live="polite">
      {e.conexion === 'sesion_vencida' && (
        <p className="aviso error entra">
          <span>
            {e.sinEnviar > 0 ? `Ingresá de nuevo para enviar ${cuantos(e.sinEnviar, 'anotado', 'anotados')}.` : 'Ingresá de nuevo para seguir con la lista.'}{' '}
            <a href={`/ingresar?volver=${encodeURIComponent(location.pathname)}`}>Ingresar</a>
          </span>
        </p>
      )}
      {e.vista && e.vista.estado !== 'no_atiende' && sinRed && (
        <p className="aviso entra sin-red">
          <span>
            {e.conexion === 'sin_internet' ? 'Sin internet. Seguí anotando: se envía solo cuando vuelva.' : 'El sistema no responde. Seguí anotando: se envía solo cuando vuelva.'}
            {e.sinEnviar > 0 && <strong> {e.sinEnviar} sin enviar</strong>}
          </span>
        </p>
      )}
      {e.sinGuardar && (
        <p className="aviso error entra">Este navegador no deja guardar en el equipo. No cierres la página mientras diga Enviando o Sin internet.</p>
      )}
      {e.vista?.lleva === 'otro' && e.vista.habilitada && e.vista.estado !== 'no_atiende' && (
        <div className="aviso entra con-boton">
          <span>La lista está abierta en otro equipo. Si la seguís acá, lo que el otro no haya enviado puede cambiar de número.</span>
          <button type="button" className="boton chico" disabled={tomando} onClick={() => {
            setTomando(true)
            lista.seguirAca().catch(() => {}).finally(() => setTomando(false))
          }}>Seguir acá</button>
        </div>
      )}
      {cancelados.length > 0 && (
        <div className="aviso error entra con-boton">
          <span>El médico no atiende hoy. Avisales a: <strong>{cancelados.map((a) => a.nombre).join(', ')}</strong></span>
          <button type="button" className="boton chico rojo" onClick={() => listo(cancelados)}>Listo</button>
        </div>
      )}
      {borrados.length > 0 && (
        <div className="aviso error entra con-boton">
          <span>Este día ya no está en el calendario. Avisales a: <strong>{borrados.map((a) => a.nombre).join(', ')}</strong></span>
          <button type="button" className="boton chico rojo" onClick={() => listo(borrados)}>Listo</button>
        </div>
      )}
      {e.avisos.filter((a) => a.tipo !== 'dia_cancelado' && a.tipo !== 'dia_borrado').map((a) => (
        <div key={a.id} className="aviso error entra con-boton">
          <strong>{queDecir(a)}</strong>
          <button type="button" className="boton chico rojo" onClick={() => listo([a])}>Listo</button>
        </div>
      ))}
    </div>
  )
}

function queDecir(a: Aviso): string {
  if (a.tipo === 'cambio_numero') return `${a.nombre} pasa del ${a.antes} al ${a.ahora}. Avisale.`
  if (a.tipo === 'ya_paso') return `${a.nombre} tiene el ${a.antes} y ya van por el ${a.ahora}. Fijate si entró.`
  return `No se pudo anotar a ${a.nombre}. Anotá el nombre de nuevo.`
}

function PorManana({ medico, ruta }: { medico: string; ruta: string }) {
  return (
    <div className="aviso por-manana entra con-boton">
      <span><strong>¿{medico} atiende mañana?</strong> Preguntale antes de que se vaya.</span>
      <a className="boton chico" href={ruta}>Contestar</a>
    </div>
  )
}

function Pregunta({ medico, escribiendo, responder, error, pedirNo }: {
  medico: string | null; escribiendo: string; error: string
  responder: (r: 'atiende' | 'no_se') => Promise<void>; pedirNo: () => void
}) {
  const [enviando, setEnviando] = useState<string | null>(null)
  const elegir = (r: 'atiende' | 'no_se') => {
    setEnviando(r)
    void responder(r).finally(() => setEnviando(null))
  }
  return (
    <div className="hoja pregunta">
      <h2>¿El doctor atiende hoy?</h2>
      <p className="suave">Tu respuesta se ve en la página del consultorio, así nadie viene de más.{medico && ` ${medico} también puede contestar desde su celular.`}</p>
      <div className="acciones">
        <button type="button" className="boton" aria-busy={enviando === 'atiende'} onClick={() => elegir('atiende')}>Sí</button>
        <button type="button" className="boton rojo" onClick={pedirNo}>No</button>
        <button type="button" className="boton claro" aria-busy={enviando === 'no_se'} onClick={() => elegir('no_se')}>Todavía no sé</button>
      </div>
      <p className="suave">Con “Todavía no sé” podés anotar igual. Se vuelve a preguntar en 15 minutos.</p>
      {escribiendo.trim() && <p className="aviso">Lo que estabas escribiendo sigue ahí: {escribiendo.trim()}</p>}
      {error && <p className="aviso error" role="alert">{error}</p>}
    </div>
  )
}

function Hoy({ lista, e, f, nombre, setNombre }: {
  lista: Modelo; e: Estado; f: Foto; nombre: string; setNombre: (n: string) => void
}) {
  const [ultimo, setUltimo] = useState<{ numero: number; nombre: string; vez: number } | null>(null)
  const [aCancelar, setACancelar] = useState<TurnoFoto | null>(null)
  const [aSumar, setASumar] = useState<string | null>(null)
  const [cupos, setCupos] = useState(false)
  const campo = useRef<HTMLInputElement>(null)
  const montada = useRef(false)
  useEffect(() => {
    montada.current = true
    // En el celular el teclado taparía la lista: se abre cuando ella toca el campo.
    if (matchMedia('(pointer: fine)').matches) campo.current?.focus()
  }, [])
  const teclado = matchMedia('(pointer: fine)').matches
  const puede = f.lleva !== 'otro'
  const libre = proximoLibre(f)
  const paraLaFila = f.libres_fila.filter((n) => n > f.numero_actual).length
  const enLaApp = f.libres_app ?? 0
  const esperan = f.turnos.filter((t) => t.estado === 'espera')
  const pasaron = f.turnos.filter((t) => t.estado === 'paso')
  const recien = ultimo && f.turnos.find((t) => t.nombre === ultimo.nombre && t.numero === ultimo.numero)

  const anotar = async (escrito: string, sumar = false) => {
    // Se vacía antes de guardar: el segundo Enter ya no encuentra nada para anotar.
    setNombre('')
    campo.current!.value = ''
    setASumar(null)
    const r = await lista.anotar(escrito, sumar)
    if (r === 'sin_nombre') return
    if (r === 'sin_lugar') {
      setNombre(escrito)
      return setASumar(escrito.trim())
    }
    setUltimo((u) => ({ numero: r.numero, nombre: r.nombre, vez: (u?.vez ?? 0) + 1 }))
  }

  return (
    <div className="mesa">
      <Mando lista={lista} f={f} puede={puede} alMover={() => matchMedia('(pointer: fine)').matches && campo.current?.focus()} />
      <div className="cuaderno">
        <form className="anotar" onSubmit={(ev) => { ev.preventDefault(); void anotar(campo.current!.value) }} autoComplete="off">
          <label htmlFor="nombre">Nombre</label>
          <div className="renglon">
            <input
              id="nombre" ref={campo} value={nombre} onChange={(ev) => setNombre(ev.target.value)} disabled={!puede}
              maxLength={80} autoComplete="off" autoCapitalize="words" autoCorrect="off" spellCheck={false} enterKeyHint="done"
              placeholder={libre === undefined ? 'No quedan números' : teclado ? 'Escribí y apretá Enter' : 'Nombre y apellido'}
            />
            {libre !== undefined
              ? <span className="le-toca" aria-label={`Le toca el ${libre}`}><small>Le toca</small><b>{libre}</b></span>
              : <span className="le-toca al-final" aria-label={`Al final, con el ${numeroAlFinal(f)}`}><small>Al final</small><b>{numeroAlFinal(f)}</b></span>}
            <button className="boton" disabled={!puede}>{libre === undefined ? 'Sumar' : 'Anotar'}</button>
          </div>
        </form>

        <div className="recien" aria-live="polite">
          {recien && ultimo && (
            <p key={ultimo.vez} className="papelito">
              <b>{recien.numero}</b><span>{recien.nombre}</span>
              <button type="button" className="enlace-boton" onClick={() => { void lista.cancelar(recien); setUltimo(null) }}>Deshacer</button>
            </p>
          )}
        </div>

        <section>
          <div className="cuantos">
            <h2>{esperan.length ? `${esperan.length === 1 ? 'Espera' : 'Esperan'} ${esperan.length}` : 'Nadie espera'}</h2>
            <p className="quedan">
              <span>{enLaApp > 0 && f.numero_actual > 0 && !quienSigue(f) ? 'Entró la última persona: la app ya no da turnos.' : decirCuantosQuedan(paraLaFila, enLaApp)}</span>
              {puede && e.conexion === 'bien' && paraLaFila + enLaApp > 0 && (
                <button type="button" className="enlace-boton" onClick={() => setCupos(true)}>{enLaApp ? 'Cambiar' : 'Pasar a la app'}</button>
              )}
            </p>
          </div>
          {f.turnos.length === 0 && <p className="suave">Escribí el primer nombre y apretá Enter. El número sale solo.</p>}
          <ol className="personas" data-lista="esperan">
            {esperan.map((t) => <Fila key={t.clave} t={t} animar={montada.current} cancelar={puede ? setACancelar : undefined} />)}
          </ol>
        </section>
        {pasaron.length > 0 && (
          <details className="pasaron">
            <summary>{pasaron.length === 1 ? 'Ya pasó 1' : `Ya pasaron ${pasaron.length}`}</summary>
            <ol className="personas">{pasaron.map((t) => <Fila key={t.clave} t={t} animar={false} />)}</ol>
          </details>
        )}
        {f.codigo_mostrador && e.conexion === 'bien' && (
          <section className="codigo">
            <div>
              <h2>Código para anotarse con la app</h2>
              <p className="suave">Mostráselo solo a quien le toca en la fila. Cambia con cada uso.</p>
            </div>
            <output data-codigo>{f.codigo_mostrador}</output>
          </section>
        )}
      </div>

      <Dialogo abierto={aSumar !== null} alCerrar={() => setASumar(null)}>
        {aSumar !== null && (
          <Sumar lista={lista} f={f} nombre={aSumar} enLaApp={e.conexion === 'bien' ? enLaApp : 0} anotar={(sumar) => void anotar(aSumar, sumar)} cerrar={() => setASumar(null)} />
        )}
      </Dialogo>
      <Dialogo abierto={cupos} alCerrar={() => setCupos(false)}>
        <Cupos lista={lista} paraLaFila={paraLaFila} enLaApp={enLaApp} cerrar={() => setCupos(false)} />
      </Dialogo>
      <Dialogo abierto={aCancelar !== null} alCerrar={() => setACancelar(null)}>
        {aCancelar && (
          <>
            <h2>¿Cancelar el turno de {aCancelar.nombre}?</h2>
            <p>El número {aCancelar.numero} queda libre para otra persona.</p>
            <div className="acciones">
              <button type="button" className="boton rojo" onClick={() => { const t = aCancelar; setACancelar(null); conMovimiento(() => void lista.cancelar(t)) }}>Cancelar turno</button>
              <button type="button" className="boton claro" onClick={() => setACancelar(null)}>Dejarlo</button>
            </div>
          </>
        )}
      </Dialogo>
    </div>
  )
}

function decirCuantosQuedan(fila: number, app: number): string {
  if (fila + app === 0) return 'No quedan números. Si anotás a alguien más, va al final.'
  if (fila === 0) return `${app === 1 ? 'Queda' : 'Quedan'} ${app} en la app y ninguno para la fila`
  const quedan = `${fila === 1 ? 'Queda' : 'Quedan'} ${app ? fila : cuantos(fila, 'número', 'números')}`
  return app ? `${quedan} para la fila y ${app} en la app` : quedan
}

const POR_QUE_NO = (x: unknown) =>
  x instanceof TypeError ? 'Para cambiar los cupos hace falta internet.' : (x as Error).message

/** Ya no quedan números: dice qué va a pasar y espera el sí. */
function Sumar({ lista, f, nombre, enLaApp, anotar, cerrar }: {
  lista: Modelo; f: Foto; nombre: string; enLaApp: number; anotar: (sumar: boolean) => void; cerrar: () => void
}) {
  const [error, setError] = useState('')
  const [trayendo, setTrayendo] = useState(false)
  const alFinal = numeroAlFinal(f)
  const traerUno = () => {
    setTrayendo(true)
    lista.ofrecer(enLaApp - 1).then(() => anotar(false), (x) => { setError(POR_QUE_NO(x)); setTrayendo(false) })
  }
  return (
    <>
      <h2 data-foco tabIndex={-1}>{enLaApp ? 'No quedan números para la fila' : 'No quedan números para hoy'}</h2>
      <p>
        Si sumás a <strong>{nombre}</strong>, va al final con el <strong>{alFinal}</strong> y el médico atiende a una persona más.
      </p>
      {enLaApp > 0 && <p>También podés darle {enLaApp === 1 ? 'el que está' : `uno de los ${enLaApp} que están`} en la app sin sacar.</p>}
      {error && <p className="aviso error" role="alert">{error}</p>}
      <div className="acciones">
        {enLaApp > 0 && <button type="button" className="boton" aria-busy={trayendo} onClick={traerUno}>Darle uno de la app</button>}
        <button type="button" className={enLaApp ? 'boton claro' : 'boton'} onClick={() => anotar(true)}>Sí, sumar con el {alFinal}</button>
        <button type="button" className="boton claro" onClick={cerrar}>No sumar</button>
      </div>
    </>
  )
}

function Cupos({ lista, paraLaFila, enLaApp, cerrar }: { lista: Modelo; paraLaFila: number; enLaApp: number; cerrar: () => void }) {
  const quedan = paraLaFila + enLaApp
  const [elegidos, setElegidos] = useState(enLaApp || Math.ceil(quedan / 2))
  const [error, setError] = useState('')
  const [guardando, setGuardando] = useState<number | null>(null)
  // Mientras elige pueden sacar alguno: nunca se ofrecen más de los que quedan.
  const n = Math.min(elegidos, quedan)
  const guardar = (cuantos: number) => {
    setGuardando(cuantos)
    lista.ofrecer(cuantos).then(cerrar, (x) => { setError(POR_QUE_NO(x)); setGuardando(null) })
  }
  return (
    <>
      <h2>{enLaApp ? 'Números en la app' : 'Pasar números a la app'}</h2>
      <p>Cualquiera los puede sacar desde su casa, para hoy. Son los últimos: nadie de la fila pierde su lugar.</p>
      <Pasos id="en-la-app" rotulo={`Cuántos, de los ${quedan} que quedan`} valor={n} desde={0} hasta={quedan} cambiar={setElegidos} />
      <p className="reparto" aria-live="polite">{quedan - n} para la fila y {n} en la app</p>
      {error && <p className="aviso error" role="alert">{error}</p>}
      <div className="acciones">
        <button type="button" className="boton" disabled={n === enLaApp} aria-busy={guardando !== null && guardando > 0} onClick={() => guardar(n)}>Guardar</button>
        {enLaApp > 0 && <button type="button" className="boton claro" aria-busy={guardando === 0} onClick={() => guardar(0)}>Traer todos a la fila</button>}
        <button type="button" className="boton claro" onClick={cerrar}>Cancelar</button>
      </div>
    </>
  )
}

function Mando({ lista, f, puede, alMover }: { lista: Modelo; f: Foto; puede: boolean; alMover: () => void }) {
  const sigue = quienSigue(f)
  const adentro = f.turnos.find((t) => t.estado === 'adentro')
  const ultimoToque = useRef(-Infinity)
  const mover = (accion: () => Promise<void>) => {
    // Un doble toque sin querer haría pasar a dos.
    if (performance.now() - ultimoToque.current < 600) return
    ultimoToque.current = performance.now()
    conMovimiento(() => void accion())
    alMover()
  }
  return (
    <section className="mando" aria-label="Quién pasa">
      <div className="ticket">
        <div className="ticket-cuerpo con-numero">
          <p className="suave">{f.numero_actual ? 'Adentro' : 'Todavía no llegó'}</p>
          <Numero valor={f.numero_actual || '–'} />
          <p className={adentro ? 'quien' : 'quien guia'}>{adentro?.nombre ?? (f.numero_actual ? '' : 'Tocá Siguiente cuando entre la primera persona')}</p>
        </div>
      </div>
      <div className="mando-botones">
        <button type="button" className="boton lima" disabled={!puede || !sigue} onClick={() => mover(() => lista.siguiente())} aria-describedby="sigue">
          Siguiente
        </button>
        <p id="sigue" className="sigue">{sigue ? `Sigue el ${sigue.numero}, ${sigue.nombre}` : 'No hay más anotados'}</p>
        <button type="button" className="boton volver" disabled={!puede || f.numero_actual === 0} onClick={() => mover(() => lista.volver())}>Volver</button>
      </div>
    </section>
  )
}

function Fila({ t, animar, cancelar }: { t: TurnoFoto; animar: boolean; cancelar?: (t: TurnoFoto) => void }) {
  const [nueva] = useState(animar)
  return (
    <li className={`persona ${t.estado} ${nueva ? 'nueva' : ''}`} style={{ viewTransitionName: `t-${t.clave}` }} data-numero={t.numero}>
      <b>{t.numero}</b>
      <span className="nombre">{t.nombre}</span>
      <span className="marcas">
        {t.origen !== 'fila' && t.estado !== 'paso' && <span className="etiqueta cobrar">cobrar</span>}
        {t.sinEnviar && <span className="etiqueta" title="Se envía solo cuando vuelva internet">sin enviar</span>}
        {cancelar && <button type="button" className="quitar" aria-label={`Cancelar el turno de ${t.nombre}`} onClick={() => cancelar(t)}>×</button>}
      </span>
    </li>
  )
}

function OtroDia({ lista, fecha, calendario }: { lista: Modelo; fecha: string; calendario: string }) {
  const [f, setF] = useState<Foto | null | 'error'>(null)
  useEffect(() => {
    let sigue = true
    setF(null)
    lista.verDia(fecha).then((r) => sigue && setF(r.jornada_id === null ? 'error' : r), () => sigue && setF('error'))
    return () => { sigue = false }
  }, [lista, fecha])
  if (f === 'error') return <Mensaje titulo="No se pudo ver ese día">Hace falta internet para ver otros días. La lista de hoy sigue funcionando.</Mensaje>
  if (!f) return <div className="cargando"><span className="fila-puntos"><i /><i /><i /></span></div>
  return (
    <section className="pila otro-dia">
      <h2>{f.turnos.length ? `${cuantos(f.turnos.length, 'turno', 'turnos')} para el ${decirDia(fecha)}` : `Nadie sacó turno para el ${decirDia(fecha)}`}</h2>
      <p className="suave">Atiende desde las {f.hora_inicio}. Ese día vas a poder anotar acá.</p>
      <p><a className="boton chico claro" href={`${calendario}?mes=${fecha.slice(0, 7)}&dia=${fecha}#detalle`}>Cambiar los cupos de este día</a></p>
      <ol className="personas">{f.turnos.map((t) => <Fila key={t.clave} t={t} animar={false} />)}</ol>
    </section>
  )
}
