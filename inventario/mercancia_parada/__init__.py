"""
Mercancía parada: productos con piezas en existencia que no se vendieron
en un periodo. Lo usan las dueñas en su dashboard para ver "de qué tengo
mucho" (ej. una decoración con 1127 piezas que nunca salió a piso).

Capas (mismo arreglo que caja_chica):
  domain/          reglas puras: periodo válido, qué es un producto nuevo,
                   quién puede ver esto. Sin Django.
  application/     el caso de uso y los puertos que necesita.
  infrastructure/  el repositorio con el ORM y la raíz de composición.
  api.py           HTTP delgado: traduce la petición al caso de uso y el
                   resultado a JSON.
"""
