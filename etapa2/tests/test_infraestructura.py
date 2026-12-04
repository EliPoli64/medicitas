"""E2-11 y E2-7: metastore y HiveServer2 de Spark.

Lo habilita ``E2_INFRA=1`` (scripts/etapa2-test). En el gate del host se omite.
La sonda Spark corre en un proceso aparte para no reutilizar un SparkContext parado.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_INFRA = os.environ.get("E2_INFRA") == "1"
_METASTORE = os.environ.get("E2_METASTORE_HOST", "hive-metastore")
_THRIFT = os.environ.get("E2_THRIFT_HOST", "spark-thrift")
_BASE = "probe_e2_11"
_SONDA = "probe_e2_7"
_SERVICIOS = ("metastore-db", "hive-metastore")
_CONEXION = (
    "Connection refused",
    "Could not open client transport",
    "Could not establish connection",
    "TTransportException",
)


def _sesion():
    from pyspark.sql import SparkSession

    return (
        SparkSession.builder.appName("e2-11")
        .master("local[1]")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.sql.warehouse.dir", "/tmp/e2-11-warehouse")
        .config("spark.hadoop.hive.metastore.uris", f"thrift://{_METASTORE}:9083")
        .config("hive.metastore.uris", f"thrift://{_METASTORE}:9083")
        .config("spark.hadoop.hive.metastore.client.socket.timeout", "20s")
        .enableHiveSupport()
        .getOrCreate()
    )


def _nombres(spark) -> list[str]:
    nombres = []
    for fila in spark.sql("SHOW DATABASES").collect():
        datos = fila.asDict()
        nombres.append(datos.get("namespace") or datos.get("databaseName") or next(iter(datos.values())))
    return nombres


def _escribir_sonda() -> None:
    from pyspark.sql import SparkSession
    from pyspark.sql.types import IntegerType, StructField, StructType

    spark = (
        SparkSession.builder.appName("e2-7-datos")
        .master("local[1]")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")
        .getOrCreate()
    )
    try:
        spark.createDataFrame(
            [(7,)], StructType([StructField("valor", IntegerType())])
        ).write.mode("overwrite").parquet(f"/data/warehouse/{_SONDA}")
    finally:
        spark.stop()


def _lotes_control() -> None:
    """Lotes crudos del control con el mismo mecanismo que test_procesar."""
    tests = Path(__file__).resolve().parent
    for ruta in (str(tests.parent), str(tests)):
        if ruta not in sys.path:
            sys.path.insert(0, ruta)
    import test_procesar as tp

    from jobs.comun.spark import sesion
    from jobs.comun.volumenes import Rutas

    rutas = Rutas.desde_entorno()
    rutas.preparar()
    spark = sesion("e2-6-lotes-control")
    try:
        tp._escribir_dos_lotes(spark, rutas)
    finally:
        spark.stop()


def _base_ca2() -> None:
    """Datos base de clinica-norte para que CA2 cree sus propias citas.

    Antes la prueba consumía las citas `reservada` del seed (un conjunto
    finito: cada corrida cancelaba/reprogramaba dos y el pozo se secó).
    Crearlas por la API es, además, lo que CA2 pide: «crear … desde la API».
    """
    if str(Path(__file__).resolve().parents[1]) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from jobs.comun import spark as spark_comun

    clinica = (
        '(SELECT "id" FROM public."Clinica" '
        "WHERE \"identificador\" = 'clinica-norte')"
    )
    spark = spark_comun.sesion("ca2-base")
    try:
        def ids(tabla: str, extra: str = "") -> list[str]:
            filas = spark_comun.leer_jdbc(
                spark,
                os.environ["ETL_DB_DSN"],
                f'SELECT "id" FROM public."{tabla}" '
                f'WHERE "clinicaId" = {clinica} {extra} LIMIT 4',
                tabla.lower(),
            ).collect()
            return [str(f["id"]) for f in filas]

        # Sin Paciente: el rol ETL no puede leer esa tabla (E2-10); el
        # paciente del recorrido se descubre por la API (GET /pacientes).
        # Ojo: las consultas hablan el contrato E0-1 — "Servicio"."activo"
        # no está en los privilegios por columna de la migración 11.
        print(json.dumps({
            "profesional_ids": ids("Profesional", 'AND "activo"'),
            "servicio_ids": ids("Servicio"),
        }))
    finally:
        spark.stop()


def _cli(accion: str) -> None:
    # Derby embebido caería en el cwd; /tmp no es el repo montado.
    os.chdir("/tmp")
    if accion == "datos":
        _escribir_sonda()
        return
    if accion == "lotes-control":
        _lotes_control()
        return
    if accion == "base-ca2":
        _base_ca2()
        return
    spark = _sesion()
    try:
        if accion == "crear":
            spark.sql(
                f"CREATE DATABASE IF NOT EXISTS {_BASE} LOCATION '/tmp/{_BASE}'"
            )
        elif accion == "existe":
            nombres = _nombres(spark)
            if _BASE not in nombres:
                raise SystemExit(f"falta {_BASE}: {nombres}")
        else:
            raise SystemExit(f"acción desconocida: {accion}")
    finally:
        spark.stop()


class _Docker:
    """API de Docker por el socket (el contenedor spark no trae el CLI)."""

    def __init__(self) -> None:
        self._proyecto = self._proyecto_propio()

    def _req(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        import http.client

        class _Unix(http.client.HTTPConnection):
            def connect(self):  # noqa: ANN201
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(30)
                s.connect("/var/run/docker.sock")
                self.sock = s

        conn = _Unix("localhost")
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            if resp.status >= 300:
                raise RuntimeError(f"docker {method} {path} -> {resp.status} {data[:300]!r}")
            return data
        finally:
            conn.close()

    def _proyecto_propio(self) -> str:
        info = json.loads(self._req("GET", f"/containers/{socket.gethostname()}/json"))
        return info["Config"]["Labels"]["com.docker.compose.project"]

    def _id(self, servicio: str) -> str:
        filtros = urllib.parse.quote(
            json.dumps(
                {
                    "label": [
                        f"com.docker.compose.project={self._proyecto}",
                        f"com.docker.compose.service={servicio}",
                        "com.docker.compose.oneoff=False",
                    ]
                }
            )
        )
        lista = json.loads(self._req("GET", f"/containers/json?all=1&filters={filtros}"))
        if not lista:
            raise RuntimeError(f"no está el servicio {servicio}")
        return lista[0]["Id"]

    def reiniciar(self, servicio: str) -> None:
        self._req("POST", f"/containers/{self._id(servicio)}/restart")

    def sano(self, servicio: str) -> bool:
        info = json.loads(self._req("GET", f"/containers/{self._id(servicio)}/json"))
        salud = (info.get("State") or {}).get("Health") or {}
        return salud.get("Status") == "healthy"

    def ejecutar(self, servicio: str, cmd: list[str], segundos: int = 300) -> tuple[int, str]:
        """Exec con TTY por el socket: el CLI de Docker no está en la imagen spark."""
        creado = json.loads(
            self._req(
                "POST",
                f"/containers/{self._id(servicio)}/exec",
                json.dumps(
                    {"AttachStdout": True, "AttachStderr": True, "Tty": True, "Cmd": cmd}
                ).encode(),
                {"Content-Type": "application/json"},
            )
        )
        cuerpo = json.dumps({"Detach": False, "Tty": True}).encode()
        bruto = self._socket(
            "POST",
            f"/exec/{creado['Id']}/start",
            cuerpo,
            {"Content-Type": "application/json"},
            segundos,
        )
        texto = _cuerpo_http(bruto).decode("utf-8", "replace")
        info = json.loads(self._req("GET", f"/exec/{creado['Id']}/json"))
        codigo = info.get("ExitCode")
        return (1 if codigo is None else codigo), texto

    def _socket(
        self,
        method: str,
        path: str,
        body: bytes,
        headers: dict[str, str],
        segundos: int,
    ) -> bytes:
        cabeceras = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
        peticion = (
            f"{method} {path} HTTP/1.1\r\n"
            "Host: localhost\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"{cabeceras}"
            "Connection: close\r\n\r\n"
        ).encode() + body
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(segundos)
        try:
            s.connect("/var/run/docker.sock")
            s.sendall(peticion)
            trozos = []
            while True:
                bloque = s.recv(65536)
                if not bloque:
                    break
                trozos.append(bloque)
            return b"".join(trozos)
        finally:
            s.close()


def _esperar(pred, segundos: int, mensaje: str) -> None:
    fin = time.time() + segundos
    ultimo = "sin intento"
    while time.time() < fin:
        try:
            if pred():
                return
            ultimo = "aún no"
        except OSError as exc:
            ultimo = str(exc)
        time.sleep(2)
    raise AssertionError(f"{mensaje}: {ultimo}")


def _thrift_abierto() -> bool:
    with socket.create_connection((_METASTORE, 9083), 3):
        return True


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA no está (lo fija scripts/etapa2-test)")
class MetastoreE211(unittest.TestCase):
    """Req: E2-11 — catálogo en Postgres sobrevive al reinicio del metastore."""

    def test_E2_11_metastore_responde_y_persiste_tras_reinicio(self):
        self._probe("crear")
        docker = _Docker()
        for servicio in _SERVICIOS:
            docker.reiniciar(servicio)
        _esperar(lambda: docker.sano("metastore-db"), 90, "metastore-db no quedó sano")
        _esperar(lambda: docker.sano("hive-metastore"), 120, "hive-metastore no quedó sano")
        _esperar(_thrift_abierto, 30, "Thrift 9083 no volvió")
        self._probe("existe")

    def _probe(self, accion: str) -> None:
        script = str(Path(__file__).resolve())
        proc = subprocess.run(
            [sys.executable, script, accion],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            detalle = (proc.stderr or proc.stdout or "").strip()
            self.fail(f"sonda {accion} salió {proc.returncode}: {detalle[-2000:]}")


def _spark_home() -> str:
    import pyspark

    return os.path.dirname(pyspark.__file__)


def _beeline(sql: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["SPARK_HOME"] = _spark_home()
    return subprocess.run(
        [
            os.path.join(_spark_home(), "bin", "beeline"),
            "-u",
            f"jdbc:hive2://{_THRIFT}:10000",
            "--silent=true",
            "--showHeader=false",
            "--outputformat=tsv2",
            "-e",
            sql,
        ],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _campo(salida: str, valor: str) -> bool:
    # beeline deja el prompt en la misma línea: "0: jdbc:hive2://…> 7".
    for linea in salida.splitlines():
        limpia = linea.split(">", 1)[-1]
        if valor in limpia.split():
            return True
    return False


def _contiene(salida: str, valor: str) -> bool:
    """Como ``_campo``, pero para valores con espacios (nombres).

    Beeline puede partir un nombre largo en varias líneas: se une el texto
    limpio (sin el prompt) antes de buscar.
    """
    limpio = " ".join(
        linea.split(">", 1)[-1].strip() for linea in salida.splitlines()
    )
    return valor in limpio


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA no está (lo fija scripts/etapa2-test)")
class ThriftE27(unittest.TestCase):
    """Req: E2-7 — el nombre sigue en una sesión nueva tras reiniciar Thrift."""

    def test_E2_7_thrift_consulta_por_nombre_en_sesion_nueva(self):
        self._probe("datos")
        docker = _Docker()
        _esperar(lambda: docker.sano("spark-thrift"), 180, "spark-thrift no quedó sano")
        # uid 1000 del metastore no puede crear dirs en el warehouse (root:755).
        self._sql(f"CREATE DATABASE IF NOT EXISTS {_SONDA} LOCATION '/tmp/{_SONDA}'")
        self._sql(f"DROP TABLE IF EXISTS {_SONDA}.sonda")
        self._sql(
            f"CREATE EXTERNAL TABLE {_SONDA}.sonda (valor INT) "
            f"STORED AS PARQUET LOCATION '/data/warehouse/{_SONDA}'"
        )
        self.assertIn(_SONDA, self._sql("SHOW DATABASES"))
        self.assertTrue(_campo(self._sql(f"SELECT valor FROM {_SONDA}.sonda"), "7"))
        docker.reiniciar("spark-thrift")
        _esperar(lambda: docker.sano("spark-thrift"), 180, "spark-thrift no quedó sano")
        self.assertIn(_SONDA, self._sql("SHOW DATABASES"))
        self.assertTrue(_campo(self._sql(f"SELECT valor FROM {_SONDA}.sonda"), "7"))

    def _probe(self, accion: str) -> None:
        script = str(Path(__file__).resolve())
        proc = subprocess.run(
            [sys.executable, script, accion],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            detalle = (proc.stderr or proc.stdout or "").strip()
            self.fail(f"sonda {accion} salió {proc.returncode}: {detalle[-2000:]}")

    def _sql(self, sentencia: str, segundos: int = 180) -> str:
        fin = time.time() + segundos
        ultimo = ""
        while True:
            proc = _beeline(sentencia)
            if proc.returncode == 0:
                return proc.stdout or ""
            ultimo = ((proc.stderr or "") + (proc.stdout or ""))[-1500:]
            if not any(marca in ultimo for marca in _CONEXION) or time.time() >= fin:
                self.fail(f"beeline {sentencia[:120]!r} -> {proc.returncode}: {ultimo}")
            time.sleep(3)


_SUPERSET = "http://superset:8088"
_URI_ANALITICA = "hive://hive@spark-thrift:10000/analitica"
_BOOTSTRAP = "/opt/medicitas-superset/bootstrap.sh"


def _cuerpo_http(bruto: bytes) -> bytes:
    marca = bruto.find(b"\r\n\r\n")
    return bruto if marca < 0 else bruto[marca + 4 :]


def _estado(url: str) -> int:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


class _Api:
    """Cliente con cookie de sesión: el POST de test_connection exige CSRF."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())

    def json(
        self,
        method: str,
        url: str,
        payload: dict | None = None,
        token: str | None = None,
        csrf: str | None = None,
    ):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Accept": "application/json", "Referer": _SUPERSET}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if csrf:
            headers["X-CSRFToken"] = csrf
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=180) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw.decode() or "null")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw) if raw else raw
            except json.JSONDecodeError:
                parsed = raw
            return exc.code, parsed


_TABLAS_ANALITICA = (
    "hecho_cita",
    "dim_fecha",
    "dim_clinica",
    "dim_servicio",
    "dim_profesional",
    "ultima_carga",
    "estado_publicacion",
)


def _registrar_catalogo() -> None:
    """Aplica el DDL CR-8 contra el Metastore compartido (no Derby)."""
    env = os.environ.copy()
    env["HIVE_METASTORE_URI"] = f"thrift://{_METASTORE}:9083"
    # Con --particiones no exige hechos publicados (eso lo garantiza el DAG,
    # donde registrar va después de publicar); aquí se prueba el catálogo.
    proc = subprocess.run(
        [sys.executable, "-m", "jobs.catalogo.registrar", "--particiones", "2026-10"],
        check=False, capture_output=True, text=True, env=env, cwd="/opt/etapa2",
    )
    if proc.returncode != 0:
        detalle = ((proc.stderr or "") + (proc.stdout or "")).strip()
        raise AssertionError(f"registrar salió {proc.returncode}: {detalle[-2000:]}")


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA no está (lo fija scripts/etapa2-test)")
class CatalogoCompartidoE27(unittest.TestCase):
    """Req: E2-7/I-1 — el catálogo CR vive en el Metastore compartido, no en la fixture."""

    def test_E2_7_catalogo_compartido_tras_reiniciar(self):
        thrift = ThriftE27(methodName="test_E2_7_thrift_consulta_por_nombre_en_sesion_nueva")
        _esperar(lambda: _Docker().sano("spark-thrift"), 180, "spark-thrift no quedó sano")
        # I-02: las tablas fixture ya existen con otra LOCATION. registrar
        # debe corregirlas sin un DROP manual previo.
        for tabla in _TABLAS_ANALITICA:
            Path(f"/data/warehouse/{tabla}").mkdir(parents=True, exist_ok=True)
        _registrar_catalogo()
        self._comprobar(thrift)
        docker = _Docker()
        for servicio in ("hive-metastore", "spark-thrift"):
            docker.reiniciar(servicio)
        _esperar(lambda: docker.sano("hive-metastore"), 120, "hive-metastore no quedó sano")
        _esperar(lambda: docker.sano("spark-thrift"), 180, "spark-thrift no quedó sano")
        self._comprobar(thrift)
        # Hasta I-2 el warehouse de pruebas sigue siendo la fixture: se deja
        # el entorno como estaba para dashboard/aislamiento.
        proc = subprocess.run(
            [sys.executable, "-m", "jobs.indicadores.publicar_fixture"],
            check=False, capture_output=True, text=True, cwd="/opt/etapa2",
            env={**os.environ, "E2_SOLO_PRUEBAS": "1"},
        )
        if proc.returncode != 0:
            detalle = ((proc.stderr or "") + (proc.stdout or "")).strip()
            self.fail(f"restaurar fixture salió {proc.returncode}: {detalle[-2000:]}")

    def _comprobar(self, thrift: ThriftE27) -> None:
        tablas = thrift._sql("SHOW TABLES IN analitica")
        for tabla in _TABLAS_ANALITICA:
            self.assertIn(tabla, tablas)
        detalle = thrift._sql("DESCRIBE FORMATTED analitica.hecho_cita")
        self.assertIn("/data/warehouse/hecho_cita", detalle)
        self.assertNotIn("/data/warehouse/analitica/hecho_cita", detalle)


class ClavesEjemploRechazadas(unittest.TestCase):
    """I-05: el arranque se niega a crear el admin con la clave de ejemplo."""

    _ETAPA2 = Path(__file__).resolve().parent.parent

    @unittest.skipUnless(__import__("shutil").which("bash"), "omitido: sin bash")
    def test_E2_11_superset_no_arranca_con_clave_ejemplo(self):
        bootstrap = self._ETAPA2 / "superset" / "bootstrap.sh"
        entorno = {**os.environ, "SUPERSET_ADMIN_PASSWORD": "admin"}
        entorno.pop("PERMITIR_CLAVES_EJEMPLO", None)
        proc = subprocess.run(
            ["bash", str(bootstrap)],
            capture_output=True, text=True, env=entorno, timeout=60,
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("PERMITIR_CLAVES_EJEMPLO", proc.stderr)

    @unittest.skipUnless(__import__("shutil").which("bash"), "omitido: sin bash")
    def test_E2_11_con_permiso_explicito_la_guarda_pasa(self):
        if __import__("shutil").which("superset"):
            self.skipTest("superset está instalado: la guarda no es observable así")
        bootstrap = self._ETAPA2 / "superset" / "bootstrap.sh"
        entorno = {
            **os.environ,
            "SUPERSET_ADMIN_PASSWORD": "admin",
            "PERMITIR_CLAVES_EJEMPLO": "1",
        }
        proc = subprocess.run(
            ["bash", str(bootstrap)],
            capture_output=True, text=True, env=entorno, timeout=60,
        )
        # Sin binario superset el script llega al chequeo E0-5 (exit 3):
        # prueba de que la guarda de clave dejó pasar el arranque.
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)

    def test_E2_11_airflow_tambien_rechaza_la_clave_ejemplo(self):
        compose = self._ETAPA2.parent / "docker-compose.yml"
        if not compose.is_file():
            self.skipTest("docker-compose.yml no visible desde este entorno")
        texto = compose.read_text(encoding="utf-8")
        self.assertIn("AIRFLOW_ADMIN_PASSWORD:-admin}\" = \"admin\"", texto)
        self.assertIn("PERMITIR_CLAVES_EJEMPLO", texto)


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA no está (lo fija scripts/etapa2-test)")
class SupersetE211(unittest.TestCase):
    """Req: E2-11 — Superset arranca solo, el bootstrap se puede repetir y habla con Thrift."""

    def test_E2_11_superset_bootstrap_idempotente_y_conectado(self):
        docker = _Docker()
        _esperar(lambda: docker.sano("superset"), 360, "superset no quedó sano")
        for vez in (1, 2):
            codigo, salida = docker.ejecutar("superset", ["bash", _BOOTSTRAP])
            self.assertEqual(codigo, 0, f"bootstrap #{vez} salió {codigo}: {salida[-2000:]}")
        self.assertEqual(_estado(f"{_SUPERSET}/health"), 200)
        usuario = os.environ.get("SUPERSET_ADMIN_USERNAME", "")
        clave = os.environ.get("SUPERSET_ADMIN_PASSWORD", "")
        self.assertTrue(usuario and clave, "faltan SUPERSET_ADMIN_USERNAME/PASSWORD de .env")
        api = _Api()
        estado, sesion = api.json(
            "POST",
            f"{_SUPERSET}/api/v1/security/login",
            {"username": usuario, "password": clave, "provider": "db", "refresh": True},
        )
        self.assertEqual(estado, 200, sesion)
        token = sesion["access_token"]
        estado, listado = api.json(
            "GET",
            f"{_SUPERSET}/api/v1/database/?q=(page:0,page_size:100)",
            token=token,
        )
        self.assertEqual(estado, 200, listado)
        analiticas = [
            fila for fila in listado.get("result", []) if fila.get("database_name") == "analitica"
        ]
        self.assertEqual(len(analiticas), 1, listado)
        estado, csrf = api.json("GET", f"{_SUPERSET}/api/v1/security/csrf_token/", token=token)
        self.assertEqual(estado, 200, csrf)
        estado, prueba = api.json(
            "POST",
            f"{_SUPERSET}/api/v1/database/test_connection/",
            {"database_name": "analitica", "sqlalchemy_uri": _URI_ANALITICA},
            token=token,
            csrf=csrf.get("result"),
        )
        self.assertEqual(estado, 200, prueba)
        self.assertEqual(prueba.get("message"), "OK")


def _job(*args: str) -> dict:
    """Corre un CLI E0-4 y devuelve su línea JSON final (o falla el test)."""
    proc = subprocess.run(
        [sys.executable, "-m", *args],
        check=False, capture_output=True, text=True, cwd="/opt/etapa2",
    )
    salida = (proc.stdout or "").strip()
    if proc.returncode != 0:
        detalle = ((proc.stderr or "") + salida).strip()
        raise AssertionError(f"{args} salió {proc.returncode}: {detalle[-2000:]}")
    return json.loads(salida.splitlines()[-1])


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA no está (lo fija scripts/etapa2-test)")
class CorridaCompletaE26(unittest.TestCase):
    """Req: E2-6/I-2 — pipeline completo: control que concilia y DAG real."""

    def _thrift(self) -> ThriftE27:
        return ThriftE27(
            methodName="test_E2_7_thrift_consulta_por_nombre_en_sesion_nueva"
        )

    def _subproceso(self, accion: str) -> None:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), accion],
            check=False, capture_output=True, text=True,
        )
        if proc.returncode != 0:
            detalle = ((proc.stderr or "") + (proc.stdout or "")).strip()
            self.fail(f"subproceso {accion} salió {proc.returncode}: {detalle[-2000:]}")

    def _reset_universo(self, thrift: ThriftE27) -> None:
        """Warehouse vacío: control y OLTP son universos incompatibles en un
        mismo warehouse (cada lote trae el snapshot de SU origen y publicar
        valida los hechos ya publicados contra esas dimensiones)."""
        import shutil

        for tabla in _TABLAS_ANALITICA:
            thrift._sql(f"DROP TABLE IF EXISTS analitica.{tabla}")
        for nombre in (*_TABLAS_ANALITICA, "_publicacion"):
            carpeta = Path(f"/data/warehouse/{nombre}")
            if carpeta.is_dir():
                shutil.rmtree(carpeta)
        estado_dir = Path("/data/warehouse/_estado")
        if estado_dir.is_dir():
            for hijo in estado_dir.iterdir():
                if hijo.name == "punto_control.json":
                    continue
                if hijo.is_dir():
                    shutil.rmtree(hijo)
                else:
                    hijo.unlink()

    def test_E2_6_corrida_completa_concilia_y_publica(self):
        thrift = self._thrift()
        _esperar(lambda: _Docker().sano("spark-thrift"), 180, "spark-thrift no quedó sano")
        self._reset_universo(thrift)
        self._subproceso("lotes-control")
        for lote in ("historico", "incremental"):
            self.assertEqual(_job("jobs.transformacion.procesar", "--lote", lote)["estado"], "ok")
            self.assertEqual(
                _job("jobs.publicacion.publicar", "--lote", lote, "--dry-run")["estado"], "ok"
            )
            self.assertEqual(_job("jobs.publicacion.publicar", "--lote", lote)["estado"], "ok")
        self.assertEqual(_job("jobs.catalogo.registrar")["estado"], "ok")
        verificado = _job(
            "jobs.indicadores.verificar",
            "--esperado", "control/esperado.json",
            "--warehouse", "/data/warehouse",
        )
        self.assertEqual(verificado["estado"], "ok", verificado)
        tests = Path(__file__).resolve().parent
        if str(tests) not in sys.path:
            sys.path.insert(0, str(tests))
        import oraculo

        esperados = len(oraculo.procesar()["hechos"])
        conteo = thrift._sql("SELECT COUNT(*) FROM analitica.hecho_cita")
        self.assertTrue(_campo(conteo, str(esperados)), conteo)
        ultima = thrift._sql("SELECT lote_id FROM analitica.ultima_carga")
        self.assertIn("incremental", ultima)

    def _correr_dag(self, docker: _Docker, conf: dict) -> str:
        """Dispara etl_medicitas y espera su estado final (success/failed)."""
        run_id = f"e2_{int(time.time())}_{os.getpid()}"
        codigo, salida = docker.ejecutar(
            "airflow",
            ["airflow", "dags", "trigger", "--conf", json.dumps(conf),
             "-r", run_id, "etl_medicitas"],
            180,
        )
        self.assertEqual(codigo, 0, salida[-2000:])
        consulta = (
            "import sqlite3;"
            "c=sqlite3.connect('/data/airflow/airflow.db');"
            f"r=c.execute(\"SELECT state FROM dag_run WHERE run_id='{run_id}'\").fetchone();"
            "print(r[0] if r else 'sin-run')"
        )
        fin = time.time() + 1500
        ultimo = "sin-run"
        while time.time() < fin:
            _, texto = docker.ejecutar("airflow", ["python3", "-c", consulta], 60)
            ultimo = next(
                (e for e in ("success", "failed", "running", "queued") if e in texto),
                "sin-run",
            )
            if ultimo in ("success", "failed"):
                break
            time.sleep(15)
        self.assertEqual(ultimo, "success", f"corrida {run_id} quedó {ultimo}")
        return run_id

    @unittest.skipUnless(
        os.environ.get("E2_DAG_REAL") == "1",
        "omitido: la corrida DAG real es la etapa final de etapa2-test (E2_DAG_REAL=1)",
    )
    def test_E2_6_corrida_dag_real_lote_oltp(self):
        # Universo OLTP desde warehouse vacío (ver _reset_universo). Al
        # terminar, la siguiente corrida de etapa2-test vuelve a publicar el
        # control desde cero.
        self._reset_universo(self._thrift())
        docker = _Docker()
        _esperar(lambda: docker.sano("airflow"), 240, "airflow no quedó sano")
        # Airflow crea los DAG en pausa; el arranque ya despausa, esto cubre
        # volúmenes mc_airflow creados antes de ese arreglo.
        docker.ejecutar("airflow", ["airflow", "dags", "unpause", "etl_medicitas"], 120)
        self._correr_dag(docker, {"desde": "2020-01-01T00:00:00Z", "conciliar": False})
        thrift = self._thrift()
        ultima = thrift._sql("SELECT lote_id FROM analitica.ultima_carga")
        self.assertNotIn("incremental", ultima)
        self.assertNotIn("fixture-control", ultima)

    def _escribir_y_correr_en_airflow(self, docker: _Docker, nombre: str, py: str) -> tuple[int, str]:
        """Escribe un .py en el contenedor airflow y lo ejecuta (sin -c ni comillas)."""
        # Base64 evita pelear con TTY/comillas del docker.sock exec.
        b64 = base64.b64encode(py.encode()).decode()
        ruta = f"/tmp/{nombre}"
        codigo, salida = docker.ejecutar(
            "airflow",
            [
                "bash",
                "-lc",
                f"python3 -c \"import base64; open('{ruta}','wb').write(base64.b64decode('{b64}'))\" "
                f"&& python3 {ruta}",
            ],
            180,
        )
        return codigo, salida

    def _lanzar_programado_por_scheduler(self, docker: _Docker) -> str:
        """Arma next_dagrun vencido; el scheduler crea scheduled__*; solo verificar.

        No usa create_dagrun: el run_id `scheduled__…` lo inventa el reloj del
        scheduler (MA-D20). Upstream → success en el mismo proceso para ganar
        la carrera al SequentialExecutor sin re-extraer.
        """
        py = """import time
from datetime import datetime, timedelta, timezone
from airflow.models.dag import DagModel
from airflow.models import DagRun, TaskInstance
from airflow.utils.session import create_session
from airflow.utils.state import TaskInstanceState

with create_session() as s:
    previos = {
        r.run_id
        for r in s.query(DagRun).filter(DagRun.dag_id == 'etl_medicitas').all()
        if r.run_id.startswith('scheduled__')
    }
    usados = {
        r.data_interval_start
        for r in s.query(DagRun).filter(DagRun.dag_id == 'etl_medicitas').all()
        if r.data_interval_start is not None
    }
    start = datetime(2026, 2, 1, tzinfo=timezone.utc)
    while start in usados:
        start += timedelta(days=1)
    end = start + timedelta(days=1)
    dm = s.query(DagModel).filter_by(dag_id='etl_medicitas').one()
    dm.is_paused = False
    dm.next_dagrun = start
    dm.next_dagrun_data_interval_start = start
    dm.next_dagrun_data_interval_end = end
    dm.next_dagrun_create_after = datetime.now(timezone.utc) - timedelta(minutes=1)
    s.commit()

run_id = None
fin = time.time() + 90
while time.time() < fin:
    with create_session() as s:
        nuevos = [
            r
            for r in s.query(DagRun).filter(DagRun.dag_id == 'etl_medicitas').all()
            if r.run_id.startswith('scheduled__') and r.run_id not in previos
        ]
        if nuevos:
            dr = sorted(nuevos, key=lambda r: r.id)[-1]
            run_id = dr.run_id
            tis = s.query(TaskInstance).filter_by(
                dag_id='etl_medicitas', run_id=run_id
            ).all()
            ahora = datetime.now(timezone.utc)
            for t in tis:
                if t.task_id != 'verificar' and t.state != TaskInstanceState.SUCCESS:
                    t.state = TaskInstanceState.SUCCESS
                    t.end_date = ahora
            s.commit()
            break
    time.sleep(1)

if not run_id:
    raise SystemExit('scheduler no creo DagRun scheduled__ a tiempo')
print(run_id)
"""
        codigo, salida = self._escribir_y_correr_en_airflow(
            docker, "r3_launch_sched.py", py
        )
        self.assertEqual(codigo, 0, salida[-2000:])
        for linea in reversed(salida.strip().splitlines()):
            if linea.startswith("scheduled__"):
                return linea.strip()
        self.fail(f"no salió run_id del scheduler: {salida[-1000:]}")

    @unittest.skipUnless(
        os.environ.get("E2_AIRFLOW_R3") == "1",
        "omitido: schedule+retry R3 es etapa final de etapa2-test (E2_AIRFLOW_R3=1)",
    )
    def test_E2_6_corrida_programada_reintenta_tras_falla(self):
        """R3 Excelente: scheduler crea scheduled__* + verificar reintenta."""
        docker = _Docker()
        _esperar(lambda: docker.sano("airflow"), 240, "airflow no quedó sano")
        docker.ejecutar("airflow", ["airflow", "dags", "unpause", "etl_medicitas"], 120)
        # El scheduler cachea default_args; sin reserialize podría quedar retry_delay=5m.
        docker.ejecutar("airflow", ["airflow", "dags", "reserialize"], 120)

        marcador = "/data/warehouse/_estado/e2_airflow_fail_once"
        codigo, salida = docker.ejecutar(
            "airflow",
            ["bash", "-lc", f"mkdir -p /data/warehouse/_estado && : > {marcador}"],
            60,
        )
        self.assertEqual(codigo, 0, salida[-500:])

        run_id = self._lanzar_programado_por_scheduler(docker)
        self.assertTrue(run_id.startswith("scheduled__"), run_id)

        consulta_py = f"""import sqlite3
c = sqlite3.connect('/data/airflow/airflow.db')
r = c.execute(
    'SELECT state, run_type, external_trigger FROM dag_run WHERE run_id=?',
    ('{run_id}',),
).fetchone()
t = c.execute(
    'SELECT state, try_number FROM task_instance WHERE run_id=? AND task_id=?',
    ('{run_id}', 'verificar'),
).fetchone()
print(
    'DAG', r[0] if r else 'sin-run', r[1] if r else '-',
    'ext', int(r[2]) if r else -1,
    'TI', t[0] if t else 'sin-ti', t[1] if t else 0,
)
"""
        fin = time.time() + 180
        ultimo = ""
        while time.time() < fin:
            _, texto = self._escribir_y_correr_en_airflow(
                docker, "r3_poll.py", consulta_py
            )
            ultimo = texto
            if "DAG success scheduled" in texto and "TI success" in texto:
                break
            if "DAG failed" in texto:
                break
            time.sleep(5)
        self.assertIn("DAG success scheduled", ultimo, f"corrida {run_id}: {ultimo[-1500:]}")
        self.assertIn("ext 0", ultimo, f"debia ser del scheduler, no trigger externo: {ultimo[-500:]}")
        ancla = ultimo.rfind("TI success")
        self.assertGreaterEqual(ancla, 0, ultimo[-500:])
        try_tok = ultimo[ancla + len("TI success") :].split()[0]
        self.assertGreaterEqual(int(try_tok), 2, f"sin reintento real: {ultimo[-500:]}")

        _, resto = docker.ejecutar(
            "airflow",
            ["bash", "-lc", f"test ! -e {marcador}; echo marker_gone_$?"],
            30,
        )
        self.assertIn("marker_gone_0", resto)

    @unittest.skipUnless(
        os.environ.get("E2_CA2") == "1",
        "omitido: CA2 es etapa final de etapa2-test (E2_CA2=1)",
    )
    def test_CA2_recorrido_api_a_warehouse(self):
        """CA2: crear/cancelar/reprogramar por la API se refleja en el hecho."""
        docker = _Docker()
        _esperar(lambda: docker.sano("airflow"), 240, "airflow no quedó sano")
        docker.ejecutar("airflow", ["airflow", "dags", "unpause", "etl_medicitas"], 120)

        # Las dos citas del recorrido se crean por la API: depender de las
        # `reservada` del seed agotó el conjunto (cada corrida consumía dos).
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "base-ca2"],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        base = json.loads(proc.stdout.strip().splitlines()[-1])
        api = "http://api:8080"
        token = self._token_api()
        estado, cuerpo = self._api("GET", f"{api}/pacientes", token, None)
        self.assertEqual(estado, 200)
        base["paciente_id"] = (cuerpo or {})["pacientes"][0]["id"]
        objetivos = self._crear_citas_ca2(api, token, base)
        self.assertEqual(len(objetivos), 2, "la API no aceptó dos citas futuras")
        para_cancelar, para_reprogramar = objetivos[0], objetivos[1]

        self._reset_universo(self._thrift())
        self._correr_dag(docker, {"desde": "2020-01-01T00:00:00Z", "conciliar": False})

        thrift = self._thrift()
        antes = thrift._sql(
            "SELECT estado FROM analitica.hecho_cita "
            f"WHERE cita_id = '{para_cancelar['cita_id']}'"
        )
        self.assertIn("reservada", antes)

        estado, _ = self._api(
            "POST", f"{api}/citas/{para_cancelar['cita_id']}/cancelar", token,
            {"motivo": "prueba CA2"},
        )
        self.assertEqual(estado, 200)

        nueva_id = None
        from datetime import datetime, timedelta, timezone

        for candidato in objetivos[1:]:
            inicio = datetime.fromisoformat(candidato["inicio"])
            # Las citas semilla ya pasaron: el nuevo inicio es futuro desde
            # hoy, conservando la hora (la agenda del profesional manda).
            for dias in (3, 4, 5, 6, 7, 10, 14):
                destino = (datetime.now(timezone.utc) + timedelta(days=dias)).replace(
                    hour=inicio.hour, minute=inicio.minute, second=0, microsecond=0
                )
                estado, cuerpo = self._api(
                    "POST", f"{api}/citas/{candidato['cita_id']}/reprogramar", token,
                    {"inicio": destino.isoformat()},
                )
                if estado == 200:
                    para_reprogramar = candidato
                    nueva_id = (cuerpo or {}).get("cita", {}).get("id")
                    break
            if nueva_id:
                break
        self.assertIsNotNone(nueva_id, "ninguna reprogramación fue aceptada por la API")

        self._correr_dag(docker, {"conciliar": False})

        cancelada = thrift._sql(
            "SELECT estado, version_aplicada FROM analitica.hecho_cita "
            f"WHERE cita_id = '{para_cancelar['cita_id']}'"
        )
        self.assertTrue(_campo(cancelada, "cancelada"), cancelada)
        self.assertTrue(
            _campo(cancelada, str(para_cancelar["version"] + 1)), cancelada
        )
        original = thrift._sql(
            "SELECT estado FROM analitica.hecho_cita "
            f"WHERE cita_id = '{para_reprogramar['cita_id']}'"
        )
        self.assertTrue(_campo(original, "reprogramada"), original)
        hija = thrift._sql(
            "SELECT cita_id FROM analitica.hecho_cita "
            f"WHERE cita_origen_id = '{para_reprogramar['cita_id']}'"
        )
        self.assertTrue(_campo(hija, str(nueva_id)), hija)

    def _psql(self, docker: _Docker, sql: str) -> str:
        codigo, salida = docker.ejecutar(
            "db",
            ["psql", "-U", "medicitas", "-d", "medicitas", "-tA", "-F", "|",
             "-v", "ON_ERROR_STOP=1", "-c", sql],
            120,
        )
        self.assertEqual(codigo, 0, salida[-1000:])
        # El exec va con TTY y el flujo trae artefactos de terminal
        # («64\r\n...0»): se ignoran líneas que son solo un entero (el
        # contador del TTY) y se prefiere la que trae el separador.
        lineas = [
            linea.strip()
            for linea in salida.splitlines()
            if linea.strip() and not linea.strip().isdigit()
        ]
        con_datos = [linea for linea in lineas if "|" in linea]
        return con_datos[-1] if con_datos else (lineas[-1] if lineas else "")

    @unittest.skipUnless(
        os.environ.get("E2_CA2") == "1",
        "omitido: SCD2 desde el OLTP es etapa final de etapa2-test (E2_CA2=1)",
    )
    def test_E2_5_scd2_desde_el_oltp(self):
        """E2-5: un cambio de especialidad en el OLTP produce dos versiones
        SCD2 en el warehouse tras correr el DAG (la evidencia que faltaba:
        extractor -> SCD2 -> hecho con un cambio real, no solo el control)."""
        docker = _Docker()
        _esperar(lambda: docker.sano("airflow"), 240, "airflow no quedó sano")
        docker.ejecutar("airflow", ["airflow", "dags", "unpause", "etl_medicitas"], 120)

        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "base-ca2"],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        profesional = json.loads(proc.stdout.strip().splitlines()[-1])[
            "profesional_ids"
        ][0]

        antes = self._psql(
            docker,
            'SELECT p."especialidadId"::text, e."nombre", '
            'p."actualizadoEn"::text '
            'FROM "Profesional" p JOIN "Especialidad" e '
            'ON e."id" = p."especialidadId" '
            f"WHERE p.\"id\" = '{profesional}'::uuid",
        ).split("|")
        especialidad_original, nombre_original, actualizado_original = antes

        import uuid as _uuid

        especialidad_nueva = str(_uuid.uuid4())
        # Código único por corrida: un intento anterior pudo morir antes del
        # finally y "Especialidad"."codigo" es único.
        nombre_nueva = f"Especialidad SCD2 E2-5 {especialidad_nueva[:8]}"
        self._psql(
            docker,
            'INSERT INTO "Especialidad" ("id", "codigo", "nombre") VALUES '
            f"('{especialidad_nueva}'::uuid, "
            f"'esp-scd2-{especialidad_nueva[:8]}', '{nombre_nueva}')",
        )
        try:
            # Universo propio y primera versión ya publicada: sin este reset
            # el warehouse podría traer el control u otra corrida y los
            # universos no se mezclan (ver _reset_universo). Además se
            # vacían los lotes crudos y el punto de control: si quedan, el
            # barrido de pendientes (I-01) puede reaplicar un lote viejo
            # donde el profesional aún tenía la especialidad de un intento
            # anterior y el SCD2 "nuevo" sería ese residuo.
            self._reset_universo(self._thrift())
            import shutil

            crudo = Path("/data/raw/lotes")
            if crudo.is_dir():
                for hijo in crudo.iterdir():
                    if hijo.is_dir():
                        shutil.rmtree(hijo)
                    else:
                        hijo.unlink()
            punto = Path("/data/warehouse/_estado/punto_control.json")
            if punto.exists():
                punto.unlink()
            self._correr_dag(
                docker, {"desde": "2020-01-01T00:00:00Z", "conciliar": False}
            )
            self._psql(
                docker,
                'UPDATE "Profesional" SET "especialidadId" = '
                f"'{especialidad_nueva}'::uuid, \"actualizadoEn\" = now() "
                f"WHERE \"id\" = '{profesional}'::uuid",
            )
            # Confirma que el UPDATE quedó antes de la segunda corrida: si no,
            # el SCD2 no tiene cambio que detectar.
            foto = self._psql(
                docker,
                'SELECT e."nombre" FROM "Profesional" p '
                'JOIN "Especialidad" e ON e."id" = p."especialidadId" '
                f"WHERE p.\"id\" = '{profesional}'::uuid",
            )
            self.assertEqual(foto, nombre_nueva, foto)
            self._correr_dag(docker, {"conciliar": False})

            thrift = self._thrift()
            total = thrift._sql(
                "SELECT COUNT(*) FROM analitica.dim_profesional "
                f"WHERE profesional_id = '{profesional}'"
            )
            self.assertTrue(_campo(total, "2"), total)
            actual = thrift._sql(
                "SELECT especialidad FROM analitica.dim_profesional "
                f"WHERE profesional_id = '{profesional}' AND es_actual"
            )
            # beeline mete el prompt y puede partir el nombre: substring limpia.
            self.assertTrue(_contiene(actual, nombre_nueva), actual)
            cerrada = thrift._sql(
                "SELECT COUNT(*) FROM analitica.dim_profesional "
                f"WHERE profesional_id = '{profesional}' "
                "AND NOT es_actual AND vigente_hasta IS NOT NULL"
            )
            self.assertTrue(_campo(cerrada, "1"), cerrada)
            anterior = thrift._sql(
                "SELECT especialidad FROM analitica.dim_profesional "
                f"WHERE profesional_id = '{profesional}' AND NOT es_actual"
            )
            self.assertTrue(_contiene(anterior, nombre_original), anterior)
        finally:
            # El OLTP queda como estaba; el warehouse conserva la historia
            # SCD2 (es la evidencia y no rompe conteos: el SK es por versión).
            # La restauración va con los triggers en pausa: el trigger
            # ProfesionalActualizadoEn re-sellaría "actualizadoEn" a now() y
            # dejaría al profesional "del futuro" para las corridas
            # históricas posteriores (SinVigenciaProfesional).
            self._psql(
                docker,
                "SET session_replication_role = 'replica'; "
                'UPDATE "Profesional" SET "especialidadId" = '
                f"'{especialidad_original}'::uuid, "
                f"\"actualizadoEn\" = '{actualizado_original}'::timestamptz "
                f"WHERE \"id\" = '{profesional}'::uuid; "
                'DELETE FROM "Especialidad" '
                f"WHERE \"id\" = '{especialidad_nueva}'::uuid",
            )

    def _crear_citas_ca2(self, api: str, token: str, base: dict) -> list[dict]:
        """Crea dos citas futuras por la API probando agenda hasta que acepte."""
        from datetime import datetime, timedelta, timezone

        creadas: list[dict] = []
        intentos = 0
        for profesional in base["profesional_ids"]:
            for servicio in base["servicio_ids"]:
                for dias in range(7, 22):
                    for hora in (14, 15, 16, 19, 20):
                        if len(creadas) >= 2 or intentos >= 400:
                            return creadas
                        intentos += 1
                        inicio = (
                            datetime.now(timezone.utc) + timedelta(days=dias)
                        ).replace(hour=hora, minute=0, second=0, microsecond=0)
                        estado, cuerpo = self._api(
                            "POST", f"{api}/citas", token,
                            {
                                "pacienteId": base["paciente_id"],
                                "profesionalId": profesional,
                                "servicioId": servicio,
                                "inicio": inicio.isoformat(),
                            },
                        )
                        if estado == 201:
                            cita = (cuerpo or {}).get("cita", {})
                            creadas.append(
                                {
                                    "cita_id": cita["id"],
                                    "version": 1,
                                    "inicio": cita.get(
                                        "inicio", inicio.isoformat()
                                    ),
                                }
                            )
        return creadas

    def _token_api(self) -> str:
        datos = urllib.parse.urlencode({
            "client_id": "api",
            "grant_type": "password",
            "username": os.environ.get("E2_CA2_USER", "recep-norte"),
            "password": os.environ.get("E2_CA2_PASS", "recep123"),
        }).encode()
        req = urllib.request.Request(
            "http://keycloak:6767/realms/medicitas/protocol/openid-connect/token",
            data=datos, method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())["access_token"]

    def _api(self, metodo: str, url: str, token: str, payload: dict):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method=metodo,
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, json.loads(resp.read() or "null")
        except urllib.error.HTTPError as exc:
            bruto = exc.read().decode("utf-8", "replace")
            try:
                return exc.code, json.loads(bruto) if bruto else None
            except json.JSONDecodeError:
                return exc.code, None


if __name__ == "__main__":
    _ACCIONES = ("crear", "existe", "datos", "lotes-control", "base-ca2")
    if len(sys.argv) == 2 and sys.argv[1] in _ACCIONES:
        _cli(sys.argv[1])
    else:
        unittest.main()
