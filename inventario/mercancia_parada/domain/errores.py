"""Errores del dominio. El mensaje es el que se le enseña a la dueña tal cual."""


class MercanciaParadaError(Exception):
    pass


class PeriodoInvalido(MercanciaParadaError):
    pass


class SinPermiso(MercanciaParadaError):
    pass
