"""Solo las dueñas ven la mercancía parada (es parte de su dashboard)."""
from dataclasses import dataclass

from inventario.mercancia_parada.domain.errores import SinPermiso

ROL_DUENA = "dueño"


@dataclass(frozen=True)
class Actor:
    """El Empleado de la sesión."""
    id: int
    rol: str


def exigir_duena(actor: Actor | None) -> None:
    if actor is None or actor.rol != ROL_DUENA:
        raise SinPermiso("Esto solo lo pueden ver las dueñas.")
