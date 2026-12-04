"""Candado de lectura consistente (E2-2).

El corte no puede depender del reloj del contenedor: una transacción lenta
confirma *después* de otra más nueva y su marca queda por debajo del máximo
(``TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo``). Por eso la extracción
pausa brevemente las escrituras y toma el corte dentro de esa pausa:

    BEGIN                 (autocommit = false)
    LOCK TABLE "Cita", "Profesional", "Servicio", "Clinica", "Especialidad"
              IN SHARE MODE           -- bloquea escritores, deja leer
    SELECT clock_timestamp()          -- extremo superior ya definitivo
    ...lecturas de Spark...
    ROLLBACK                          -- libera el candado

El candado cubre también las tablas de dimensiones: la foto de un lote y su
corte son del mismo instante (m-04). Se toma en una única conexión JDBC (la
del driver de Spark), así no hace falta un cliente PostgreSQL extra. Las
lecturas de Spark abren sus propias conexiones y no se bloquean: SHARE solo
estorba a los escritores.

Si el proceso muere, la conexión muere y el candado se libera con ella.
"""

from __future__ import annotations

from datetime import datetime

from ..comun.spark import DRIVER_JDBC, credenciales, jdbc_url

SQL_CANDADO = (
    'LOCK TABLE "Cita", "Profesional", "Servicio", "Clinica", "Especialidad" '
    "IN SHARE MODE"
)
SQL_AHORA = "SELECT clock_timestamp()"


class CandadoNoDisponible(Exception):
    """No se pudo tomar el candado o no hay reloj de la base."""


class CandadoCitas:
    """Contexto que mantiene ``SHARE`` sobre "Cita" y expone ``hasta``."""

    def __init__(self, conexion) -> None:
        self._conexion = conexion
        self.hasta = None

    def __enter__(self) -> "CandadoCitas":
        try:
            self._conexion.autocommit = False
        except AttributeError:  # doble de prueba
            pass
        self._ejecutar(SQL_CANDADO)
        self.hasta = self._ahora()
        return self

    def __exit__(self, tipo, valor, traza) -> bool:
        self._conexion.rollback()
        return False

    def _ejecutar(self, sql: str) -> None:
        cursor = self._conexion.cursor()
        try:
            cursor.execute(sql)
        finally:
            cursor.close()

    def _ahora(self):
        cursor = self._conexion.cursor()
        try:
            cursor.execute(SQL_AHORA)
            fila = cursor.fetchone()
        finally:
            cursor.close()
        if not fila or fila[0] is None:
            raise CandadoNoDisponible("la base no devolvió la hora del corte")
        marca = fila[0]
        if marca.tzinfo is None:
            raise CandadoNoDisponible("hora del corte sin zona horaria")
        return marca


def conexion_jdbc(spark, dsn: str):
    """Conexión JDBC sobre la JVM de Spark (una sesión real, con transacción)."""
    jvm = spark._jvm
    jvm.java.lang.Class.forName(DRIVER_JDBC)
    propiedades = jvm.java.util.Properties()
    usuario, clave = credenciales(dsn)
    propiedades.setProperty("user", usuario)
    propiedades.setProperty("password", clave)
    propiedades.setProperty("driver", DRIVER_JDBC)
    conexion = jvm.java.sql.DriverManager.getConnection(jdbc_url(dsn), propiedades)
    return ConexionJdbc(conexion)


class ConexionJdbc:
    """Adaptador mínimo de ``java.sql.Connection`` con la forma que usa el candado."""

    def __init__(self, conexion) -> None:
        self._conexion = conexion

    @property
    def autocommit(self) -> bool:
        return bool(self._conexion.getAutoCommit())

    @autocommit.setter
    def autocommit(self, valor: bool) -> None:
        self._conexion.setAutoCommit(bool(valor))

    def cursor(self):
        return _CursorJdbc(self._conexion.createStatement())

    def rollback(self) -> None:
        self._conexion.rollback()

    def cerrar(self) -> None:
        self._conexion.close()


class _CursorJdbc:
    def __init__(self, sentencia) -> None:
        self._sentencia = sentencia
        self._resultado = None

    def execute(self, sql: str) -> None:
        # LOCK no devuelve filas: executeQuery falla con "No results were returned".
        if self._sentencia.execute(sql):
            self._resultado = self._sentencia.getResultSet()
        else:
            self._resultado = None

    def fetchone(self):
        if self._resultado is None or not self._resultado.next():
            return None
        # getString conserva el desplazamiento que manda PostgreSQL; getTimestamp
        # lo reinterpretaría con la zona de la JVM.
        return (datetime.fromisoformat(self._resultado.getString(1)),)

    def close(self) -> None:
        if self._resultado is not None:
            self._resultado.close()
        self._sentencia.close()
