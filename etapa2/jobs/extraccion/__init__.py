"""Extractor por lotes del OLTP y su punto de control (E2-1 a E2-3).

``corte`` fija la ventana, ``candado`` la vuelve consistente, ``lote`` escribe
los Parquet con manifiesto y ``punto`` avanza el cursor. Todos se prueban sin
Spark salvo la escritura física, que se demuestra con la pila arriba.
"""
