"""E2-7/CA1: DDL externo, particiones y consulta por nombre en sesión nueva."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_procesar as proc
import test_transformacion as base

from jobs.catalogo import registrar
from jobs.comun import spark as spark_comun
from jobs.comun.volumenes import Rutas

_OMITIR = base._MOTIVO_SKIP


class DdlDelCatalogo(unittest.TestCase):
    def setUp(self):
        self.rutas = Rutas(
            raw=Path("raw"), warehouse=Path("warehouse"), estado=Path("estado")
        )

    def test_E2_7_ddl_externo_completo_e_idempotente(self):
        sql = " ".join(registrar.sentencias("01_metastore.sql", self.rutas))
        self.assertIn("CREATE DATABASE IF NOT EXISTS analitica", sql)
        self.assertEqual(
            sql.count("CREATE EXTERNAL TABLE IF NOT EXISTS"), len(registrar.TABLAS)
        )
        for tabla in registrar.TABLAS:
            self.assertIn(f"analitica.{tabla}", sql)
        self.assertIn("STORED AS PARQUET", sql)
        self.assertIn("PARTITIONED BY (anio int, mes int)", sql)
        # La LOCATION del DDL usa "/" siempre; str(Path) en Windows daría "\".
        self.assertIn((self.rutas.warehouse / "hecho_cita").as_posix(), sql)

        particiones = " ".join(
            registrar.sentencias("02_particiones.sql", self.rutas)
        )
        self.assertIn(
            "MSCK REPAIR TABLE analitica.hecho_cita SYNC PARTITIONS", particiones
        )


@unittest.skipUnless(not _OMITIR, f"omitido: {', '.join(_OMITIR)}")
class CatalogoHiveSpark(unittest.TestCase):
    def test_E2_7_consulta_en_sesion_nueva_tras_reiniciar(self):
        from jobs.publicacion import publicar
        from jobs.transformacion import procesar

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            raiz = Path(temporal)
            rutas = Rutas(
                raw=raiz / "raw",
                warehouse=raiz / "warehouse",
                estado=raiz / "estado",
            )
            datos = spark_comun.sesion_prueba("catalogo-datos")
            try:
                historico, incremental = proc._escribir_dos_lotes(datos, rutas)
                procesar.procesar_lote(historico, rutas, datos)
                publicar.publicar_lote(historico, rutas, datos)
                procesar.procesar_lote(incremental, rutas, datos)
                publicar.publicar_lote(incremental, rutas, datos)
            finally:
                datos.stop()

            # Catálogo local: sin esto, HIVE_METASTORE_URI (I-1) gana y la
            # sesión cae en el Metastore compartido, no en el Derby temporal.
            with mock.patch.dict(
                os.environ,
                {"ETL_METASTORE_DIR": str(raiz / "metastore"), "HIVE_METASTORE_URI": ""},
            ):
                primera = spark_comun.sesion_desde_warehouse(
                    rutas.warehouse, "catalogo-1"
                )
                try:
                    resultado = registrar.registrar(rutas, primera)
                    self.assertEqual(resultado.particiones, 2)
                    self.assertEqual(
                        primera.sql(
                            "SELECT count(*) AS n FROM analitica.hecho_cita"
                        ).first().n,
                        13,
                    )
                    self.assertEqual(
                        primera.sql(
                            "SELECT count(*) AS n FROM analitica.dim_fecha"
                        ).first().n,
                        1461,
                    )
                    self.assertEqual(
                        primera.sql(
                            "SELECT count(*) AS n FROM analitica.ultima_carga"
                        ).first().n,
                        1,
                    )
                finally:
                    primera.stop()

                segunda = spark_comun.sesion_desde_warehouse(
                    rutas.warehouse, "catalogo-2"
                )
                try:
                    self.assertEqual(
                        segunda.sql(
                            "SELECT count(*) AS n FROM analitica.hecho_cita"
                        ).first().n,
                        13,
                    )
                    self.assertEqual(
                        segunda.sql(
                            "SELECT count(*) AS n FROM analitica.dim_profesional"
                        ).first().n,
                        5,
                    )
                    self.assertEqual(
                        segunda.sql(
                            "SHOW PARTITIONS analitica.hecho_cita"
                        ).count(),
                        2,
                    )

                    noviembre = (
                        rutas.warehouse / "hecho_cita" / "anio=2026" / "mes=11"
                    )
                    shutil.rmtree(noviembre)
                    registrar.registrar_particiones(segunda, rutas, [(2026, 11)])
                    self.assertEqual(
                        segunda.sql(
                            "SHOW PARTITIONS analitica.hecho_cita"
                        ).count(),
                        1,
                    )
                    shutil.rmtree(
                        rutas.warehouse / "hecho_cita" / "anio=2026" / "mes=10"
                    )
                    sincronizado = registrar.registrar(rutas, segunda)
                    self.assertEqual(sincronizado.particiones, 0)
                    self.assertEqual(
                        segunda.sql(
                            "SHOW PARTITIONS analitica.hecho_cita"
                        ).count(),
                        0,
                    )
                finally:
                    segunda.stop()

    def test_E2_7_ddl_corrige_location_previa_de_fixture(self):
        """I-02: `CREATE IF NOT EXISTS` no basta si la tabla apunta a otra ruta."""
        from jobs.publicacion import publicar
        from jobs.transformacion import procesar

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            raiz = Path(temporal)
            rutas = Rutas(
                raw=raiz / "raw",
                warehouse=raiz / "warehouse",
                estado=raiz / "estado",
            )
            datos = spark_comun.sesion_prueba("catalogo-location")
            try:
                historico, _ = proc._escribir_dos_lotes(datos, rutas)
                procesar.procesar_lote(historico, rutas, datos)
                publicar.publicar_lote(historico, rutas, datos)
            finally:
                datos.stop()

            with mock.patch.dict(
                os.environ,
                {"ETL_METASTORE_DIR": str(raiz / "metastore"), "HIVE_METASTORE_URI": ""},
            ):
                spark = spark_comun.sesion_desde_warehouse(
                    rutas.warehouse, "catalogo-location-1"
                )
                try:
                    ajeno = Rutas(
                        raw=raiz / "raw",
                        warehouse=raiz / "layout-fixture",
                        estado=raiz / "estado",
                    )
                    for tabla in registrar.TABLAS:
                        (ajeno.warehouse / tabla).mkdir(parents=True, exist_ok=True)
                    registrar.aplicar_ddl(spark, ajeno)
                    self.assertIn(
                        str(ajeno.warehouse / "hecho_cita"),
                        spark.sql("SHOW CREATE TABLE analitica.hecho_cita").first()[0],
                    )

                    registrar.registrar(rutas, spark)
                    ddl = spark.sql("SHOW CREATE TABLE analitica.hecho_cita").first()[0]
                    self.assertIn(str(rutas.warehouse / "hecho_cita"), ddl)
                    self.assertNotIn(str(ajeno.warehouse / "hecho_cita"), ddl)
                finally:
                    spark.stop()


if __name__ == "__main__":
    unittest.main()
