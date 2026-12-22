def numeros_app(total: int, app: int) -> set[int]:
    """Qué números son de la app: repartidos parejo entre los de la fila."""
    return {total * k // app for k in range(1, app + 1)}
