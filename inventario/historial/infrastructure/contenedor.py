"""Raíz de composición: aquí, y solo aquí, se junta el caso de uso con Django."""
from inventario.historial.application.casos_uso import VerHistorial
from inventario.historial.infrastructure.repositorio import RegistroDjango


def ver_historial():
    return VerHistorial(RegistroDjango())
