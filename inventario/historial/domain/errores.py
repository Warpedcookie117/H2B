"""Errores del dominio. El mensaje es el que se le enseña al personal tal cual."""


class HistorialError(Exception):
    pass


class ProductoNoExiste(HistorialError):
    pass
