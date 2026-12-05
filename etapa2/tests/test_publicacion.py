"""E2-8/CA4: publicación recuperable, idempotente y por partición."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import oraculo as o
import test_procesar as proc
import test_transformacion as base

from jobs.comun.volumenes import Rutas
from jobs.publicacion import registro

_OMITIR = base._MOTIVO_SKIP


def _lineas_json(ruta: Path) -> list[dict]:
    with ruta.open(encoding="utf-8") as archivo:
        return [json.loads(linea) for linea in archivo if linea.strip()]


@unittest.skipUnless(not _OMITIR, f"omitido: {', '.join(_OMITIR)}")
class PublicacionSpark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from jobs.comun.spark import sesion_prueba
        from jobs.indicadores import verificar
        from jobs.publicacion import staging
        from jobs.transformacion import procesar

        cls.spark = sesion_prueba("medicitas-publicacion")
        cls.staging = staging
        cls.procesar = procesar
        cls.verificar = verificar

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory(dir=ETAPA2)
        self.addCleanup(self.temporal.cleanup)
        raiz = Path(self.temporal.name)
        self.rutas = Rutas(
            raw=raiz / "raw",
            warehouse=raiz / "warehouse",
            estado=raiz / "estado",
        )

    def _publicar(self, lote_id: str, dry_run: bool = False):
        from jobs.publicacion import publicar

        return publicar.publicar_lote(
            lote_id, self.rutas, self.spark, dry_run=dry_run
        )

    def _visible(self):
        return self.spark.read.parquet(str(self.rutas.warehouse / "hecho_cita"))

    def _preparado(self, lote_id: str) -> Path:
        return proc._preparado(self.rutas, lote_id)

    def _escribir_preparado(
        self,
        lote_id: str,
        hechos,
        dims_origen: Path,
        meta: dict,
    ) -> Path:
        raiz = self._preparado(lote_id)
        if raiz.exists():
            shutil.rmtree(raiz)
        raiz.mkdir(parents=True)
        estable = self.spark.createDataFrame(hechos.collect(), schema=hechos.schema)
        estable.write.mode("overwrite").parquet(str(raiz / "hechos"))
        for nombre in self.staging.DIMS:
            shutil.copytree(dims_origen / nombre, raiz / nombre)
        with (raiz / "_PREPARADO.json").open("w", encoding="utf-8", newline="\n") as f:
            json.dump({"loteId": lote_id, **meta}, f, ensure_ascii=False, indent=2)
            f.write("\n")
        return raiz

    def _vistas_publicadas(self) -> None:
        for nombre in ("hecho_cita", *self.staging.DIMS):
            self.spark.read.parquet(
                str(self.rutas.warehouse / nombre)
            ).createOrReplaceTempView(nombre)

    def test_E2_8_publicacion_completa_repetible_y_conciliada(self):
        historico, incremental = proc._escribir_dos_lotes(self.spark, self.rutas)
        self.assertEqual(
            self.procesar.procesar_lote(
                historico, self.rutas, self.spark
            ).aplicadas,
            11,
        )
        primera = self._publicar(historico)
        self.assertEqual((primera.aplicadas, primera.particiones), (11, 2))
        self.assertFalse((self.rutas.estado / registro.PENDIENTE).exists())
        self.assertEqual(self._visible().count(), 11)
        self.assertEqual(
            self.spark.read.parquet(
                str(self.rutas.warehouse / "dim_profesional")
            ).count(),
            4,
        )
        ultima = self.spark.read.parquet(
            str(self.rutas.warehouse / "ultima_carga")
        ).first()
        self.assertEqual(ultima.lote_id, historico)
        self.assertEqual((ultima.leidas, ultima.aplicadas), (11, 11))
        self.assertEqual(registro.leer_generacion(self.rutas)["generacion"], 1)
        eventos = _lineas_json(self.rutas.estado / registro.EVENTOS)
        self.assertEqual(
            [evento["evento"] for evento in eventos].count("completa"), 2
        )
        self.assertIn("finalizada", {evento["evento"] for evento in eventos})

        self.assertEqual(
            self.procesar.procesar_lote(
                incremental, self.rutas, self.spark
            ).aplicadas,
            10,
        )
        segunda = self._publicar(incremental)
        self.assertEqual((segunda.aplicadas, segunda.particiones), (10, 2))
        visible = self._visible()
        self.assertEqual(visible.count(), 13)
        self.assertEqual(
            visible.select("clinica_id", "cita_id").distinct().count(), 13
        )
        self.assertEqual(
            self.spark.read.parquet(
                str(self.rutas.warehouse / "dim_profesional")
            )
            .filter("profesional_id = 'p2'")
            .count(),
            2,
        )
        self.assertEqual(registro.leer_generacion(self.rutas)["generacion"], 2)
        self.assertEqual(
            registro.lotes_aplicados(self.rutas), {historico, incremental}
        )

        carga_anterior = self.spark.read.parquet(
            str(self.rutas.warehouse / "ultima_carga")
        ).first().completado_en
        eventos_anteriores = len(_lineas_json(self.rutas.estado / registro.EVENTOS))
        repetida = self._publicar(incremental)
        self.assertEqual((repetida.aplicadas, repetida.particiones), (10, 2))
        self.assertEqual(self._visible().count(), 13)
        self.assertEqual(registro.leer_generacion(self.rutas)["generacion"], 2)
        self.assertEqual(
            registro.lotes_aplicados(self.rutas), {historico, incremental}
        )
        self.assertEqual(
            self.spark.read.parquet(
                str(self.rutas.warehouse / "ultima_carga")
            ).first().completado_en,
            carga_anterior,
        )
        self.assertEqual(
            len(_lineas_json(self.rutas.estado / registro.EVENTOS)),
            eventos_anteriores,
        )

        self._vistas_publicadas()
        codigo, fallos = self.verificar.conciliar(self.spark, o.esperado())
        self.assertEqual(codigo, 0, fallos)

    def test_E2_8_cambio_de_particion_conserva_ajenas(self):
        historico, _ = proc._escribir_dos_lotes(self.spark, self.rutas)
        self.procesar.procesar_lote(historico, self.rutas, self.spark)
        self._publicar(historico)

        visible = self._visible()
        original = visible.filter("cita_id = 'c01'").first().asDict()
        ajena = dict(
            original,
            cita_id="ajena",
            cita_sk="ajena-sk",
            cita_origen_id=None,
            version_aplicada=1,
            estado="reservada",
        )
        proc._fixture_visible(
            self.spark,
            self.rutas,
            self.spark.createDataFrame([ajena], schema=visible.schema),
        )
        self.assertEqual(self._visible().count(), 12)

        origen = self._preparado(historico)
        hechos = self.spark.read.parquet(str(origen / "hechos"))
        fila = hechos.filter("cita_id = 'c01'").first().asDict()
        nuevo_inicio = datetime(2026, 12, 15, 16, 0)
        fila.update(
            inicio=nuevo_inicio,
            anio=2026,
            mes=12,
            fecha_atencion_sk=20261215,
            version_aplicada=fila["version_aplicada"] + 1,
            horas_anticipacion=(
                nuevo_inicio - fila["creado_en"]
            ).total_seconds()
            / 3600.0,
        )
        self._escribir_preparado(
            "cambio",
            self.spark.createDataFrame([fila], schema=hechos.schema),
            origen,
            {
                "leidas": 1,
                "validas": 1,
                "rechazadas": 0,
                "aplicadas": 1,
                "particiones": 2,
            },
        )
        octubre_visible = (
            self.rutas.warehouse / "hecho_cita" / "anio=2026" / "mes=10"
        )
        respaldo = octubre_visible.with_name(".mes=10.anterior-interrumpido")
        # Corte entre el rename de la partición original y el de su reemplazo.
        os.replace(octubre_visible, respaldo)
        resultado = self._publicar("cambio")
        self.assertEqual((resultado.aplicadas, resultado.particiones), (1, 2))
        self.assertFalse(respaldo.exists())

        visible = self._visible()
        self.assertEqual(visible.count(), 12)
        por_cita = {fila.cita_id: fila for fila in visible.collect()}
        self.assertIn("ajena", por_cita)
        self.assertEqual(por_cita["c01"].mes, 12)
        self.assertEqual(
            por_cita["c01"].version_aplicada, original["version_aplicada"] + 1
        )

        octubre = self.spark.read.parquet(
            str(self.rutas.warehouse / "hecho_cita" / "anio=2026" / "mes=10")
        )
        self.assertEqual(octubre.filter("cita_id = 'c01'").count(), 0)
        self.assertEqual(octubre.filter("cita_id = 'ajena'").count(), 1)
        diciembre = self.spark.read.parquet(
            str(self.rutas.warehouse / "hecho_cita" / "anio=2026" / "mes=12")
        )
        self.assertEqual(diciembre.filter("cita_id = 'c01'").count(), 1)

    def test_E2_8_publicacion_interrumpida_bloquea_y_reintenta(self):
        historico, incremental = proc._escribir_dos_lotes(self.spark, self.rutas)
        self.procesar.procesar_lote(historico, self.rutas, self.spark)
        self._publicar(historico)
        self.procesar.procesar_lote(incremental, self.rutas, self.spark)

        original = self.staging.aplicar_particiones

        def falla(raiz, warehouse, particiones, al_completar=None):
            if particiones:
                original(raiz, warehouse, particiones[:1], al_completar)
            raise OSError("corte simulado después de una partición")

        with mock.patch.object(
            self.staging, "aplicar_particiones", side_effect=falla
        ):
            with self.assertRaises(OSError):
                self._publicar(incremental)
        self.assertTrue((self.rutas.estado / registro.PENDIENTE).is_file())
        estado = self.spark.read.parquet(
            str(self.rutas.warehouse / "estado_publicacion")
        )
        self.assertEqual(estado.first().estado, "pendiente")
        estado.createOrReplaceTempView("_estado_publicacion_test")
        visibles = self.spark.sql(
            "SELECT count(*) AS n FROM _estado_publicacion_test "
            "WHERE estado = 'completo'"
        ).first().n
        self.assertEqual(visibles, 0)

        with mock.patch.dict(
            os.environ, {"ETL_ESTADO_DIR": str(self.rutas.estado)}
        ):
            with contextlib.redirect_stdout(io.StringIO()) as capturada:
                with self.assertRaises(SystemExit) as bloqueo:
                    self.verificar.main(
                        [
                            "--warehouse",
                            str(self.rutas.warehouse),
                            "--esperado",
                            str(ETAPA2 / "control" / "esperado.json"),
                        ]
                    )
        self.assertEqual(bloqueo.exception.code, 3)
        self.assertIn("publicación pendiente", capturada.getvalue())

        reintento = self._publicar(incremental)
        self.assertEqual((reintento.aplicadas, reintento.particiones), (10, 2))
        self.assertFalse((self.rutas.estado / registro.PENDIENTE).exists())
        self.assertEqual(
            self.spark.read.parquet(
                str(self.rutas.warehouse / "estado_publicacion")
            ).first().estado,
            "completo",
        )
        visible = self._visible()
        self.assertEqual(visible.count(), 13)
        self.assertEqual(
            visible.select("clinica_id", "cita_id").distinct().count(), 13
        )
        eventos = _lineas_json(self.rutas.estado / registro.EVENTOS)
        self.assertGreaterEqual(
            [evento["evento"] for evento in eventos].count("completa"), 2
        )
        self.assertEqual(
            [
                evento["evento"]
                for evento in eventos
                if evento.get("lote") == incremental
            ].count("finalizada"),
            1,
        )
        self.assertEqual(registro.leer_generacion(self.rutas)["generacion"], 2)
        self.assertIn(
            incremental, registro.lotes_aplicados(self.rutas)
        )

    def test_E2_8_kill9_real_deja_pendiente_y_el_reintento_concilia(self):
        """CA4 sin simulación: SIGKILL al proceso publicador a mitad de camino."""
        historico, incremental = proc._escribir_dos_lotes(self.spark, self.rutas)
        self.procesar.procesar_lote(historico, self.rutas, self.spark)
        self._publicar(historico)
        self.procesar.procesar_lote(incremental, self.rutas, self.spark)

        entorno = os.environ.copy()
        entorno.update(
            ETL_RAW_DIR=str(self.rutas.raw),
            ETL_WAREHOUSE_DIR=str(self.rutas.warehouse),
            ETL_ESTADO_DIR=str(self.rutas.estado),
            HIVE_METASTORE_URI="",
        )
        marcador = self.rutas.estado / registro.PENDIENTE
        registro_salida = Path(self.temporal.name) / "kill9.log"
        with registro_salida.open("wb") as salida:
            proceso = subprocess.Popen(
                [sys.executable, "-m", "jobs.publicacion.publicar",
                 "--lote", incremental],
                cwd=str(ETAPA2), env=entorno,
                stdout=salida, stderr=subprocess.STDOUT,
            )
            try:
                limite = time.time() + 600
                while not marcador.exists():
                    if proceso.poll() is not None:
                        detalle = registro_salida.read_text(
                            encoding="utf-8", errors="replace"
                        )[-2000:]
                        self.fail(
                            "el publicador terminó antes de escribir el "
                            f"marcador pendiente (salió {proceso.returncode}): "
                            f"{detalle}"
                        )
                    if time.time() > limite:
                        self.fail("el marcador pendiente nunca apareció")
                    time.sleep(0.05)
                proceso.kill()
                codigo = proceso.wait(timeout=120)
            finally:
                if proceso.poll() is None:
                    proceso.kill()
        self.assertEqual(codigo, -9, "el proceso no murió por SIGKILL")
        self.assertTrue(marcador.is_file())

        with mock.patch.dict(
            os.environ, {"ETL_ESTADO_DIR": str(self.rutas.estado)}
        ):
            with contextlib.redirect_stdout(io.StringIO()) as capturada:
                with self.assertRaises(SystemExit) as bloqueo:
                    self.verificar.main(
                        [
                            "--warehouse",
                            str(self.rutas.warehouse),
                            "--esperado",
                            str(ETAPA2 / "control" / "esperado.json"),
                        ]
                    )
        self.assertEqual(bloqueo.exception.code, 3)
        self.assertIn("publicación pendiente", capturada.getvalue())

        reintento = self._publicar(incremental)
        self.assertEqual((reintento.aplicadas, reintento.particiones), (10, 2))
        self.assertFalse(marcador.exists())
        visible = self._visible()
        self.assertEqual(visible.count(), 13)
        self.assertEqual(
            visible.select("clinica_id", "cita_id").distinct().count(), 13
        )

    def test_E0_4_cli_dry_run_y_rechazo_sin_cambios(self):
        from pyspark.sql import functions as F

        historico, _ = proc._escribir_dos_lotes(self.spark, self.rutas)
        self.procesar.procesar_lote(historico, self.rutas, self.spark)
        entorno = os.environ.copy()
        entorno.update(
            ETL_RAW_DIR=str(self.rutas.raw),
            ETL_WAREHOUSE_DIR=str(self.rutas.warehouse),
            ETL_ESTADO_DIR=str(self.rutas.estado),
        )

        def ejecutar(lote_id: str, *extra: str):
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "jobs.publicacion.publicar",
                    "--lote",
                    lote_id,
                    *extra,
                ],
                cwd=ETAPA2,
                env=entorno,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )

        seco = ejecutar(historico, "--dry-run")
        self.assertEqual(seco.returncode, 0, seco.stderr)
        self.assertEqual(len(seco.stdout.strip().splitlines()), 1, seco.stdout)
        salida_seca = json.loads(seco.stdout)
        self.assertEqual(salida_seca["unidad"], "publicacion")
        self.assertEqual(salida_seca["estado"], "ok")
        self.assertEqual(salida_seca["aplicadas"], 0)
        self.assertGreater(salida_seca["particiones"], 0)
        self.assertFalse((self.rutas.estado / registro.PENDIENTE).exists())
        self.assertFalse((self.rutas.warehouse / "hecho_cita").exists())
        self.assertFalse((self.rutas.estado / registro.GENERACION).exists())

        roto = self._preparado("roto")
        shutil.copytree(self._preparado(historico), roto)
        hechos = self.spark.read.parquet(str(roto / "hechos"))
        duplicado = hechos.limit(1).withColumn("cita_sk", F.lit("duplicada"))
        estable = self.spark.createDataFrame(
            hechos.unionByName(duplicado).collect(), schema=hechos.schema
        )
        estable.write.mode("overwrite").parquet(str(roto / "hechos"))
        with (roto / "_PREPARADO.json").open("w", encoding="utf-8", newline="\n") as f:
            json.dump(
                {
                    "loteId": "roto",
                    "leidas": 12,
                    "validas": 12,
                    "rechazadas": 0,
                    "aplicadas": 12,
                    "particiones": 2,
                },
                f,
                ensure_ascii=False,
            )
            f.write("\n")

        rechazo = ejecutar("roto")
        self.assertEqual(rechazo.returncode, 2, rechazo.stderr)
        self.assertEqual(len(rechazo.stdout.strip().splitlines()), 1, rechazo.stdout)
        self.assertEqual(json.loads(rechazo.stdout)["estado"], "validacion")
        self.assertFalse((self.rutas.estado / registro.PENDIENTE).exists())
        self.assertFalse((self.rutas.warehouse / "hecho_cita").exists())

        referencia = self._preparado("referencia-rota")
        shutil.copytree(self._preparado(historico), referencia)
        hechos = self.spark.read.parquet(str(referencia / "hechos"))
        filas = [fila.asDict() for fila in hechos.collect()]
        filas[0]["clinica_sk"] = "0000000000000000"
        estable = self.spark.createDataFrame(filas, schema=hechos.schema)
        estable.write.mode("overwrite").parquet(str(referencia / "hechos"))
        with (
            referencia / "_PREPARADO.json"
        ).open("w", encoding="utf-8", newline="\n") as f:
            json.dump(
                {
                    "loteId": "referencia-rota",
                    "leidas": 11,
                    "validas": 11,
                    "rechazadas": 0,
                    "aplicadas": 11,
                    "particiones": 2,
                },
                f,
                ensure_ascii=False,
            )
            f.write("\n")
        with self.assertRaises(self.staging.PreparadoInvalido):
            self._publicar("referencia-rota")
        self.assertFalse((self.rutas.estado / registro.PENDIENTE).exists())


if __name__ == "__main__":
    unittest.main()
