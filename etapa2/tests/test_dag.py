"""E2-6: estructura del DAG etl_medicitas sin Airflow instalado."""
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
DAG_PATH = ETAPA2 / "airflow" / "dags" / "etl_medicitas.py"

ORDEN_TAREAS = (
    "extraer",
    "transformar",
    "validar",
    "cerrar_lectura",
    "publicar",
    "registrar",
    "abrir_lectura",
    "verificar",
)
MODULOS = (
    "jobs.extraccion.extraer",
    "jobs.transformacion.procesar",
    "jobs.publicacion.publicar",
    "jobs.publicacion.lectura_externa",
    "jobs.publicacion.publicar",
    "jobs.catalogo.registrar",
    "jobs.publicacion.lectura_externa",
    "jobs.indicadores.verificar",
)


class _Registro:
    dags: list = []
    operadores: dict[str, object] = {}
    aristas: list[tuple[str, str]] = []

    @classmethod
    def limpiar(cls) -> None:
        cls.dags.clear()
        cls.operadores.clear()
        cls.aristas.clear()


class FakeDAG:
    def __init__(
        self,
        dag_id: str,
        default_args: dict | None = None,
        schedule: str | None = None,
        catchup: bool | None = None,
        max_active_runs: int | None = None,
        params: dict | None = None,
        start_date=None,
        **_,
    ) -> None:
        self.dag_id = dag_id
        self.default_args = default_args or {}
        self.schedule = schedule
        self.catchup = catchup
        self.max_active_runs = max_active_runs
        self.params = params or {}
        self.start_date = start_date
        _Registro.dags.append(self)

    def __enter__(self) -> FakeDAG:
        return self

    def __exit__(self, *_) -> None:
        pass


class FakeBashOperator:
    def __init__(
        self,
        task_id: str,
        bash_command: str,
        do_xcom_push: bool = False,
        dag: FakeDAG | None = None,
        retries: int | None = None,
        trigger_rule: str = "all_success",
        **_,
    ) -> None:
        self.task_id = task_id
        self.bash_command = bash_command
        self.do_xcom_push = do_xcom_push
        self.trigger_rule = trigger_rule
        self.dag = dag
        if retries is not None:
            self.retries = retries
        elif dag is not None:
            self.retries = dag.default_args.get("retries")
        else:
            self.retries = None
        _Registro.operadores[task_id] = self

    def __rshift__(self, other) -> object:
        if isinstance(other, FakeBashOperator):
            _Registro.aristas.append((self.task_id, other.task_id))
        elif isinstance(other, list):
            for o in other:
                if isinstance(o, FakeBashOperator):
                    _Registro.aristas.append((self.task_id, o.task_id))
        return other


def _inyectar_stubs_airflow() -> None:
    airflow = types.ModuleType("airflow")
    airflow.DAG = FakeDAG
    operadores = types.ModuleType("airflow.operators")
    bash_mod = types.ModuleType("airflow.operators.bash")
    bash_mod.BashOperator = FakeBashOperator
    sys.modules["airflow"] = airflow
    sys.modules["airflow.operators"] = operadores
    sys.modules["airflow.operators.bash"] = bash_mod


def _cargar_dag() -> FakeDAG:
    _Registro.limpiar()
    _inyectar_stubs_airflow()
    nombre = "etl_medicitas_dag_under_test"
    if nombre in sys.modules:
        del sys.modules[nombre]
    spec = importlib.util.spec_from_file_location(nombre, DAG_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"no se pudo cargar {DAG_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not _Registro.dags:
        raise RuntimeError("el módulo no instanció ningún DAG")
    return _Registro.dags[-1]


def _orden_topologico(aristas: list[tuple[str, str]], nodos: tuple[str, ...]) -> list[str]:
    succ = {n: [] for n in nodos}
    for a, b in aristas:
        succ[a].append(b)
    orden: list[str] = []
    visto: set[str] = set()

    def visit(n: str) -> None:
        if n in visto:
            return
        visto.add(n)
        for m in succ.get(n, []):
            visit(m)
        orden.append(n)

    for n in nodos:
        if n not in visto:
            visit(n)
    orden.reverse()
    return orden


class EtlMedicitasDagEstructura(unittest.TestCase):
    """Req: E2-6 — DAG cargado por ruta con stubs de Airflow."""

    @classmethod
    def setUpClass(cls) -> None:
        if not DAG_PATH.is_file():
            raise unittest.SkipTest(f"falta {DAG_PATH}")
        cls.dag = _cargar_dag()
        cls.ops = _Registro.operadores

    def test_E2_6_dag_id_y_concurrencia(self) -> None:
        self.assertEqual(self.dag.dag_id, "etl_medicitas")
        self.assertEqual(self.dag.max_active_runs, 1)

    def test_E2_6_params_reproceso(self) -> None:
        # Sin "hasta": ningún CLI lo consume; reproceso = lote/desde (D5).
        # conciliar (D7): verificar solo concilia lotes del control.
        self.assertEqual(set(self.dag.params.keys()), {"lote", "desde", "conciliar"})

    def test_E2_6_verificar_solo_concilia_si_se_pide(self) -> None:
        cmd = self.ops["verificar"].bash_command
        self.assertIn("params.conciliar", cmd)
        self.assertIn("omitido", cmd)
        # B-01: conciliar sin --warehouse caería al oráculo, no al catálogo.
        self.assertIn("--warehouse", cmd)

    def test_E2_6_default_args_reintentos(self) -> None:
        self.assertEqual(self.dag.default_args.get("retries"), 2)
        # Delay corto: la suite R3 demuestra el reintento real sin esperar minutos.
        self.assertEqual(
            self.dag.default_args.get("retry_delay"), timedelta(seconds=10)
        )

    def test_E2_6_schedule_daily(self) -> None:
        self.assertEqual(self.dag.schedule, "@daily")

    def test_E2_6_verificar_sonda_fail_once(self) -> None:
        # R3: marker en el volumen compartido; sin él el prefijo es no-op.
        cmd = self.ops["verificar"].bash_command
        self.assertIn("e2_airflow_fail_once", cmd)
        self.assertIn("/data/warehouse/_estado", cmd)

    def test_E2_6_cadena_de_dependencias(self) -> None:
        self.assertEqual(set(self.ops.keys()), set(ORDEN_TAREAS))
        orden = _orden_topologico(_Registro.aristas, ORDEN_TAREAS)
        self.assertEqual(orden, list(ORDEN_TAREAS))

    def test_E2_6_comandos_cli_y_xcom(self) -> None:
        for task_id, modulo in zip(ORDEN_TAREAS, MODULOS, strict=True):
            op = self.ops[task_id]
            self.assertIn(modulo, op.bash_command, task_id)
            self.assertTrue(op.do_xcom_push, task_id)
        validar = self.ops["validar"].bash_command
        publicar = self.ops["publicar"].bash_command
        self.assertIn("--dry-run", validar)
        self.assertNotIn("--dry-run", publicar)
        self.assertIn("control/esperado.json", self.ops["verificar"].bash_command)
        self.assertIn("--warehouse", self.ops["verificar"].bash_command)

    def test_E2_6_un_fallo_no_deja_dependientes_en_exito(self) -> None:
        # BashOperator hereda trigger_rule all_success: si una tarea falla,
        # las siguientes no se ejecutan. Excepción B-02: abrir_lectura debe
        # correr aunque publicar/registrar fallen (si no, Thrift queda abajo).
        for task_id, op in self.ops.items():
            if task_id == "abrir_lectura":
                self.assertEqual(op.trigger_rule, "all_done", task_id)
            else:
                self.assertEqual(op.trigger_rule, "all_success", task_id)

    def test_E2_6_extraer_lote_y_desde_parametrizados(self) -> None:
        cmd = self.ops["extraer"].bash_command
        self.assertIn("jobs.extraccion.extraer", cmd)
        self.assertIn("params.lote", cmd)
        # Sin lote literal "auto": el extractor genera el id desde el corte;
        # un id fijo haría que publicar aplicara el lote una sola vez.
        self.assertNotIn("'auto'", cmd)
        self.assertIn("params.desde", cmd)

    def test_E2_6_lote_desde_xcom_o_param(self) -> None:
        for tid in ("transformar", "validar", "publicar"):
            cmd = self.ops[tid].bash_command
            self.assertIn("params.lote", cmd, tid)
            self.assertIn("python3 -c", cmd, tid)
            self.assertIn("lote", cmd, tid)


if __name__ == "__main__":
    unittest.main()