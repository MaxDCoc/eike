from datetime import timedelta

import pytest

from tests.ayudas import a_las, crear_cuenta
from turnos.errores import ErrorDeNegocio
from turnos.mensajeria.base import EnvioFallido
from turnos.mensajeria.claves import ClavesPropias
from turnos.models import Cuenta, IntentoIngreso
from turnos.servicios.ingreso import crear_cuenta as registrar
from turnos.servicios.ingreso import solicitar_clave, verificar_clave

pytestmark = pytest.mark.django_db
AHORA = a_las(12, "10:00")
CEL = "3777 15 400123"


class Buzon:
    """Una mensajería que guarda lo último que mandó."""

    def __init__(self):
        self.enviados = []
        self.falla = None

    def enviar(self, tipo, celular, parametros):
        if self.falla:
            raise self.falla
        self.enviados.append((tipo, celular, parametros))

    @property
    def clave(self):
        return self.enviados[-1][2]["clave"]


@pytest.fixture
def buzon():
    return Buzon()


@pytest.fixture
def claves(buzon):
    return ClavesPropias(buzon)


def codigo(funcion, *args):
    with pytest.raises(ErrorDeNegocio) as e:
        funcion(*args)
    return e.value.codigo


def ingresar(claves, buzon, dni, cel=CEL, ahora=AHORA):
    intento = solicitar_clave(claves, dni, cel, "10.0.0.1", ahora)
    return intento, verificar_clave(claves, intento, buzon.clave, ahora)


def alta(claves, buzon, dni, ahora=AHORA):
    intento, cuenta = ingresar(claves, buzon, dni, ahora=ahora)
    assert cuenta is None
    return registrar(intento, f"Persona {dni}", True, ahora)


def test_cuenta_nueva_y_despues_ingresa(claves, buzon):
    nueva = alta(claves, buzon, "12.345.678")
    assert (nueva.dni, nueva.celular, nueva.acepto_en) == ("12345678", "+5493777400123", AHORA)
    _, cuenta = ingresar(claves, buzon, "12345678", ahora=AHORA + timedelta(minutes=2))
    assert cuenta == nueva


def test_clave_de_seis_numeros(claves, buzon):
    solicitar_clave(claves, "12345678", CEL, None, AHORA)
    tipo, celular, parametros = buzon.enviados[0]
    assert (tipo, celular) == ("clave", "+5493777400123")
    assert len(parametros["clave"]) == 6
    assert parametros["clave"].isdigit()
    assert parametros["clave"] not in str(IntentoIngreso.objects.values().get())


def test_seis_cuentas_un_celular(claves, buzon):
    for n in range(5):
        alta(claves, buzon, str(20_000_000 + n))
    intento, cuenta = ingresar(claves, buzon, "20000005")
    assert cuenta is None
    assert codigo(registrar, intento, "Sexta", True, AHORA) == "muchas_cuentas"


def test_dni_de_otro_celular(claves, buzon):
    crear_cuenta(1)
    intento = solicitar_clave(claves, "30000001", CEL, None, AHORA)
    assert buzon.enviados == []
    assert codigo(verificar_clave, claves, intento, "000000", AHORA) == "clave_invalida"


def test_clave_vencida(claves, buzon):
    intento = solicitar_clave(claves, "12345678", CEL, None, AHORA)
    tarde = AHORA + timedelta(minutes=5)
    assert codigo(verificar_clave, claves, intento, buzon.clave, tarde) == "clave_invalida"
    assert verificar_clave(claves, intento, buzon.clave, tarde - timedelta(seconds=1)) is None


def test_cinco_errores_agotan_la_clave(claves, buzon):
    intento = solicitar_clave(claves, "12345678", CEL, None, AHORA)
    mala = "000000" if buzon.clave != "000000" else "111111"
    for _ in range(5):
        assert codigo(verificar_clave, claves, intento, mala, AHORA) == "clave_invalida"
    assert codigo(verificar_clave, claves, intento, buzon.clave, AHORA) == "clave_invalida"


def test_clave_un_solo_uso(claves, buzon):
    alta(claves, buzon, "12345678")
    luego = AHORA + timedelta(minutes=2)
    intento, _ = ingresar(claves, buzon, "12345678", ahora=luego)
    assert codigo(verificar_clave, claves, intento, buzon.clave, luego) == "clave_invalida"


def test_la_clave_con_espacios_sirve(claves, buzon):
    intento = solicitar_clave(claves, "12345678", CEL, None, AHORA)
    assert verificar_clave(claves, intento, f" {buzon.clave[:3]} {buzon.clave[3:]} ", AHORA) is None


def test_hay_que_esperar_un_minuto(claves, buzon):
    solicitar_clave(claves, "12345678", CEL, None, AHORA)
    pronto = AHORA + timedelta(seconds=59)
    assert codigo(solicitar_clave, claves, "12345678", CEL, None, pronto) == "espera_un_poco"
    solicitar_clave(claves, "12345678", CEL, None, AHORA + timedelta(seconds=60))


def test_otro_no_puede_trabar_mi_ingreso(claves, buzon):
    solicitar_clave(claves, "12345678", "3777 409999", None, AHORA)
    solicitar_clave(claves, "12345678", CEL, None, AHORA)


def test_diez_por_celular_por_hora(claves, buzon):
    for n in range(10):
        solicitar_clave(claves, str(20_000_000 + n), CEL, None, AHORA)
    assert codigo(solicitar_clave, claves, "20000010", CEL, None, AHORA) == "espera_un_poco"
    solicitar_clave(claves, "20000010", CEL, None, AHORA + timedelta(hours=1))


def pedir_muchas(claves, cuantas, ip="10.0.0.1", ahora=AHORA, desde=0):
    for n in range(desde, desde + cuantas):
        solicitar_clave(claves, str(20_000_000 + n), f"3777 40{n:04d}", ip, ahora)


def test_mismo_wifi(claves, buzon):
    pedir_muchas(claves, 40)
    assert len(buzon.enviados) == 40
    r = codigo(solicitar_clave, claves, "20000100", "3777 409999", "10.0.0.1", AHORA)
    assert r == "espera_un_poco"
    solicitar_clave(claves, "20000100", "3777 409999", "10.0.0.2", AHORA)


def test_una_sola_conexion_no_gasta_las_claves_de_todos(claves, buzon, settings):
    settings.CLAVES_POR_DIA = 200
    pedir_muchas(claves, 40)
    pedir_muchas(claves, 40, ahora=AHORA + timedelta(hours=2), desde=40)
    tarde = AHORA + timedelta(hours=4)
    args = (claves, "20000100", "3777 409999", "10.0.0.1")
    assert codigo(solicitar_clave, *args, tarde) == "espera_un_poco"
    solicitar_clave(*args, AHORA + timedelta(hours=25))


def test_pedir_claves_para_un_celular_ajeno_no_le_traba_el_ingreso(claves, buzon, cuenta):
    for n in range(10):
        solicitar_clave(claves, str(20_000_000 + n), cuenta.celular, None, AHORA)
    intento = solicitar_clave(claves, cuenta.dni, cuenta.celular, None, AHORA)
    assert verificar_clave(claves, intento, buzon.clave, AHORA) == cuenta


def test_una_misma_cuenta_tambien_tiene_limite(claves, buzon, cuenta):
    for n in range(10):
        solicitar_clave(claves, cuenta.dni, cuenta.celular, None, AHORA + timedelta(minutes=2 * n))
    r = codigo(solicitar_clave, claves, cuenta.dni, cuenta.celular, None, AHORA + timedelta(minutes=30))
    assert r == "espera_un_poco"


def test_hay_que_aceptar(claves, buzon):
    intento, _ = ingresar(claves, buzon, "12345678")
    assert codigo(registrar, intento, "Rosa", False, AHORA) == "falta_aceptar"
    assert not Cuenta.objects.exists()
    assert registrar(intento, "Rosa", True, AHORA + timedelta(minutes=14)).nombre == "Rosa"


def test_no_se_crea_la_cuenta_sin_haber_puesto_la_clave(claves, buzon):
    intento = solicitar_clave(claves, "12345678", CEL, None, AHORA)
    assert codigo(registrar, intento, "Rosa", True, AHORA) == "ingreso_vencido"


def test_quince_minutos_para_crear_la_cuenta(claves, buzon):
    intento, _ = ingresar(claves, buzon, "12345678")
    tarde = AHORA + timedelta(minutes=15)
    assert codigo(registrar, intento, "Rosa", True, tarde) == "ingreso_vencido"


def test_cuenta_cargada_por_max_tiene_que_aceptar(claves, buzon):
    Cuenta.objects.create(dni="12345678", nombre="Marta Sosa", celular="+5493777400123")
    intento, cuenta = ingresar(claves, buzon, "12345678")
    assert cuenta is None
    aceptada = registrar(intento, "Marta Sosa", True, AHORA)
    assert Cuenta.objects.get() == aceptada
    assert aceptada.acepto_en == AHORA


def test_si_el_whatsapp_no_sale_se_avisa_y_se_puede_reintentar(claves, buzon):
    buzon.falla = EnvioFallido(reintentable=True)
    assert codigo(solicitar_clave, claves, "12345678", CEL, None, AHORA) == "no_salio"
    buzon.falla = None
    solicitar_clave(claves, "12345678", CEL, None, AHORA + timedelta(seconds=5))


def test_tope_de_claves_por_dia(claves, buzon, settings, cuenta, secretaria):
    """Los desconocidos usan hasta 3 de cada 5; el resto queda para quien ya tiene cuenta."""
    settings.CLAVES_POR_DIA = 5
    pedir_muchas(claves, 3, ip=None)
    nuevo = (claves, "20000100", "3777 409999", None)
    assert codigo(solicitar_clave, *nuevo, AHORA) == "espera_un_poco"
    for minuto in (0, 2):
        solicitar_clave(claves, cuenta.dni, cuenta.celular, None, AHORA + timedelta(minutes=minuto))
    r = codigo(solicitar_clave, claves, cuenta.dni, cuenta.celular, None, AHORA + timedelta(minutes=4))
    assert r == "espera_un_poco"
    # El consultorio entra siempre.
    solicitar_clave(claves, secretaria.dni, secretaria.celular, None, AHORA + timedelta(minutes=5))
    solicitar_clave(*nuevo, AHORA + timedelta(days=1))


def test_lo_que_no_manda_nada_no_gasta_del_tope(claves, buzon, settings, cuenta):
    settings.CLAVES_POR_DIA = 5
    for n in range(5):
        solicitar_clave(claves, cuenta.dni, f"3777 41{n:04d}", None, AHORA)
    assert buzon.enviados == []
    solicitar_clave(claves, "20000100", "3777 409999", None, AHORA)
    assert len(buzon.enviados) == 1
