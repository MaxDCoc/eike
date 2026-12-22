class ErrorDeNegocio(Exception):
    """Algo que la persona pidió y no se puede. `mensaje` se muestra tal cual."""

    def __init__(self, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
