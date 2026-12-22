import pytest

from turnos.dominio.lugares import numeros_app


@pytest.mark.parametrize(
    "total,app,esperado",
    [(12, 4, {3, 6, 9, 12}), (10, 3, {3, 6, 10}), (12, 0, set()), (5, 1, {5})],
)
def test_lugares_intercalados(total, app, esperado):
    assert numeros_app(total, app) == esperado
