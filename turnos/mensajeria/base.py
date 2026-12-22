from typing import Protocol

TEXTOS = {
    "clave": "{clave} es tu clave para entrar a Eike. Vence en 5 minutos. No se la pases a nadie.",
    "recordatorio": "Falta confirmar si hay atención el {fecha}. Contestá con un toque, así nadie viene de más: {link}",
    "no_atiende": "Se canceló tu turno del {fecha}. Entrá para ver los detalles.",
}


class EnvioFallido(Exception):
    """`detalle` se guarda y se muestra: nunca lleva el celular, la clave ni credenciales."""

    def __init__(self, reintentable: bool, detalle: str = ""):
        super().__init__(detalle)
        self.reintentable = reintentable
        self.detalle = detalle


class Mensajeria(Protocol):
    def enviar(self, tipo: str, celular: str, parametros: dict[str, str]) -> None: ...


def texto(tipo: str, parametros: dict[str, str]) -> str:
    return TEXTOS[tipo].format(**parametros)
